#!/usr/bin/env python3
"""Phase 1 of docs/TEST_PLAN.md: are the probabilities right? No trading.

    python scripts/bt_phase1.py build --period development     price every ladder on the 15-minute grid
    python scripts/bt_phase1.py score --period development     1A to 1C from the built tables
    python scripts/bt_phase1.py build --shift-hours 24          1D placebo: LSEG as it stood a day earlier
    python scripts/bt_phase1.py build --swap                    1D placebo: each pair follows another pair's moves
    python scripts/bt_phase1.py placebo                         1B at the headline horizon for the real run and both placebos

The holdout period is opened only by passing --period holdout, once, after the development
results are committed.

build writes data/vendor/backtest/phase1/<period>/
    ladders.parquet   one row per ladder per grid time: spot, forward, forecast spread, variance forecasts
    model.parquet     one row per contract per grid time: the model's probability
score reads those, joins Kalshi's quotes from the minute table and the recorded results.

Fixed before any result (clarifying the plan where it left a choice open):
  * grid: every quarter hour from a ladder's opening to 15 minutes before settlement, market open
  * horizons scored: 30 minutes, 2 hours, 6 hours, 24 hours and 72 hours before settlement
  * the headline horizon for 1A and 1B is 6 hours
  * 1A uses one move per pair per settlement time, however many ladders share it
  * 1B headline uses one contract per ladder: the two-sided one whose average of model
    probability and Kalshi mid is nearest 50%, so the choice favours neither forecaster
  * a Kalshi quote counts as two-sided when both a bid and an offer are present
  * excluded pairs: USDINR, USDIDR, USDMYR. USDBRL, USDCNY, USDPHP only when spot is under 10 minutes old

Added after the first development run (run 10), because that run showed the rule above for a
"two-sided" quote lets in placeholder quotes such as 1c bid, 99c offered, whose midpoint of 50c
is not a forecast and flatters the model:
  * every 1B and 1C table is repeated for quotes no wider than 20c and no wider than 10c
  * 1A also reports the variance of standardised moves under each volatility forecast
"""
import argparse, math, sys, time, warnings
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data" / "vendor" / "backtest" / "phase1"
PERIODS = {"development": ("2026-09-08", "2026-10-30"), "holdout": ("2026-11-01", "2026-12-26")}
EXCLUDED = {"USDINR", "USDIDR", "USDMYR"}
# the pairs with ladders through the development period. In the holdout these are the primary set;
# pairs first listed in December are built and scored apart (--set new).
PRIMARY = ["AUDUSD", "EURUSD", "GBPUSD", "NZDUSD", "USDBRL", "USDCAD", "USDCHF", "USDINR", "USDJPY", "USDMXN", "USDNOK", "USDSEK"]


def base(a):
    return a.period + ("_new" if a.set == "new" else "")
FRESH_ONLY = {"USDBRL", "USDCNY", "USDPHP"}
HORIZONS = [0.5, 2, 6, 24, 72]                             # hours before settlement
HEADLINE = 6
# placebo: each pair is given the next pair's path since the ladder opened
SWAP = dict(zip(["EURUSD", "USDJPY", "GBPUSD", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "USDNOK", "USDMXN", "USDSEK", "USDBRL"],
                ["USDJPY", "GBPUSD", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "USDNOK", "USDMXN", "USDSEK", "USDBRL", "EURUSD"]))
BAR = pd.Timedelta(minutes=1)


def grid_times(opens, T):
    import fx_pricer as fp
    g = pd.date_range(pd.Timestamp(opens).ceil("15min"), pd.Timestamp(T) - pd.Timedelta(minutes=15), freq="15min")
    return [t for t in g if fp.session_date(t.to_pydatetime()).weekday() < 5]


