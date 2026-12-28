#!/usr/bin/env python3
"""Phase 0 of docs/TEST_PLAN.md, the input checks (0.1 and 0.4 to 0.8). No contract result is used.

    python scripts/bt_inputs.py            all checks, printed; tables to data/vendor/backtest/phase0/

0.1  how often a volatility quote fails the quality filter
0.4  overnight volatility: error of rebuilding it, on the currencies that have a real quote
0.5  two-week volatility: error of rebuilding it, and how often it is needed at all
0.6  spot coverage at scan times
0.7  LSEG price against Kalshi's settlement rate, and whether the scanner's allowance covers it
0.8  forward points where LSEG has none

Development period: 8 September to 29 October 2026. Holdout period: 1 November to 25 December.
"""
import math, sys, warnings
from datetime import timedelta
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import fx_pricer as fp
import kac_store as ks
import lseg_store as ls
from lseg_history import CCYS

OUT = ROOT / "data" / "vendor" / "backtest" / "phase0"
DEV_END, HOLD_START = pd.Timestamp("2026-10-30", tz="UTC"), pd.Timestamp("2026-11-01", tz="UTC")
BAR = pd.Timedelta(minutes=1)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)


def grid(freq="1h"):
    """Moments the FX market was open between the first and last day of the order book store."""
    g = pd.date_range("2026-09-08", "2026-12-25 22:00", freq=freq, tz="UTC")
    return g[[fp.session_date(t.to_pydatetime()).weekday() < 5 for t in g]]


def asof(df, g):
    """For each moment in g: bid, ask and time of the last bar finished by then."""
    i = df.index.searchsorted(g - BAR, side="right") - 1
    ok = i >= 0
    j = np.where(ok, i, 0)
    out = pd.DataFrame({"bid": np.where(ok, df.bid.values[j], np.nan), "ask": np.where(ok, df.ask.values[j], np.nan)}, index=g)
    out["at"] = pd.Series(df.index[j], index=g).where(ok)
    return out


def judged(q):
    """Add mid, market-hours age, and the two quality tests to an asof() frame."""
    q = q.copy()
    q["mid"] = (q.bid + q.ask) / 2
    q["age_h"] = [np.nan if pd.isna(a) else fp.market_hours(a.to_pydatetime(), t.to_pydatetime()) for t, a in zip(q.index, q["at"])]
    q["old"] = q.age_h > fp.VOL_MAX_AGE_H
    q["wide"] = (q.ask - q.bid) > fp.VOL_MAX_WIDTH * q.mid
    q["ok"] = q.bid.notna() & q.ask.notna() & (q.bid > 0) & (q.ask >= q.bid) & ~q.old & ~q.wide
    return q


def period(index):
    return np.where(index < DEV_END, "development", np.where(index >= HOLD_START, "holdout", "gap"))


def quality(g, Q):
    print("\n=== 0.1 quote quality: share of open-market hours on which the quote would be refused")
    rows = []
    for c in CCYS:
        r = {"ccy": c}
        for item, tag in (("vol_on", "overnight"), ("vol_1w", "one-week")):
            q = Q.get((c, item))
            if q is None:
                r[tag] = "no history"
                continue
            have = q.bid.notna()
            r[tag] = f"{1 - q.ok.mean():.1%}"
            r[tag + " too old"] = f"{(q.old & have).mean():.1%}"
            r[tag + " too wide"] = f"{(q.wide & have).mean():.1%}"
        rows.append(r)
    t = pd.DataFrame(rows).fillna("")
    print(t.to_string(index=False))
    t.to_csv(OUT / "quote_quality.csv", index=False)


