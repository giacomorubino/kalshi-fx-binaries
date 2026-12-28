"""Scoring and inference for the backtest (docs/TEST_PLAN.md).

Everything here works on plain arrays so it can be tested on hand-built numbers. The one rule
that runs through it: uncertainty is measured by resampling whole settlement days, because
contracts that settle on the same day are not independent observations.

Forecast scores
    brier, log_score          how wrong a set of probabilities was; lower is better
    murphy                    Brier score split into reliability, resolution and uncertainty
    reliability_table         forecast against observed frequency, by band

Exchange-rate moves
    pit                       where each outcome fell in its forecast distribution
    qlike                     loss of a variance forecast against the realised squared move

Inference
    day_bootstrap             resample whole days, recompute any statistic
    interval                  percentile interval from bootstrap draws
    permutation_p             how often shuffled days beat the real result
    benjamini_hochberg        which of many p-values survive correction

Overfitting
    sharpe, deflated_sharpe   risk-adjusted return, marked down for trials, length and shape
    pbo                       probability of backtest overfitting, by symmetric cross-validation
"""
import itertools, math
from statistics import NormalDist

import numpy as np

N01 = NormalDist()
EULER = 0.5772156649015329


# ---- forecast scores

def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def log_score(p, y, eps=1e-4):
    """Mean negative log likelihood. Forecasts are clipped to [eps, 1 - eps] so one certainty that fails is not infinite."""
    p, y = np.clip(np.asarray(p, float), eps, 1 - eps), np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _bands(p, bins):
    edges = np.linspace(0, 1, bins + 1)
    return np.minimum(np.digitize(p, edges[1:-1]), bins - 1)