def build_event(job):
    """Price one ladder at every grid time. Returns (ladder rows, contract rows)."""
    import fx_pricer as fp
    from bt_feed import Replay, S
    global _R
    try:
        r = _R
    except NameError:
        r = _R = Replay(books="none")
    pair, event, T, opens, shift_h, swap = job
    c = S.ccy(pair)
    lad, con = [], []
    r.lseg_shift = timedelta(hours=shift_h)
    times = grid_times(opens, T)
    if swap:                                               # placebo: only the headline horizon is needed
        import lseg_store as ls
        times = [t for t in times if abs((T - t).total_seconds() / 3600 - HEADLINE) < 1e-6]
        other = S.ccy(swap)
    for t in times:
        try:
            r.now = t.to_pydatetime()
            r.spot = None
            if swap:
                a0, b0 = ls.level_at(c, opens + pd.Timedelta(minutes=30)), ls.level_at(other, opens + pd.Timedelta(minutes=30))
                b1 = ls.level_at(other, t - pd.Timedelta(minutes=1), asof=t)
                if not (a0 and b0 and b1):
                    continue
                k = ((b1[0] + b1[1]) / 2) / ((b0[0] + b0[1]) / 2)
                r.spot = (a0[0] * k, a0[1] * k)
            q = r.quotes(c)
            if not q or not q["vol"].get("SW"):
                continue
            if pair in FRESH_ONLY and q["spot_age_s"] > 600:
                continue
            rows, _ = r.price(t, pair, event, T=T)
        except Exception as e:
            lad.append(dict(event=event, pair=pair, t=t, T=T, error=f"{type(e).__name__}: {str(e)[:60]}"))
            continue
        if not rows:
            continue
        x = rows[0]
        eff = pd.Timestamp(x["eff"]).to_pydatetime()
        st, pooled = r.stats(c), r.pooled({S.ccy(p) for p, _, _ in r.ladders(r.now)} | {c})
        prof = None
        if pooled:
            own = st["profile"] if st else pooled
            prof = [(a + b) / 2 for a, b in zip(own, pooled)]
        now = r.now
        w_week = fp.total_var(now, eff, {"SW": q["vol"]["SW"]}, prof) if eff > now else 0.0
        w_real = st["realised_day"] ** 2 * fp.var_time(now, eff, prof) if st and st["n"] >= 30 and eff > now else np.nan
        lad.append(dict(event=event, pair=pair, t=t, T=T, eff=pd.Timestamp(eff), spot=x["spot"], fwd=x["fwd"], sd=x["sd_pct"] / 100,
                        w_week=w_week, w_real=w_real, spot_age_s=q["spot_age_s"], has_on="ON" in q["vol"], flags=x["flags"], error=None))
        con += [dict(event=event, t=t, ticker=k["ticker"], fair=k["fair_yes"]) for k in rows]
    return lad, con