def overnight(g, Q):
    print("\n=== 0.4 overnight volatility rebuilt for the currencies that have a real quote (error in volatility points)")
    have = [c for c in CCYS if (c, "vol_on") in Q]
    # business-time scaling depends only on the moment: spread one-week variance by the model's clock
    scale = []
    for t in g:
        now = t.to_pydatetime()
        e_on, e_w, d0 = fp.tenor_expiry(now, "ON"), fp.tenor_expiry(now, "SW"), fp.session_date(now)
        d_on, d_w = (e_on.date() - d0).days, (e_w.date() - d0).days
        v_on, v_w = fp.var_time(now, e_on), fp.var_time(now, e_w)
        scale.append(math.sqrt(d_w * v_on / (v_w * d_on)) if v_w > 0 and d_on > 0 and v_on > 0 else np.nan)
    scale = pd.Series(scale, index=g)
    on = pd.DataFrame({c: Q[c, "vol_on"].mid.where(Q[c, "vol_on"].ok) for c in have})
    wk = pd.DataFrame({c: Q[c, "vol_1w"].mid.where(Q[c, "vol_1w"].ok) for c in have})
    half = pd.DataFrame({c: (Q[c, "vol_on"].ask - Q[c, "vol_on"].bid).where(Q[c, "vol_on"].ok) / 2 for c in have})
    ratio = on / wk
    # realised: the pair's own daily move over the previous 90 days, on the same clock
    real = pd.DataFrame(index=g, columns=have, dtype=float)
    for c in have:
        cache = {}
        for t in g:
            day = t.normalize()
            if day not in cache:
                try:
                    s = ls.history_stats(c, day)
                    cache[day] = s["realised_day"] if s["n"] >= 30 else np.nan
                except Exception:
                    cache[day] = np.nan
            real.at[t, c] = cache[day]
    out = []
    for c in have:
        others = ratio.drop(columns=c)
        m1 = wk[c] * scale
        m2 = wk[c] * others.median(axis=1).where(others.notna().sum(axis=1) >= 3)
        now_var = (real[c] ** 2) * pd.Series([fp.var_time(t.to_pydatetime(), fp.tenor_expiry(t.to_pydatetime(), "ON")) for t in g], index=g)
        d_on = pd.Series([(fp.tenor_expiry(t.to_pydatetime(), "ON").date() - fp.session_date(t.to_pydatetime())).days for t in g], index=g)
        r_vol = np.sqrt(now_var * 365 / d_on) * 100
        m3 = np.sqrt((m1 ** 2 + r_vol ** 2) / 2)
        for name, pred in (("business-time", m1), ("cross-section", m2), ("realised blend", m3), ("one-week flat", wk[c])):
            e = (pred - on[c]).dropna()
            for per in ("development", "holdout"):
                x = e[period(e.index) == per]
                h = half[c].reindex(x.index)
                out.append(dict(ccy=c, method=name, period=per, n=len(x), bias=x.mean(), typical=x.abs().median(), p90=x.abs().quantile(0.9),
                                level=on[c].reindex(x.index).median(), half_gap=h.median(), within_half_gap=(x.abs() <= h).mean()))
    t = pd.DataFrame(out)
    t.to_csv(OUT / "overnight_rebuild.csv", index=False)
    s = t.groupby(["period", "method"]).agg(currencies=("ccy", "nunique"), bias=("bias", "median"), typical_error=("typical", "median"),
                                           p90_error=("p90", "median"), quote_level=("level", "median"), half_gap=("half_gap", "median"),
                                           within_half_gap=("within_half_gap", "median")).round(3)
    print(s.to_string())
    best = s.loc["development"].typical_error.idxmin()
    print(f"smallest typical error on the development period: {best}. Pass mark (typical error at most half the quote's own gap): "
          f"{'PASS' if s.loc[('development', best), 'typical_error'] <= s.loc[('development', best), 'half_gap'] else 'FAIL'} on development, "
          f"{'PASS' if s.loc[('holdout', best), 'typical_error'] <= s.loc[('holdout', best), 'half_gap'] else 'FAIL'} on holdout")
    print("business-time by currency, development:")
    print(t[(t.method == "business-time") & (t.period == "development")][["ccy", "n", "bias", "typical", "p90", "level", "half_gap", "within_half_gap"]].round(3).to_string(index=False))
    print(f"overnight over one-week ratio: median {ratio.stack().median():.2f}; what the clock predicts: median {scale.median():.2f}")


