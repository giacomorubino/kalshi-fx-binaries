#!/usr/bin/env python3
"""Phase 0 of docs/TEST_PLAN.md: are the replay and its inputs sound? No outcomes are used.

    python scripts/bt_phase0.py parity     0.2  the replay against the live scanner's own log
    python scripts/bt_phase0.py parity --log-spot   the same with LSEG spot replaced by the spot the
                                           live scanner logged, to separate the code from the clock
    python scripts/bt_phase0.py parity --ticks      the same with spot taken from LSEG's tick history:
                                           the last quote at or before the logged second, which is
                                           what the live scanner read. Needs Workspace running.
    python scripts/bt_phase0.py fills      0.3  the fill simulator against the account's real fills

Detail tables go to data/vendor/backtest/phase0/ (git-ignored: they hold licensed values).
"""
import argparse, csv, sys, time, warnings
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "data" / "vendor" / "backtest" / "phase0"
LAST_BOOK_DAY = "2026-12-25"                               # the order book store ends here


def tick_spot(ld, c, ts, cache):
    """(bid, ask, age in seconds) of the last LSEG quote at or before `ts`, from tick history, or None."""
    key = (c, ts)
    if key not in cache:
        t = pd.Timestamp(ts).tz_convert("UTC").tz_localize(None)
        got = None
        for back in (3, 30, 240):                          # minutes; thin holiday markets can go quiet
            try:
                h = ld.get_history(universe=f"{c}=", interval="tick", start=(t - pd.Timedelta(minutes=back)).strftime("%Y-%m-%dT%H:%M:%S"),
                                   end=(t + pd.Timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%S"))
            except Exception:
                h = None
            time.sleep(0.3)
            if h is not None and len(h):
                h = h[["BID", "ASK"]].apply(pd.to_numeric, errors="coerce").dropna()
                h = h[h.index <= t]
                if len(h):
                    got = (float(h.BID.iloc[-1]), float(h.ASK.iloc[-1]), (t - h.index[-1]).total_seconds())
                    break
        cache[key] = got
    return cache[key]


def parity(a):
    """Re-price every ladder the live scanner logged, at the logged second, and compare."""
    from bt_feed import Replay
    ld, ticks, no_tick = None, {}, 0
    if a.ticks:
        import lseg_feed
        import lseg.data as ld
        lseg_feed.connect()
    logs = [f for f in sorted((ROOT / "data" / "scans").glob("scan_2026-??-??.csv")) if f.stem[5:] <= LAST_BOOK_DAY]
    d = pd.concat([pd.read_csv(f) for f in logs], ignore_index=True)
    r = Replay(quality=False)                              # these logs predate the quote filter
    groups = list(d.groupby(["event", "ts"], sort=False))
    if a.max:
        groups = groups[:: max(1, len(groups) // a.max)]
    print(f"log rows {len(d)} in {len(groups)} ladder-moments from {[f.name for f in logs]}", flush=True)
    out, t0 = [], time.time()
    for k, ((ev, ts), g) in enumerate(groups, 1):
        try:
            und = g[g.sd_pct > 0]
            r.spot = (float(und.spot.iloc[0]),) * 2 if a.log_spot and len(und) else None
            if a.ticks and len(und):
                r.spot = tick_spot(ld, g.pair.iloc[0][3:] if g.pair.iloc[0].startswith("USD") else g.pair.iloc[0][:3], ts, ticks)
                no_tick += r.spot is None
            rows, _ = r.price(ts, g.pair.iloc[0], ev, book_lag=1.0)
        except Exception as e:
            out += [dict(event=ev, ts=ts, ticker=t, error=f"{type(e).__name__}: {str(e)[:80]}") for t in g.ticker]
            continue
        new = {x["ticker"]: x for x in rows}
        for x in g.itertuples():
            n = new.get(x.ticker)
            if n is None:
                out.append(dict(event=ev, ts=ts, ticker=x.ticker, error="not priced by the replay"))
                continue
            num = lambda v: None if v in ("", None) or pd.isna(v) else float(v)
            out.append(dict(event=ev, ts=ts, ticker=x.ticker, pair=x.pair, error=None, decided=x.sd_pct == 0,
                            fair_log=x.fair_yes, fair=n["fair_yes"], sd_log=x.sd_pct, sd=n["sd_pct"],
                            spot_log=x.spot, spot=n["spot"], lo_log=x.fair_lo, lo=n["fair_lo"], hi_log=x.fair_hi, hi=n["fair_hi"],
                            ybid_log=num(x.yes_bid), ybid=num(n["yes_bid"]), yask_log=num(x.yes_ask), yask=num(n["yes_ask"]),
                            flags_log=x.flags if isinstance(x.flags, str) else "", flags=n["flags"]))
        if k % 100 == 0:
            print(f"  {k} of {len(groups)} ({time.time() - t0:.0f}s)", flush=True)
    t = pd.DataFrame(out)
    OUT.mkdir(parents=True, exist_ok=True)
    t["seconds_after_bar"] = pd.to_datetime(t.ts, utc=True).dt.second + 60 * (pd.to_datetime(t.ts, utc=True).dt.minute % 15 > 0)
    t.to_parquet(OUT / ("parity_log_spot.parquet" if a.log_spot else "parity_ticks.parquet" if a.ticks else "parity.parquet"), index=False)
    if a.ticks:
        ages = [v[2] for v in ticks.values() if v]
        print(f"tick spot found for {len(ages)} of {len(ticks)} ladder-moments (minute bar used for the other {no_tick}); "
              f"the quote was typically {pd.Series(ages).median():.1f}s old, 95% under {pd.Series(ages).quantile(0.95):.0f}s")
    ok = t[t.error.isna()].copy()
    ok["d_fair"] = (ok.fair - ok.fair_log).abs()
    ok["d_spot_bp"] = (ok.spot / ok.spot_log - 1).abs() * 1e4
    ok["d_sd"] = ((ok.sd - ok.sd_log) / ok.sd_log.where(ok.sd_log > 0)).abs()
    same = lambda a_, b_: (a_.isna() & b_.isna()) | ((a_ - b_).abs() < 1e-9)
    ok["book_same"] = same(ok.ybid, ok.ybid_log) & same(ok.yask, ok.yask_log)
    print(f"rows compared {len(ok)} of {len(t)}; not reproduced: {t.error.notna().sum()} {t.error.dropna().value_counts().head(3).to_dict()}")
    print(f"fair value within 1c: {(ok.d_fair <= 0.01).mean():.1%} | within 2c: {(ok.d_fair <= 0.02).mean():.1%} | "
          f"median gap {ok.d_fair.median() * 100:.2f}c, 95th percentile {ok.d_fair.quantile(0.95) * 100:.2f}c, largest {ok.d_fair.max() * 100:.1f}c")
    print(f"spot gap, basis points: median {ok.d_spot_bp.median():.2f}, 95th percentile {ok.d_spot_bp.quantile(0.95):.2f}")
    print(f"forecast spread relative gap: median {ok.d_sd.median():.1%}, 95th percentile {ok.d_sd.quantile(0.95):.1%}")
    print(f"best bid and offer identical: {ok.book_same.mean():.1%}")
    und = ok[~ok.decided]
    print(f"undecided contracts only ({len(und)}): within 1c {(und.d_fair <= 0.01).mean():.1%}; "
          f"with identical spot ({int((und.d_spot_bp < 0.05).sum())}): within 1c {(und[und.d_spot_bp < 0.05].d_fair <= 0.01).mean():.1%}")
    print("by pair, share within 1c:", ok.groupby("pair").apply(lambda x: round((x.d_fair <= 0.01).mean(), 3)).sort_values().head(8).to_dict())
    near = und.d_fair > 0.01
    sg = (und.fair - und.fair_log)
    print(f"signed fair-value gap on undecided rows, cents: mean {sg.mean() * 100:+.3f}, median {sg.median() * 100:+.3f}; "
          f"replay higher on {(sg > 0.0005).mean():.0%}, lower on {(sg < -0.0005).mean():.0%}")
    print(f"undecided rows off by more than 1c: {int(near.sum())}; their median forecast spread {und[near].sd.median():.3f}% against {und[~near].sd.median():.3f}% for the rest; "
          f"their median spot gap {und[near].d_spot_bp.median():.2f} bp")
    if a.log_spot:
        print("(diagnostic run: spot taken from the live log, so this is not the pass-mark test)")
    else:
        print("PASS" if (ok.d_fair <= 0.01).mean() >= 0.95 and t.error.notna().mean() < 0.05 else "FAIL", "(pass mark: within 1c on 95% of rows)")


def fills(a):
    """Replay the account's real taker fills at their real times."""
    from bt_fill import Fills, fee
    sim, n, same, fee_same, rows = Fills(), 0, 0, 0, []
    for r in csv.DictReader(open(ROOT / "data" / "fills.csv", encoding="utf-8")):
        if r["is_taker"].lower() not in ("true", "1"):
            continue
        if r["created_time"][:10] > LAST_BOOK_DAY:
            continue
        side = r["outcome_side"].lower()
        paid, cnt = float(r["no_price_dollars"] if side == "no" else r["yes_price_dollars"]), float(r["count_fp"])
        when = datetime.fromisoformat(r["created_time"].replace("Z", "+00:00")) - timedelta(milliseconds=50)
        got = sim.execute(r["ticker"], side, paid, cnt, when)
        n += 1
        good = got["filled"] == cnt and abs(got["avg"] - paid) < 1e-9
        same += good
        f_real, f_sim = float(r["fee_cost"] or 0), fee(paid, cnt)
        fee_same += abs(f_real - f_sim) < 0.00011
        rows.append((r["created_time"][:19], r["ticker"], side, cnt, paid, got["filled"], got["avg"], f_real, f_sim, "ok" if good else "DIFFERENT"))
    for x in rows:
        print("  %s %-28s %-3s wanted %5.0f at %.2f | simulated %5.0f at %s | fee real %.4f simulated %.4f | %s" % x)
    print(f"taker fills in the period the store covers: {n}; reproduced exactly: {same}; fee equal to a hundredth of a cent: {fee_same}")
    print("PASS" if same == n and n else "FAIL", "(pass mark: every taker fill reproduced)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("check", choices=["parity", "fills"])
    ap.add_argument("--max", type=int, default=0, help="parity: sample about this many ladder-moments")
    ap.add_argument("--log-spot", action="store_true", help="parity: use the spot the live scanner logged")
    ap.add_argument("--ticks", action="store_true", help="parity: use LSEG tick history for spot")
    a = ap.parse_args()
    {"parity": parity, "fills": fills}[a.check](a)