def build(a):
    from bt_feed import Replay
    lo, hi = (pd.Timestamp(x, tz="UTC") for x in PERIODS[a.period])
    r = Replay(books="none")
    t = r.ladder_table
    t = t[(t.Tts >= lo) & (t.Tts < hi) & ~t.pair.isin(EXCLUDED)]
    t = t[t.pair.isin(PRIMARY)] if a.set == "primary" else t[~t.pair.isin(PRIMARY)]
    if a.pairs:
        t = t[t.pair.isin(a.pairs.split(","))]
    jobs = [(p, e, T, o, a.shift_hours, SWAP.get(p) if a.swap else None) for p, e, T, o in zip(t.pair, t.event_ticker, t.Tts, t.opens)]
    if a.swap:
        jobs = [j for j in jobs if j[5]]
    if a.max:
        jobs = jobs[:: max(1, len(jobs) // a.max)]
    out = OUT / (base(a) + (f"_shift{a.shift_hours}h" if a.shift_hours else "") + ("_swap" if a.swap else "") + a.out_suffix)
    out.mkdir(parents=True, exist_ok=True)
    print(f"{a.period}: {len(jobs)} ladders settling {lo.date()} to {hi.date()} (exclusive), LSEG shifted {a.shift_hours}h", flush=True)
    lad, con, t0 = [], [], time.time()
    with ProcessPoolExecutor(a.workers) as pool:
        for k, (l, c) in enumerate(pool.map(build_event, jobs, chunksize=4), 1):
            lad += l
            con += c
            if k % 50 == 0:
                print(f"  {k} of {len(jobs)} ladders, {len(con):,} contract rows ({time.time() - t0:.0f}s)", flush=True)
    L, C = pd.DataFrame(lad), pd.DataFrame(con)
    L.to_parquet(out / "ladders.parquet", index=False)
    C.to_parquet(out / "model.parquet", index=False)
    err = L.error.notna().sum() if "error" in L else 0
    print(f"ladder-moments {len(L):,} ({err} errors), contract rows {len(C):,}, ladders priced {L.event.nunique()} of {len(jobs)}; "
          f"written to {out.relative_to(ROOT)} ({time.time() - t0:.0f}s)", flush=True)
    if err:
        print(L[L.error.notna()].error.value_counts().head(5).to_string(), flush=True)


# ---------------------------------------------------------------------------------- scoring

def load(period, sub=""):
    import kac_store as ks
    d = OUT / (period + sub)
    L = pd.read_parquet(d / "ladders.parquet")
    L = L[L.error.isna()].copy()
    C = pd.read_parquet(d / "model.parquet")
    L["h"] = ((L["T"] - L.t).dt.total_seconds() / 3600).round(4)
    con = ks.contracts()[["market_ticker", "event_ticker", "result", "settle_value", "strike_type", "floor_strike", "cap_strike"]]
    return L, C, con


def with_quotes(C, times=None):
    """Attach Kalshi's best bid and offer, as known at each row's time, from the minute table."""
    import kac_store as ks
    parts = []
    for ev, g in C.groupby("event", sort=False):
        q = ks.quotes(ev)
        if q.empty:
            continue
        q = q[["minute", "market_ticker", "yes_bid", "yes_ask", "yes_bid_size", "yes_ask_size"]].rename(columns={"market_ticker": "ticker"})
        q["known"] = q.minute + BAR
        g = g.sort_values("t")
        m = pd.merge_asof(g, q.sort_values("known"), left_on="t", right_on="known", by="ticker", direction="backward")
        parts.append(m)
    m = pd.concat(parts, ignore_index=True)
    m["mid"] = (m.yes_bid + m.yes_ask) / 2
    m["two_sided"] = m.yes_bid.notna() & m.yes_ask.notna()
    m["quote_age_min"] = (m.t - m.known).dt.total_seconds() / 60
    return m


def boot(days, fn, draws=2000, level=0.90):
    import bt_stats as st
    d = st.day_bootstrap(days, fn, draws=draws, seed=7)
    return st.interval(d, level)


def logit_fit(X, y, iters=50):
    """Logistic regression by Newton's method. X includes the constant. Returns coefficients."""
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ b))
        w = p * (1 - p)
        H = X.T @ (X * w[:, None]) + 1e-8 * np.eye(X.shape[1])
        step = np.linalg.solve(H, X.T @ (y - p))
        b += step
        if np.abs(step).max() < 1e-9:
            break
    return b