def reliability_table(p, y, bins=10):
    """Rows of (band, n, mean forecast, observed frequency) for non-empty bands of equal width."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    b = _bands(p, bins)
    return [(int(k), int((b == k).sum()), float(p[b == k].mean()), float(y[b == k].mean())) for k in range(bins) if (b == k).any()]


def murphy(p, y, bins=10):
    """Brier score = reliability - resolution + uncertainty (Murphy 1973), forecasts grouped in bands.

    reliability   how far forecasts sit from what happened at that forecast level; 0 is perfect
    resolution    how well forecasts separate cases that happen from cases that do not; higher is better
    uncertainty   the score of always forecasting the base rate
    The identity is exact for the band means; `brier_banded` is the score it adds up to.
    """
    p, y = np.asarray(p, float), np.asarray(y, float)
    n, base = len(p), float(np.mean(y))
    rel = res = 0.0
    for _, k, f, o in reliability_table(p, y, bins):
        rel += k / n * (f - o) ** 2
        res += k / n * (o - base) ** 2
    unc = base * (1 - base)
    return dict(brier=brier(p, y), brier_banded=rel - res + unc, reliability=rel, resolution=res, uncertainty=unc, base_rate=base, n=n)


# ---- exchange-rate moves

def pit(z):
    """Probability integral transform of standardised moves: uniform on (0, 1) if the forecast distribution is right."""
    return np.array([N01.cdf(float(v)) for v in np.asarray(z, float)])


def qlike(forecast_var, realised_sq):
    """QLIKE loss (Patton 2011): mean of r^2/h - log(r^2/h) - 1. Zero when the forecast equals the outcome; robust to noise in r^2."""
    h, r2 = np.asarray(forecast_var, float), np.maximum(np.asarray(realised_sq, float), 1e-18)
    x = r2 / h
    return float(np.mean(x - np.log(x) - 1))


# ---- inference by settlement day

def day_bootstrap(days, stat, draws=2000, seed=0, block=1):
    """Recompute `stat` on resampled data, resampling whole days.

    days    array giving each observation's settlement day (any sortable labels)
    stat    function of an index array (positions into the original data) -> number
    block   resample runs of this many consecutive days instead of single days, to allow for
            dependence from one day to the next (a moving-block bootstrap)
    Returns the array of `draws` statistics.
    """
    days = np.asarray(days)
    uniq = np.unique(days)
    where = {d: np.flatnonzero(days == d) for d in uniq}
    rng, n, out = np.random.default_rng(seed), len(uniq), np.empty(draws)
    for k in range(draws):
        if block <= 1:
            pick = uniq[rng.integers(0, n, n)]
        else:
            starts = rng.integers(0, n, math.ceil(n / block))
            pick = np.concatenate([uniq[(s + np.arange(block)) % n] for s in starts])[:n]
        out[k] = stat(np.concatenate([where[d] for d in pick]))
    return out


def interval(draws, level=0.90):
    """Two-sided percentile interval from bootstrap draws."""
    a = (1 - level) / 2
    return float(np.quantile(draws, a)), float(np.quantile(draws, 1 - a))


def permutation_p(daily, draws=5000, seed=0):
    """One-sided p-value for mean(daily) > 0 by flipping the sign of whole days at random.

    Under "no edge", a day's profit is as likely to have been its negative. The p-value is the
    share of sign-flipped histories whose mean is at least the real one.
    """
    x = np.asarray(daily, float)
    rng = np.random.default_rng(seed)
    flips = rng.choice([-1.0, 1.0], size=(draws, len(x)))
    return float(((flips * x).mean(axis=1) >= x.mean() - 1e-15).mean())


def benjamini_hochberg(pvalues, q=0.10):
    """Boolean array: which hypotheses are rejected with the false discovery rate held at q."""
    p = np.asarray(pvalues, float)
    order = np.argsort(p)
    m = len(p)
    passed = p[order] <= q * (np.arange(1, m + 1) / m)
    out = np.zeros(m, bool)
    if passed.any():
        out[order[: np.flatnonzero(passed).max() + 1]] = True
    return out


# ---- overfitting

def sharpe(x):
    """Mean over standard deviation of per-period returns (not annualised)."""
    x = np.asarray(x, float)
    s = x.std(ddof=1)
    return float(x.mean() / s) if s > 0 else 0.0


def deflated_sharpe(x, trials, trial_sharpe_sd=None):
    """Probability that the true Sharpe ratio is above zero after allowing for selection (Bailey and López de Prado 2014).

    x                per-period returns of the chosen strategy
    trials           how many variants were tried in all
    trial_sharpe_sd  standard deviation of the per-period Sharpe ratios across those variants;
                     if not given, the sampling error of this strategy's own Sharpe is used
    Returns dict(sharpe, benchmark, probability). `benchmark` is the Sharpe ratio the best of
    `trials` worthless strategies would be expected to show; `probability` near 1 is good.
    """
    x = np.asarray(x, float)
    t, sr = len(x), sharpe(x)
    m = x - x.mean()
    s = x.std(ddof=0)
    skew = float((m ** 3).mean() / s ** 3) if s > 0 else 0.0
    kurt = float((m ** 4).mean() / s ** 4) if s > 0 else 3.0
    denom = math.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4 * sr ** 2))
    if trial_sharpe_sd is None:
        trial_sharpe_sd = denom / math.sqrt(max(t - 1, 1))
    if trials > 1:
        bench = trial_sharpe_sd * ((1 - EULER) * N01.inv_cdf(1 - 1 / trials) + EULER * N01.inv_cdf(1 - 1 / (trials * math.e)))
    else:
        bench = 0.0
    return dict(sharpe=sr, benchmark=bench, skew=skew, kurtosis=kurt,
                probability=N01.cdf((sr - bench) * math.sqrt(max(t - 1, 1)) / denom))


def pbo(matrix, blocks=8, score=sharpe):
    """Probability of backtest overfitting by combinatorially symmetric cross-validation (Bailey et al. 2017).

    matrix   periods x variants array of per-period returns
    The periods are cut into `blocks` runs. For every way of choosing half the runs, the variant
    that scores best on that half is found and its rank on the other half recorded. PBO is the
    share of splits in which the in-sample winner is below the median out of sample.
    Returns dict(pbo, splits, logits).
    """
    m = np.asarray(matrix, float)
    t, n = m.shape
    parts = np.array_split(np.arange(t), blocks)
    logits = []
    for chosen in itertools.combinations(range(blocks), blocks // 2):
        ins = np.concatenate([parts[i] for i in chosen])
        oos = np.concatenate([parts[i] for i in range(blocks) if i not in chosen])
        best = int(np.argmax([score(m[ins, j]) for j in range(n)]))
        out = np.array([score(m[oos, j]) for j in range(n)])
        rank = (out < out[best]).sum() + 0.5 * (out == out[best]).sum()      # 0 = worst ... n = best
        w = min(max(rank / (n + 1), 1e-6), 1 - 1e-6)
        logits.append(math.log(w / (1 - w)))
    logits = np.array(logits)
    return dict(pbo=float((logits <= 0).mean()), splits=len(logits), logits=logits)