def two_week(g, Q):
    print("\n=== 0.5 two-week volatility")
    out = []
    for c in CCYS:
        if (c, "vol_2w") not in Q or (c, "vol_1m") not in Q:
            continue
        a, b, m = Q[c, "vol_1w"], Q[c, "vol_2w"], Q[c, "vol_1m"]
        ok = a.ok & b.ok & m.ok
        w1, w4 = a.mid ** 2 * 7, m.mid ** 2 * 30
        est = np.sqrt((w1 + (w4 - w1) * 7 / 23) / 14)
        e, e0 = (est - b.mid)[ok], (a.mid - b.mid)[ok]
        out.append(dict(ccy=c, n=int(ok.sum()), level=b.mid[ok].median(), interp_bias=e.mean(), interp_typical=e.abs().median(), interp_p95=e.abs().quantile(0.95),
                        flat_typical=e0.abs().median(), half_gap=((b.ask - b.bid) / 2)[ok].median()))
    t = pd.DataFrame(out).round(3)
    print(t.to_string(index=False))
    t.to_csv(OUT / "two_week_rebuild.csv", index=False)
    # how often does a ladder's horizon run past the one-week expiry?
    c = ks.contracts()
    ev = c.groupby("event_ticker").agg(opens=("opens", "min"), settles=("settles", "max")).reset_index()
    need = tot = 0
    for o, s in zip(ev.opens, ev.settles):
        for t0 in pd.date_range(o.ceil("1h"), s, freq="6h"):
            tot += 1
            need += s.to_pydatetime() > fp.tenor_expiry(t0.to_pydatetime(), "SW")
    print(f"ladder-moments (every 6 hours of every ladder's life) whose settlement falls after the one-week option expiry: {need} of {tot} ({need / max(tot, 1):.2%})")


def spot_cover():
    print("\n=== 0.6 spot at scan times: share of quarter-hours, while a ladder was open, with an LSEG quote under 10 minutes old")
    c = ks.contracts()
    ev = c.groupby(["event_ticker", "pair"]).agg(opens=("opens", "min"), settles=("settles", "max")).reset_index()
    rows = []
    for pair, e in ev.groupby("pair"):
        cc = ls.ccy(pair)
        try:
            idx = ls.spot(cc).index
        except Exception:
            rows.append(dict(pair=pair, moments=0, fresh="no spot file")); continue
        times = pd.DatetimeIndex(np.unique(np.concatenate([pd.date_range(o.ceil("15min"), s, freq="15min").values for o, s in zip(e.opens, e.settles)]))).tz_localize("UTC")
        times = times[[fp.session_date(t.to_pydatetime()).weekday() < 5 for t in times]]
        i = idx.searchsorted(times - BAR, side="right") - 1
        age = pd.Series((times - (idx[np.maximum(i, 0)] + BAR)).total_seconds() / 60, index=times).where(i >= 0)
        last2h = pd.Series(False, index=times)
        for s in e.settles:
            last2h |= (times >= s - pd.Timedelta(hours=2)) & (times <= s)
        rows.append(dict(pair=pair, moments=len(times), fresh=f"{(age <= 10).mean():.1%}", fresh_last_2h=f"{(age[last2h.values] <= 10).mean():.1%}",
                         median_age_min=round(float(age.median()), 1)))
    t = pd.DataFrame(rows).sort_values("pair")
    print(t.to_string(index=False))
    t.to_csv(OUT / "spot_cover.csv", index=False)