def score_moves(L, con, race=True):
    import bt_stats as st
    print("\n=== 1A  Does the exchange rate move as far as the model says?")
    sv = con.dropna(subset=["settle_value"]).groupby("event_ticker").settle_value.first()
    x = L[L.h.isin(HORIZONS)].copy()
    x["S"] = x.event.map(sv)
    x = x.dropna(subset=["S"])
    x = x[x.sd > 0]
    x = x.sort_values("event").drop_duplicates(["pair", "T", "h"])           # one move per pair per settlement time
    x["z"] = np.log(x.S / x.fwd) / x.sd
    x["day"] = x["T"].dt.strftime("%Y-%m-%d")
    x["r2"] = np.log(x.S / x.fwd) ** 2
    rows = []
    for h, g in list(x.groupby("h")) + [("all", x)]:
        z, days = g.z.values, g.day.values
        lo, hi = boot(days, lambda i: float(np.mean(z[i] ** 2)))
        u = st.pit(z)
        dec = np.histogram(u, bins=10, range=(0, 1))[0] / len(u)
        rows.append(dict(hours_before=h, moves=len(g), days=g.day.nunique(), mean_z=z.mean(), variance=float(np.mean(z ** 2)), lo90=lo, hi90=hi,
                         beyond_2sd=float((np.abs(z) > 2).mean()), expected_beyond_2sd=0.0455, pit_min_decile=dec.min(), pit_max_decile=dec.max()))
    t = pd.DataFrame(rows)
    print(t.round(3).to_string(index=False))
    head = t[t.hours_before == HEADLINE].iloc[0]
    ok = 0.8 <= head.variance <= 1.25 and head.lo90 <= 1 <= head.hi90
    print(f"headline ({HEADLINE} hours before): variance of standardised moves {head.variance:.3f}, 90% interval {head.lo90:.3f} to {head.hi90:.3f}. "
          f"Pass mark 0.8 to 1.25 with the interval including 1: {'PASS' if ok else 'FAIL'}")
    print("by pair at the headline horizon:")
    g = x[x.h == HEADLINE].groupby("pair").agg(moves=("z", "size"), variance=("z", lambda v: float(np.mean(v ** 2))), mean_z=("z", "mean")).round(3)
    print(g.sort_values("variance").to_string())
    print("with and without an overnight volatility quote (all horizons up to 24 hours):")
    y = x[x.h <= 24]
    print(y.groupby("has_on").agg(moves=("z", "size"), variance=("z", lambda v: float(np.mean(v ** 2)))).round(3).to_string())
    if not race:                                           # a rehearsal prints nothing built from real prices
        return ok
    print("\nvolatility forecast race, QLIKE loss (lower is better; 0 is a perfect forecast):")
    race = []
    for h, g in list(x[x.w_real.notna() & (x.w_week > 0)].groupby("h")):
        cand = {"model (curve)": g.sd ** 2, "one-week only": g.w_week, "realised": g.w_real, "blend of model and realised": (g.sd ** 2 + g.w_real) / 2}
        race.append(dict(hours_before=h, moves=len(g), **{k: st.qlike(v.values, g.r2.values) for k, v in cand.items()},
                         implied_over_realised=float(np.median(g.sd ** 2 / g.w_real))))
    print(pd.DataFrame(race).round(3).to_string(index=False))
    print("variance of standardised moves under each volatility forecast (1 is right; below 1 means the forecast is too wide):")
    cal = []
    for h, g in list(x[x.w_real.notna() & (x.w_week > 0)].groupby("h")):
        cand = {"model (curve)": g.sd ** 2, "one-week only": g.w_week, "realised": g.w_real, "blend of model and realised": (g.sd ** 2 + g.w_real) / 2}
        row = dict(hours_before=h, moves=len(g))
        for k, v in cand.items():
            zz, days = (g.r2 / v).values, g.day.values
            lo, hi = boot(days, lambda i: float(zz[i].mean()), draws=1000)
            row[k] = f"{zz.mean():.2f} ({lo:.2f}-{hi:.2f})"
        cal.append(row)
    print(pd.DataFrame(cal).to_string(index=False))
    return ok


