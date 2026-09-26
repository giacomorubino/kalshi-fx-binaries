"""Option-implied fair value for Kalshi FX binary contracts.

Prices a Kalshi contract ("will PAIR be above K at time T") as an FX digital
option under the interbank vol surface, so its price can be compared against
the reference market. See THESIS.md for why the two are expected to diverge.

No vol data is bundled. The caller supplies ATM vol, 25-delta risk reversal and
25-delta butterfly from their own source (e.g. Bloomberg); this module supplies
only the conventions, which is where the errors actually live.

Depends on the standard library only — no scipy.

    from fair_value import Pair, VolQuote, fair_value, edge

    usdsek = Pair("USDSEK", usd_is_base=True, tick=1e-4)
    vq = VolQuote(atm=0.0825, rr25=0.0040, bf25=0.0015)
    p = fair_value(usdsek, spot=9.7950, fwd_points=-0.0012,
                   strike=9.8070, vol=vq, tau=0.0142)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

# ---------------------------------------------------------------- normal CDF

SQRT2 = math.sqrt(2.0)


def norm_cdf(x: float) -> float:
    """Standard normal CDF via erf. Accurate to ~1e-15, no dependencies."""
    return 0.5 * (1.0 + math.erf(x / SQRT2))


# ---------------------------------------------------------------- data types


@dataclass(frozen=True)
class Pair:
    """An FX pair and the conventions Kalshi settles it under.

    usd_is_base: True for USDJPY/USDCHF/USDSEK/USDBRL (spot = QUOTE per USD),
                 False for EURUSD/GBPUSD (spot = USD per BASE).

        This single flag decides whether the payout probability is N(d1) or
        N(d2) and is the most consequential convention in this module. See
        `_digital_prob`.

    tick:        the increment Kalshi rounds the settlement rate to. Contracts
                 are inclusive ("above K" resolves YES at exactly K), so the
                 effective barrier is K + tick/2.
    """

    name: str
    usd_is_base: bool
    tick: float = 1e-4

    def effective_strike(self, strike: float) -> float:
        """Kalshi rounds the settlement print and resolves inclusively, so the
        true barrier sits half a tick above the quoted strike."""
        return strike + self.tick / 2.0


@dataclass(frozen=True)
class VolQuote:
    """Interbank vol quote, all as decimals (0.0825 = 8.25%).

    atm:   at-the-money (delta-neutral straddle) volatility
    rr25:  25-delta risk reversal, sigma(25c) - sigma(25p)
    bf25:  25-delta butterfly (strangle), (sigma(25c) + sigma(25p))/2 - atm
    """

    atm: float
    rr25: float = 0.0
    bf25: float = 0.0

    def wings(self) -> tuple[float, float]:
        """(sigma_25put, sigma_25call) under the smile-strangle approximation."""
        return (self.atm + self.bf25 - self.rr25 / 2.0,
                self.atm + self.bf25 + self.rr25 / 2.0)


# ---------------------------------------------------------------- smile

# 25-delta in standard-normal space: N(-1) ~ 0.1587, N(-0.6745) = 0.25.
_Z25 = 0.6744897501960817


def smile_vol(vol: VolQuote, fwd: float, strike: float, tau: float) -> float:
    """Volatility at `strike` from a three-point (ATM, RR25, BF25) smile.

    Fits a quadratic in standardised log-moneyness through the 25d put, ATM and
    25d call vols. This is the usual desk approximation: it reproduces the three
    quoted points exactly and interpolates smoothly between them.

    APPROXIMATION: a true market-strangle calibration solves for the strikes
    whose model deltas are exactly +/-25 and iterates. The difference is small
    for near-the-money strikes at short tenors but grows in the wings, so wing
    values here should be treated as indicative. Flagged in THESIS.md.
    """
    if tau <= 0 or vol.atm <= 0:
        return max(vol.atm, 1e-12)

    sig_p, sig_c = vol.wings()
    denom = vol.atm * math.sqrt(tau)
    if denom <= 0:
        return vol.atm

    # x = 0 at the money, -/+ _Z25 at the 25-delta wings
    x = math.log(strike / fwd) / denom

    # quadratic through (-z, sig_p), (0, atm), (+z, sig_c)
    a = (sig_c + sig_p - 2.0 * vol.atm) / (2.0 * _Z25 ** 2)
    b = (sig_c - sig_p) / (2.0 * _Z25)
    sig = vol.atm + b * x + a * x * x
    return max(sig, 1e-6)


# ---------------------------------------------------------------- time


def business_tau(now: datetime, settle: datetime,
                 year_days: float = 252.0) -> float:
    """Year fraction to settlement counting weekday time only.

    FX realised vol accrues in business time; weekends contribute ~nothing. A
    Friday-expiry contract priced on Saturday has hours of calendar time and
    almost no variance time left, so calendar-day counting badly overprices
    weekend optionality.

    Counts actual elapsed hours, dropping any part falling on Sat/Sun, and
    divides by a 252-day year.
    """
    if settle <= now:
        return 0.0
    total = 0.0
    cur = now
    while cur < settle:
        nxt = min(settle, (cur + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0))
        if cur.weekday() < 5:                      # Mon-Fri
            total += (nxt - cur).total_seconds()
        cur = nxt
    return total / 86400.0 / year_days


# ---------------------------------------------------------------- pricing


def _digital_prob(pair: Pair, fwd: float, strike: float,
                  sigma: float, tau: float) -> float:
    """P(S_T > strike) in the measure Kalshi actually pays in.

    Kalshi settles in USD. Under Garman-Kohlhagen the natural ("domestic")
    measure for a pair quoted BASE/QUOTE is the QUOTE currency, in which

        P(S_T > K) = N(d2),  d2 = [ln(F/K) - 0.5*sigma^2*tau] / (sigma*sqrt(tau))

    - USD is the QUOTE currency (EURUSD, GBPUSD): the payout currency IS the
      domestic measure, so the probability is N(d2).
    - USD is the BASE currency (USDCHF, USDSEK, USDBRL, USDJPY): the payout is
      in the FOREIGN currency. Changing to the foreign measure shifts the drift
      by sigma^2*tau, giving N(d1) with d1 = d2 + sigma*sqrt(tau).

    Getting this backwards biases every quote in one direction. The size of the
    bias is phi(0)*sigma*sqrt(tau) near the money, which is modest at the
    tenors traded here and grows with sqrt(tau):

        1 business day, sigma 9%   ~0.2c        1 month, sigma 9%   ~1.0c
        1 week,         sigma 9%   ~0.5c        1 year,  sigma 9%   ~3.6c
        1 week,         sigma 15%  ~0.9c        1 year,  sigma 15%  ~6.0c

    So on weekly contracts a measure error is a sub-cent to ~1c bias: smaller
    than the edges targeted, but a systematic one-directional error, and small
    enough that the 1c calibration gate will NOT reliably catch it. It has to
    be got right by construction rather than by testing.
    """
    if tau <= 0:
        return 1.0 if fwd > strike else 0.0
    if sigma <= 0:
        return 1.0 if fwd > strike else 0.0

    vsqrt = sigma * math.sqrt(tau)
    d2 = (math.log(fwd / strike) - 0.5 * vsqrt ** 2) / vsqrt
    d1 = d2 + vsqrt
    return norm_cdf(d1) if pair.usd_is_base else norm_cdf(d2)


def fair_value(pair: Pair, spot: float, fwd_points: float, strike: float,
               vol: VolQuote, tau: float) -> float:
    """Fair probability (0..1) that `pair` settles ABOVE `strike`.

    fwd_points: additive points to spot for the forward to settlement
                (F = spot + fwd_points).
    tau:        year fraction in business time (see `business_tau`).
    """
    fwd = spot + fwd_points
    if fwd <= 0 or strike <= 0:
        raise ValueError("forward and strike must be positive")
    k_eff = pair.effective_strike(strike)
    sigma = smile_vol(vol, fwd, k_eff, tau)
    return _digital_prob(pair, fwd, k_eff, sigma, tau)


def fair_value_range(pair: Pair, spot: float, fwd_points: float,
                     low: float, high: float, vol: VolQuote,
                     tau: float) -> float:
    """Fair probability of settling inside (low, high] -- a range contract.

    The difference of two digitals. Also gives the loss probability of a
    barbell struck at `low` NO / `high` YES.
    """
    if high <= low:
        raise ValueError("high must exceed low")
    return (fair_value(pair, spot, fwd_points, low, vol, tau)
            - fair_value(pair, spot, fwd_points, high, vol, tau))


# ---------------------------------------------------------------- fees / edge

FEE_RATE = 0.07


def taker_fee(price: float, contracts: float = 1.0) -> float:
    """Kalshi taker fee in dollars: 0.07 * n * p * (1-p). Makers pay nothing.

    Matches observed fills to the cent (see docs/API_NOTES.md).
    """
    p = min(max(price, 0.0), 1.0)
    return FEE_RATE * contracts * p * (1.0 - p)


@dataclass(frozen=True)
class Edge:
    """Edge on the cheap side of one strike, net of the taker fee."""

    side: str            # "YES" or "NO"
    fair: float          # fair P(above strike)
    fair_side: float     # fair value of the side traded
    ask: float           # price paid
    fee: float
    edge: float          # fair_side - ask - fee, in dollars per contract

    @property
    def tradeable(self) -> bool:
        return self.edge > 0


def edge(fair_above: float, yes_ask: float | None,
         no_ask: float | None) -> Edge | None:
    """Pick the profitable side of a strike, net of fees.

    Only one side can be underpriced: YES fair is p, NO fair is 1-p, and the
    two asks sum to at least 1 in any book without a crossed market. Returns
    the better side, or None if neither is tradeable.

    Note on deriving asks from a Kalshi book: both lists returned by the
    orderbook endpoint are BIDS, so
        yes_ask = 1 - best_no_bid      no_ask = 1 - best_yes_bid
    See docs/API_NOTES.md.
    """
    cands = []
    if yes_ask is not None:
        fee = taker_fee(yes_ask)
        cands.append(Edge("YES", fair_above, fair_above, yes_ask, fee,
                          fair_above - yes_ask - fee))
    if no_ask is not None:
        fee = taker_fee(no_ask)
        cands.append(Edge("NO", fair_above, 1.0 - fair_above, no_ask, fee,
                          (1.0 - fair_above) - no_ask - fee))
    if not cands:
        return None
    best = max(cands, key=lambda e: e.edge)
    return best if best.tradeable else None


# ---------------------------------------------------------------- calibration


def calibration_residual(pair: Pair, spot: float, fwd_points: float,
                         strike: float, vol: VolQuote, tau: float,
                         reference_digital: float) -> float:
    """|model - reference| at a GIVEN strike, in probability units.

    The gate from THESIS.md: before scanning a pair, the model must agree with
    the reference pricer (e.g. Bloomberg OVML) to within 1c on a digital the
    reference can also price. A larger residual is a convention error -- wrong
    forward, wrong clock, wrong smile -- not a trading opportunity.

    The strike must be passed explicitly and must be the same strike quoted to
    the reference pricer. An earlier version of this function priced "the ATM
    digital" at the model's own forward, which made the forward cancel out of
    both sides and left the check structurally blind to forward errors -- the
    single most likely convention mistake. Comparing at a fixed strike is what
    gives the gate any power.

    Note the limits of the gate (see `_digital_prob`): at weekly tenors a
    payout-measure error is only ~0.5c and will slip under a 1c tolerance. The
    gate catches gross errors, not subtle ones.
    """
    fwd = spot + fwd_points
    k_eff = pair.effective_strike(strike)
    sigma = smile_vol(vol, fwd, k_eff, tau)
    model = _digital_prob(pair, fwd, k_eff, sigma, tau)
    return abs(model - reference_digital)


CALIBRATION_TOLERANCE = 0.01


def gate(residual: float, tol: float = CALIBRATION_TOLERANCE) -> bool:
    """True if the pair is cleared for scanning."""
    return residual <= tol


# ---------------------------------------------------------------- book hygiene


def ladder_violations(rungs: list[tuple[float, float]],
                      strict: bool = True) -> list[tuple]:
    """Find no-arbitrage violations in a (strike, implied_prob) ladder.

    P(above K) must be decreasing in K: being above a lower strike is more
    likely. A ladder where a HIGHER strike carries a HIGHER bid is quoting
    stale or one-sided orders rather than prices -- the staleness signal in
    THESIS.md. Observed live: GBPUSD >1.329 bid 12c while >1.331 bid 41c.

    strict=True (default) flags only p_high > p_low, a genuinely impossible
    ordering. Equal adjacent prices are NOT flagged: Kalshi quotes in whole
    cents, so a flat run is explained by tick granularity and by one
    participant quoting one price across many strikes. That pattern is real but
    it is `flat_blocks`'s job to report, and counting it here buries the
    impossible orderings in noise.

    strict=False also flags equal adjacent prices (weak monotonicity).

    Returns [(K_low, p_low, K_high, p_high), ...] per violation.
    """
    ordered = sorted(rungs)
    out = []
    for (k1, p1), (k2, p2) in zip(ordered, ordered[1:]):
        if (p2 > p1) if strict else (p2 >= p1):
            out.append((k1, p1, k2, p2))
    return out


def flat_blocks(rungs: list[tuple[float, float]],
                min_len: int = 3) -> list[list[float]]:
    """Find runs of >= min_len consecutive strikes quoted at the same price.

    A participant quoting one price across many strikes is not pricing
    volatility; within such a block every strike but the most favourable is
    dominated -- the "zero-vol quoting" mechanism in THESIS.md. Observed live:
    USDBRL quoted 0.00/1.00 across all 20 strikes; USDSEK 0.89 ask across ~20.

    Returns the strike lists of each block.
    """
    ordered = sorted(rungs)
    blocks, run = [], [ordered[0]] if ordered else []
    for prev, cur in zip(ordered, ordered[1:]):
        if cur[1] == prev[1]:
            run.append(cur)
        else:
            if len(run) >= min_len:
                blocks.append([k for k, _ in run])
            run = [cur]
    if len(run) >= min_len:
        blocks.append([k for k, _ in run])
    return blocks


# ---------------------------------------------------------------- pair registry

PAIRS = {
    "USDCHF": Pair("USDCHF", usd_is_base=True, tick=1e-4),
    "USDSEK": Pair("USDSEK", usd_is_base=True, tick=1e-4),
    "USDBRL": Pair("USDBRL", usd_is_base=True, tick=1e-4),
    "USDJPY": Pair("USDJPY", usd_is_base=True, tick=1e-2),
    "USDMXN": Pair("USDMXN", usd_is_base=True, tick=1e-4),
    "USDNOK": Pair("USDNOK", usd_is_base=True, tick=1e-4),
    "GBPUSD": Pair("GBPUSD", usd_is_base=False, tick=1e-4),
    "EURUSD": Pair("EURUSD", usd_is_base=False, tick=1e-4),
}

# Kalshi series ticker -> pair
SERIES_PAIR = {
    "KXUSDCHFAW": "USDCHF", "KXUSDSEKAW": "USDSEK", "KXUSDBRLAW": "USDBRL",
    "KXGBPUSDAW": "GBPUSD", "KXUSDMXNAW": "USDMXN", "KXEURUSDAW": "EURUSD",
    "KXUSDJPYAW": "USDJPY", "KXUSDNOKAW": "USDNOK",
}


def settlement_datetime(year: int, month: int, day: int,
                        hour_et: int = 17) -> datetime:
    """Kalshi FX weeklies settle 5pm ET. Returns a UTC datetime.

    ET is UTC-4 during EDT (Mar-Nov). Uses a fixed -4 offset, correct for the
    EDT window; revisit for contracts expiring under EST.
    """
    return datetime(year, month, day, hour_et + 4, 0, tzinfo=timezone.utc)
