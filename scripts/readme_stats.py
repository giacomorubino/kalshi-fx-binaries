"""Builds the numbers behind the README's Performance section from the stored replay results.

    python scripts/readme_stats.py

Reads the backtest and out-of-sample (OOS) replay output under data/vendor/backtest/phase2 and writes
results/perf_*.csv and results/perf_stats.json. Those files hold derived figures only (profit by settlement
day, simulated runs, summary statistics); no exchange or vendor data is written. Nothing here reruns a test:
the replay output is read as it was produced, and the pass-mark figures are recomputed the same way
(same resampling, same seed) so they match docs/BACKTEST_RESULTS.md.
"""
import json, sys, types
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import bt_phase2 as P
import bt_stats as st

RES = ROOT / "results"
PERIODS = (("backtest", "development"), ("oos", "holdout"))
COINS, MC_RUNS, MC_SHOWN = 10_000, 10_000, 40


def load(period):
    a = types.SimpleNamespace(period=period, set="primary", pairs=None, blind=False)
    days = P.days_of(a)
    d = P.with_expected(P.settled_only(P.genuine(pd.read_parquet(P.named(a, "trades.parquet")), a), "fills across all runs"))
    fav = P.settled_only(P.genuine(pd.read_parquet(P.named(a, "favourites.parquet")), a), "benchmark fills")
    orders = json.loads(P.named(a, "orders.json").read_text())
    built = json.loads((P.where(a) / "build.json").read_text())
    return a, days, d, fav, orders, built


def taken_later(b, period):
    """Did a real trader later buy the same side at the replay's price or better? (as bt_phase2.realism)"""
    lo, hi = P.PERIODS[period]
    t = P.real_trades(set(b.ticker), pd.Timestamp(lo) - pd.Timedelta(days=9), hi)
    by = {k: g for k, g in t.groupby("market_ticker")}
    out = []
    for r in b.itertuples():
        g = by.get(r.ticker)
        if g is None:
            out.append(False)
            continue
        px = g.yes_price if r.side == "YES" else g.no_price
        out.append(bool(((g.taker_outcome_side == r.side.lower()) & (px <= r.limit + 1e-9) & (g.ts > r.fill_t)).any()))
    return np.array(out)