def score_forecasts(L, C, con):
    import bt_stats as st
    print("\n=== 1B  Is the model a better forecaster than the Kalshi price?")
    res = con.set_index("market_ticker").result
    c = C.merge(L[["event", "t", "pair", "T", "h"]], on=["event", "t"])
    c = c[c.h.isin(HORIZONS)]
    c = with_quotes(c)
    c["y"] = c.ticker.map(res).map({"yes": 1.0, "no": 0.0})
    c = c.dropna(subset=["y"])
    c["day"] = c["T"].dt.strftime("%Y-%m-%d")
    two = c[c.two_sided].copy()
    print(f"contract observations at the scored horizons: {len(c):,}; with a two-sided Kalshi quote: {len(two):,} ({len(two) / max(len(c), 1):.0%})")
    two["near"] = ((two.fair + two.mid) / 2 - 0.5).abs()
    two["spread"] = two.yes_ask - two.yes_bid
    one = two.sort_values("near").drop_duplicates(["event", "h"])
    print(f"width of the two-sided quotes: median {two.spread.median() * 100:.0f}c; no wider than 10c {(two.spread <= 0.10).mean():.0%}, "
          f"no wider than 20c {(two.spread <= 0.20).mean():.0%}, wider than 50c {(two.spread > 0.50).mean():.0%}")
    rows = []
    samples = [("one contract per ladder", one), ("all two-sided contracts", two)]
    for w in (0.20, 0.10):
        tw = two[two.spread <= w + 1e-9]
        samples += [(f"one per ladder, quote within {w * 100:.0f}c", tw.sort_values("near").drop_duplicates(["event", "h"])),
                    (f"all contracts, quote within {w * 100:.0f}c", tw)]
    for label, d in samples:
        for h, g in d.groupby("h"):
            pm, pk, y, days = g.fair.values, g.mid.values, g.y.values, g.day.values
            diff = (pm - y) ** 2 - (pk - y) ** 2
            lo, hi = boot(days, lambda i: float(diff[i].mean()))
            rows.append(dict(sample=label, hours_before=h, n=len(g), days=g.day.nunique(), brier_model=st.brier(pm, y), brier_kalshi=st.brier(pk, y),
                             difference=diff.mean(), lo90=lo, hi90=hi, log_model=st.log_score(pm, y), log_kalshi=st.log_score(pk, y)))
    t = pd.DataFrame(rows)
    print(t.round(4).to_string(index=False))
    head = t[(t["sample"] == "one contract per ladder") & (t.hours_before == HEADLINE)].iloc[0]
    ok = head.difference < 0 and head.hi90 < 0
    print(f"headline (one contract per ladder, {HEADLINE} hours before): Brier model {head.brier_model:.4f}, Kalshi {head.brier_kalshi:.4f}, "
          f"difference {head.difference:+.4f}, 90% interval {head.lo90:+.4f} to {head.hi90:+.4f}. Pass mark negative with the interval excluding zero: {'PASS' if ok else 'FAIL'}")
    for w in (0.20, 0.10):
        hh = t[(t["sample"] == f"one per ladder, quote within {w * 100:.0f}c") & (t.hours_before == HEADLINE)]
        if len(hh):
            hh = hh.iloc[0]
            print(f"same headline with quotes no wider than {w * 100:.0f}c ({int(hh.n)} ladders): model {hh.brier_model:.4f}, Kalshi {hh.brier_kalshi:.4f}, "
                  f"difference {hh.difference:+.4f}, 90% interval {hh.lo90:+.4f} to {hh.hi90:+.4f}: {'negative, interval excludes zero' if hh.hi90 < 0 else 'NOT distinguishable from zero' if hh.lo90 < 0 else 'favours Kalshi'}")
    print("decomposition and reliability below use quotes no wider than 20c at the headline horizon")
    g = two[(two.h == HEADLINE) & (two.spread <= 0.20 + 1e-9)]
    for name, p in (("model", g.fair.values), ("Kalshi mid", g.mid.values)):
        m = st.murphy(p, g.y.values)
        print(f"  {name}: reliability {m['reliability']:.4f} (0 is perfect), resolution {m['resolution']:.4f} (higher is better), uncertainty {m['uncertainty']:.4f}, Brier {m['brier']:.4f}")
        print("     band  n  forecast  happened:", "  ".join(f"[{k}: {n}, {f:.2f}, {o:.2f}]" for k, n, f, o in st.reliability_table(p, g.y.values)))
    print("does either forecast add to the other? outcome on both, all two-sided contracts at the headline horizon (weights near 1 and 0 mean the first is enough):")
    lg = lambda p: np.log(np.clip(p, 0.005, 0.995) / (1 - np.clip(p, 0.005, 0.995)))
    X = np.column_stack([np.ones(len(g)), lg(g.fair.values), lg(g.mid.values)])
    b = logit_fit(X, g.y.values)
    days, yv = g.day.values, g.y.values
    bm = boot(days, lambda i: float(logit_fit(X[i], yv[i])[1]), draws=400)
    bk = boot(days, lambda i: float(logit_fit(X[i], yv[i])[2]), draws=400)
    print(f"  weight on the model {b[1]:.2f} (90% interval {bm[0]:.2f} to {bm[1]:.2f}); weight on Kalshi's price {b[2]:.2f} ({bk[0]:.2f} to {bk[1]:.2f})")
    print("favourite and longshot check: Kalshi mid band against how often the contract paid (quotes no wider than 20c, all horizons):")
    tight = two[two.spread <= 0.20 + 1e-9].copy()
    tight["band"] = pd.cut(tight.mid, [0, 0.05, 0.15, 0.3, 0.5, 0.7, 0.85, 0.95, 1.0])
    f = tight.groupby("band").agg(n=("y", "size"), kalshi_mid=("mid", "mean"), paid=("y", "mean"), model=("fair", "mean")).round(3)
    print(f.to_string())
    print("by pair at the headline horizon (quotes no wider than 20c): Brier difference, negative favours the model")
    bp = g.assign(d=(g.fair - g.y) ** 2 - (g.mid - g.y) ** 2).groupby("pair").agg(n=("d", "size"), ladders=("event", "nunique"), difference=("d", "mean")).round(4)
    print(bp.sort_values("difference").to_string())
    return ok, two