def basis():
    print("\n=== 0.7 LSEG against Kalshi's settlement rate, basis points (hundredths of a percent)")
    print("Kalshi settles on the first print of the settlement minute, so the comparison is with LSEG's last quote BEFORE that instant.")
    c = ks.contracts()
    ev = c[c.settle_value.notna()].groupby(["event_ticker", "pair"], as_index=False).agg(settles=("settles", "max"), v=("settle_value", "first"))
    rows = []
    for e in ev.itertuples():
        try:
            sp = ls.spot(ls.ccy(e.pair))
        except Exception:
            continue
        T = e.settles + pd.Timedelta(minutes=1) if e.settles.minute in (29, 59) else e.settles
        b, a = T - BAR, T                                   # the minute that ends at the instant, and the one that starts at it
        if b not in sp.index:
            continue
        r = sp.loc[b]
        mid = (r.bid + r.ask) / 2
        after = (sp.loc[a].bid + sp.loc[a].ask) / 2 if a in sp.index else np.nan
        rows.append(dict(pair=e.pair, T=T, gap=(mid / e.v - 1) * 1e4, gap_after=(after / e.v - 1) * 1e4,
                         allow=max((r.ask - r.bid) / 2, 1.5e-4 * mid) / mid * 1e4))
    t = pd.DataFrame(rows)
    t["period"] = period(pd.DatetimeIndex(t["T"]))
    t["outside"] = t.gap.abs() > t.allow
    t.to_csv(OUT / "settlement_basis.csv", index=False)
    s = t[t.period != "gap"].groupby(["pair", "period"]).agg(ladders=("gap", "size"), bias=("gap", "mean"), typical=("gap", lambda x: x.abs().median()),
                                                             p95=("gap", lambda x: x.abs().quantile(0.95)), allowance=("allow", "median"),
                                                             outside_allowance=("outside", "mean")).round(2)
    print(s.unstack("period").to_string())
    for per in ("development", "holdout"):
        d = t[t.period == per]
        print(f"{per}: {len(d)} ladders with an LSEG quote in the minute before settlement; typical gap {d.gap.abs().median():.2f}, 95% within {d.gap.abs().quantile(0.95):.2f}; "
              f"outside the scanner's allowance on {d.outside.mean():.1%}; within 1.5 bp {(d.gap.abs() <= 1.5).mean():.1%}, 3 bp {(d.gap.abs() <= 3).mean():.1%}")
    print(f"for comparison, the last quote of the settlement minute itself (up to 59 seconds later): typical gap {t.gap_after.abs().median():.2f}, 95% within {t.gap_after.abs().quantile(0.95):.2f}")
    ev_n = ev.groupby("pair").size()
    got = t.groupby("pair").size().reindex(ev_n.index).fillna(0).astype(int)
    print("ladders with no LSEG quote in the minute before settlement:", {p: f"{ev_n[p] - got[p]} of {ev_n[p]}" for p in ev_n.index if ev_n[p] - got[p] > 0})


def forwards(g, Q):
    print("\n=== 0.8 forward points")
    for c in CCYS:
        if (c, "pts_1w") in Q:
            continue
        w = Q[c, "vol_1w"].mid.median()
        print(f"{c}: no forward points in LSEG. With a 10 percentage point interest-rate gap (an assumption, not data) the one-week forward sits "
              f"{10 * 7 / 365:.2f}% from spot, against a one-week forecast spread of about {w * math.sqrt(7 / 365):.2f}%: "
              f"{10 * 7 / 365 / (w * math.sqrt(7 / 365)):.2f} of a standard deviation, at most {40 * 10 * 7 / 365 / (w * math.sqrt(7 / 365)):.1f}c on an at-the-money weekly contract; "
              f"over a daily ladder's 7.5 hours it is {10 * 7.5 / 24 / 365:.3f}%, negligible")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    g = grid()
    Q = {}
    for c in CCYS:
        s = ls.surface(c)
        for item in ("vol_on", "vol_1w", "vol_2w", "vol_1m", "pts_1w"):
            if item in s and len(s[item]) > 50:
                Q[c, item] = judged(asof(s[item], g))
    print(f"open-market hours on the grid: {len(g)} (development {int((period(g) == 'development').sum())}, holdout {int((period(g) == 'holdout').sum())})")
    quality(g, Q)
    overnight(g, Q)
    two_week(g, Q)
    spot_cover()
    basis()
    forwards(g, Q)


if __name__ == "__main__":
    main()