def one(key, period):
    a, days, d, fav, orders, built = load(period)
    base = d[(d.run == "live") & (d["mode"] == "fixed20")]
    n = len(days)
    x, dol, e, nf = P.by_day(base, days), P.by_day(base, days, "out"), P.by_day(base, days, "exp_profit"), base.groupby("day").size().reindex(days).fillna(0).values
    cum = np.cumsum(x)
    dd = np.r_[0.0, cum] - np.maximum.accumulate(np.r_[0.0, cum])
    boot = P.boot_mean(x)                                           # 5,000 draws of whole settlement days, seed 7: the registered bound
    sh = st.day_bootstrap(np.arange(n), lambda i: st.sharpe(x[i]), draws=5000, seed=7)
    sd, down = x.std(ddof=1), float(np.sqrt(np.mean(np.minimum(x, 0.0) ** 2)))
    wk = P.week_of(days)
    weeks = sorted(set(wk))
    wsum = np.array([x[wk == w].sum() for w in weeks])
    M = np.array([P.by_day(d[(d.run == r) & (d["mode"] == "fixed20")], days) for r in P.RUNS]).T
    ds = st.deflated_sharpe(x, trials=len(P.RUNS), trial_sharpe_sd=float(np.std([st.sharpe(M[:, j]) for j in range(M.shape[1])], ddof=1)))
    live = d[(d.run == "live") & (d["mode"] == "live")].sort_values("fill_t")
    o = orders["live|fixed20"]
    up, dn = x[x > 0], x[x < 0]
    fp = base.pnl.values
    tl = taken_later(base, period)
    # money at work: a fill's dollars are out from the fill until its ladder settles. The flat stake has no bankroll behind it
    flow = pd.concat([pd.Series(base.out.values, index=pd.to_datetime(base.fill_t, utc=True).values),
                      pd.Series(-base.out.values, index=pd.to_datetime(base.eff, utc=True).values)])
    at_work = flow.groupby(level=0).sum().sort_index().cumsum()

    # ---- benchmarks: buy the favourites, and the same trades with the side chosen by a coin
    bm = {}
    for name in ("fav", "fav_tight"):
        g = fav[fav.run == name]
        fx, fo = P.by_day(g, days), P.by_day(g, days, "out")
        f = lambda i: x[i].sum() / dol[i].sum() - fx[i].sum() / fo[i].sum() if dol[i].sum() > 0 and fo[i].sum() > 0 else np.nan
        db = st.day_bootstrap(np.arange(n), f, draws=5000, seed=7)
        bm[name] = dict(fills=int(len(g)), dollars=float(fo.sum()), profit=float(fx.sum()), per_dollar=float(fx.sum() / fo.sum()),
                        scanner_less=float(f(np.arange(n))), lo90=float(np.nanquantile(db, .05)), hi90=float(np.nanquantile(db, .95)))
    rng, b = np.random.default_rng(5), base[base.tier != "LOCK"]    # the first 1,000 coins are the ones reported in docs/BACKTEST_RESULTS.md
    won_opp = (b.result != b.side.str.lower()) & b.result.isin(["yes", "no"])
    opp_cost = (b.opp_n * b.opp_price + 0.07 * b.opp_n * b.opp_price * (1 - b.opp_price)).fillna(0).values
    opp_pnl = np.where(b.opp_n > 0, b.opp_n * won_opp - opp_cost, 0.0)
    per = np.empty(COINS)
    for k in range(COINS):
        heads = rng.random(len(b)) < 0.5
        per[k] = np.where(heads, b.pnl.values, opp_pnl).sum() / np.where(heads, b.out.values, opp_cost).sum()
    mine = float(b.pnl.sum() / b.out.sum())
    pd.DataFrame(dict(per_dollar=np.round(per, 6))).to_csv(RES / f"perf_coin_{key}.csv", index=False)

    # ---- Monte Carlo: runs of the same length made by drawing the period's settlement days with replacement
    idx = np.random.default_rng(7).integers(0, n, (MC_RUNS, n))
    paths = np.c_[np.zeros(MC_RUNS), np.cumsum(x[idx], axis=1)]
    q = np.quantile(paths, [.05, .25, .5, .75, .95], axis=0)
    mc = pd.DataFrame(dict(day=np.arange(n + 1), p5=q[0], p25=q[1], p50=q[2], p75=q[3], p95=q[4], mean=paths.mean(axis=0)))
    for i in range(MC_SHOWN):
        mc[f"run{i + 1}"] = paths[i]
    mc.round(2).to_csv(RES / f"perf_mc_{key}.csv", index=False)
    end = paths[:, -1]
    low = np.minimum.accumulate(paths, axis=1).min(axis=1)

    daysf = pd.DataFrame(dict(date=days, period=key, fills=nf.astype(int), dollars=np.round(dol, 2), profit=np.round(x, 2)))
    weeksf = pd.DataFrame(dict(week=weeks, period=key, fills=[int(nf[wk == w].sum()) for w in weeks],
                               dollars=[round(float(dol[wk == w].sum()), 2) for w in weeks], profit=np.round(wsum, 2)))
    s = dict(
        period=[days[0], days[-1]], settlement_days=n, days_with_a_fill=int((dol > 0).sum()), weeks=len(weeks), pairs=int(base.pair.nunique()),
        ladders=int(built["ladders"]), ladder_scans=int(built["moments"]), contract_prices=int(sum(built["seen"]["live"].values())),
        orders=int(o.get("tickets", 0)), orders_filled=int(o.get("tickets_filled", 0)), fills=int(len(base)), contracts=int(base.filled.sum()),
        dollars=float(dol.sum()), fees=float(base.fee.sum()), profit=float(x.sum()), per_dollar=float(x.sum() / dol.sum()),
        per_day=float(x.mean()), sd_day=float(sd), lower95=float(np.quantile(boot, .05)), upper95=float(np.quantile(boot, .95)),
        sharpe_day=float(st.sharpe(x)), sharpe_year=float(st.sharpe(x) * np.sqrt(252)),
        sharpe_year_lo=float(np.quantile(sh, .025) * np.sqrt(252)), sharpe_year_hi=float(np.quantile(sh, .975) * np.sqrt(252)),
        sortino_year=float(x.mean() / down * np.sqrt(252)) if down > 0 else None,
        deflated_sharpe_probability=float(ds["probability"]), sharpe_of_best_worthless_run=float(ds["benchmark"]),
        t_stat=float(x.mean() / (sd / np.sqrt(n))), p_bootstrap=float((boot <= 0).mean()), p_sign_flip=float(st.permutation_p(x)),
        t_weeks=float(wsum.mean() / (wsum.std(ddof=1) / np.sqrt(len(wsum)))), weeks_up=int((wsum > 0).sum()),
        max_drawdown=float(dd.min()), best_day=float(x.max()), worst_day=float(x.min()), best_day_share=float(x.max() / x.sum()),
        days_up=int((x > 0).sum()), days_down=int((x < 0).sum()), avg_up_day=float(up.mean()), avg_down_day=float(dn.mean()),
        profit_factor_days=float(up.sum() / -dn.sum()), profit_factor_fills=float(fp[fp > 0].sum() / -fp[fp < 0].sum()),
        fills_won=float((fp > 0).mean()), avg_price_paid=float((base.cost.sum()) / base.filled.sum()),
        expected_profit=float(e.sum()), realised_over_expected=float(x.sum() / e.sum()),
        taken_later=dict(fills=int(tl.sum()), dollars=float(base.out[tl].sum()), profit=float(base.pnl[tl].sum())),
        never_taken=dict(fills=int((~tl).sum()), dollars=float(base.out[~tl].sum()), profit=float(base.pnl[~tl].sum())),
        capital=dict(stake=float(P.STAKE), starting_bankroll=None, reinvested=False, peak_at_work=float(at_work.max()),
                     peak_at=str(at_work.idxmax()), most_paid_for_one_day=float(dol.max())),
        live_sizing=dict(starts_at=float(P.START), fills=int(len(live)), dollars=float(live.out.sum()), profit=float(live.pnl.sum()),
                         ends_at=float(P.START + live.pnl.sum())),
        favourites=bm["fav"], favourites_tight=bm["fav_tight"],
        coin=dict(coins=COINS, scanner=mine, mean=float(per.mean()), p5=float(np.quantile(per, .05)), p95=float(np.quantile(per, .95)),
                  best=float(per.max()), beaten=float((per < mine).mean()), p=float((per >= mine).mean()), beaten_first_1000=float((per[:1000] < mine).mean())),
        monte_carlo=dict(runs=MC_RUNS, ahead=float((end > 0).mean()), median=float(np.median(end)), mean=float(end.mean()),
                         p5=float(np.quantile(end, .05)), p95=float(np.quantile(end, .95)), behind_at_some_point=float((low < 0).mean())))
    return s, daysf, weeksf


def main():
    RES.mkdir(exist_ok=True)
    J, D, W = {}, [], []
    for key, period in PERIODS:
        J[key], d, w = one(key, period)
        D.append(d); W.append(w)
    days = pd.concat(D, ignore_index=True)
    days["cumulative"] = days.profit.cumsum().round(2)
    days.to_csv(RES / "perf_days.csv", index=False)
    pd.concat(W, ignore_index=True).to_csv(RES / "perf_weeks.csv", index=False)
    (RES / "perf_stats.json").write_text(json.dumps(J, indent=1))
    for k, s in J.items():
        print(f"{k}: days {s['settlement_days']}, fills {s['fills']}, paid ${s['dollars']:,.2f}, profit ${s['profit']:+,.2f} ({s['per_dollar']:+.1%}), per day ${s['per_day']:+.3f}, "
              f"lower bound ${s['lower95']:+.3f}, Sharpe {s['sharpe_day']:.3f} a day / {s['sharpe_year']:.2f} a year, coins beaten {s['coin']['beaten']:.2%}, "
              f"Monte Carlo runs ahead {s['monte_carlo']['ahead']:.1%}")


if __name__ == "__main__":
    main()