def score_drift(L, C, con):
    print("\n=== 1C  Does Kalshi's price move toward the model?")
    c = C.merge(L[["event", "t", "pair", "T", "h"]], on=["event", "t"])
    c = c[(c.t.dt.minute == 0)]                                     # hourly sample of the grid keeps this tractable
    c = with_quotes(c)
    c = c[c.two_sided & (c.mid > 0.05) & (c.mid < 0.95) & (c.yes_ask - c.yes_bid <= 0.20 + 1e-9)]
    print("quotes no wider than 20c, mid between 5c and 95c, sampled on the hour")
    c["day"] = c["T"].dt.strftime("%Y-%m-%d")
    c["gap"] = c.fair - c.mid
    rows = []
    for mins in (15, 60, 240):
        f = c[["event", "t", "ticker"]].copy()
        f["t"] = f.t + pd.Timedelta(minutes=mins)
        f = with_quotes(f).rename(columns={"mid": "mid_later", "two_sided": "two_later"})
        f["t"] = f.t - pd.Timedelta(minutes=mins)
        m = c.merge(f[["event", "t", "ticker", "mid_later", "two_later"]], on=["event", "t", "ticker"])
        f2 = f.rename(columns={"yes_bid": "bid_later", "yes_ask": "ask_later"})[["event", "t", "ticker", "bid_later", "ask_later"]]
        m = m.merge(f2, on=["event", "t", "ticker"])
        m = m[m.two_later & (m.ask_later - m.bid_later <= 0.20 + 1e-9) & (m["T"] - m.t > pd.Timedelta(minutes=mins + 15))]
        m["move"] = m.mid_later - m.mid
        for label, d in (("all", m), ("Kalshi quote unchanged for 30 minutes or more", m[m.quote_age_min >= 30]), ("quote changed within 30 minutes", m[m.quote_age_min < 30])):
            if len(d) < 200:
                continue
            g, mv, days = d.gap.values, d.move.values, d.day.values
            slope = lambda i: float(np.dot(g[i], mv[i]) / max(np.dot(g[i], g[i]), 1e-12))
            lo, hi = boot(days, slope, draws=1000)
            rows.append(dict(minutes_later=mins, sample=label, n=len(d), days=d.day.nunique(), share_of_gap_closed=slope(np.arange(len(d))), lo90=lo, hi90=hi,
                             typical_gap=float(np.median(np.abs(g)))))
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print("share_of_gap_closed: of the gap between model and Kalshi mid, the fraction Kalshi's mid moved toward the model. 0 = no relation.")


def placebo(a):
    """1D: the 1B headline for the real run and for each placebo that has been built."""
    import bt_stats as st
    print("\n=== 1D  Placebos: the model fed the wrong information. 6 hours before settlement, Kalshi quotes no wider than 20c.")
    rows = []
    for label, sub in (("real", ""), ("LSEG as it stood 24 hours earlier", "_shift24h"), ("each pair given another pair's moves", "_swap")):
        if not (OUT / (base(a) + sub) / "ladders.parquet").exists():
            continue
        L, C, con = load(base(a), sub)
        res = con.set_index("market_ticker").result
        c = C.merge(L[["event", "t", "pair", "T", "h"]], on=["event", "t"])
        c = with_quotes(c[c.h == HEADLINE])
        c["y"] = c.ticker.map(res).map({"yes": 1.0, "no": 0.0})
        c = c.dropna(subset=["y"])
        c = c[c.two_sided & c.pair.isin(SWAP) & (c.yes_ask - c.yes_bid <= 0.20 + 1e-9)]
        c["day"] = c["T"].dt.strftime("%Y-%m-%d")
        c["near"] = ((c.fair + c.mid) / 2 - 0.5).abs()
        one = c.sort_values("near").drop_duplicates(["event"])
        for name, d in (("one contract per ladder, quote within 20c", one), ("all contracts, quote within 20c", c)):
            diff = ((d.fair - d.y) ** 2 - (d.mid - d.y) ** 2).values
            lo, hi = boot(d.day.values, lambda i: float(diff[i].mean()))
            rows.append(dict(model_fed=label, sample=name, n=len(d), brier_model=st.brier(d.fair, d.y), brier_kalshi=st.brier(d.mid, d.y), difference=diff.mean(), lo90=lo, hi90=hi))
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print("difference = model minus Kalshi; negative favours the model. A placebo should not be negative.")


def recheck(a):
    """Compare a rebuild (build --out-suffix _recheck) with the build on file: every probability must be identical."""
    bad = 0
    for sub in ("", "_shift24h", "_swap"):
        new, old = OUT / (base(a) + sub + "_recheck"), OUT / (base(a) + sub)
        if not new.exists():
            continue
        for name, keys in (("ladders.parquet", ["event", "t"]), ("model.parquet", ["event", "t", "ticker"])):
            x, y = (pd.read_parquet(d / name).sort_values(keys).reset_index(drop=True) for d in (new, old))
            same = x.shape == y.shape and all(x[c].equals(y[c]) for c in x.columns)
            bad += not same
            print(f"  {'identical' if same else 'DIFFERENT'}: {old.name}/{name} ({len(y):,} rows)")
    print("rebuild identical to the build on file" if not bad else "REBUILD DIFFERS")
    raise SystemExit(1 if bad else 0)


def score(a):
    L, C, con = load(base(a))
    print(f"{base(a)}{' (REHEARSAL: invented outcomes)' if a.blind else ''}: {L.event.nunique()} ladders, {len(L):,} ladder-moments, {len(C):,} contract rows; pairs {sorted(L.pair.unique())}")
    ok_a = score_moves(L, con, race=not a.blind)
    ok_b, _ = score_forecasts(L, C, con)
    if not a.blind:                                        # 1C is built from real Kalshi prices, not outcomes: not shown in a rehearsal
        score_drift(L, C, con)
    print(f"\nPhase 1 on {a.period}: 1A {'PASS' if ok_a else 'FAIL'}, 1B {'PASS' if ok_b else 'FAIL'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["build", "score", "placebo", "recheck"])
    ap.add_argument("--period", choices=list(PERIODS), default="development")
    ap.add_argument("--pairs", default="")
    ap.add_argument("--max", type=int, default=0, help="build: only about this many ladders (for a trial run)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--shift-hours", type=int, default=0, help="build: placebo, read LSEG as it stood this many hours earlier")
    ap.add_argument("--swap", action="store_true", help="build: placebo, each pair follows another pair's moves")
    ap.add_argument("--set", default="primary", choices=["primary", "new"], help="the development pairs, or the pairs first listed in December")
    ap.add_argument("--blind", action="store_true", help="rehearsal: score against invented outcomes (kac_store._made_up)")
    ap.add_argument("--out-suffix", default="", help="build: write to a folder with this suffix (used to rebuild and compare)")
    a = ap.parse_args()
    import os
    if bool(os.environ.get("BT_BLIND")) and not a.blind:
        raise SystemExit("BT_BLIND is set in the environment but --blind was not given: refusing to run")
    if a.blind:
        os.environ["BT_BLIND"] = "1"
    if a.period == "holdout" and (a.pairs or a.max):
        raise SystemExit("the holdout is run whole: --pairs and --max are refused")
    if a.period == "holdout" and a.step != "build" and not a.blind and os.environ.get("BT_HOLDOUT_RUN") != "1":
        raise SystemExit("scoring the holdout for real is done once, by scripts/bt_holdout.py open")
    {"build": build, "score": score, "placebo": placebo, "recheck": recheck}[a.step](a)
