#!/usr/bin/env python3
"""Phase 2 of docs/TEST_PLAN.md: would the scanner have made money?

Run on the development period as a diagnostic after phase 1 failed (amendment 5, which also
fixes every choice made here). No file of the frozen scanner is changed: its pricing, tiering
and ticket code are called as they are, fed from the stores, with a simulated account.

    python scripts/bt_phase2.py build --period development    the scanner's candidates at every scan time, each variant
    python scripts/bt_phase2.py trade --period development    accounts, fills against recorded books, benchmarks
    python scripts/bt_phase2.py score --period development    the tables
    python scripts/bt_phase2.py realism --period development  where the profit comes from, and the replay against real trading

build writes data/vendor/backtest/phase2/<period>/
    signals_<variant>.pkl   per scan time and ladder: the contracts the scanner would ticket, and locked pairs
    rows.parquet            every contract with an offer that the live rules priced: quote, fair value, status
trade writes
    trades.parquet          one row per fill, every run and sizing
    orders.json             tickets sent and filled per run
    favourites.parquet      benchmark 1 fills
"""
import argparse, json, math, os, pickle, sys, time, warnings
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
OUT = ROOT / "data" / "vendor" / "backtest" / "phase2"
PERIODS = {"development": ("2026-09-08", "2026-10-30"), "holdout": ("2026-11-01", "2026-12-26")}
ET = "America/New_York"

# signals: name -> (pricing, minimum edge, seconds to the second look, drop the worst-case filter)
SIG = {"live": ("base", .04, 30, False), "implied": ("implied", .04, 30, False), "realised": ("realised", .04, 30, False),
       "noskew": ("noskew", .04, 30, False), "noworst": ("base", .04, 30, True), "edge2": ("base", .02, 30, False),
       "edge8": ("base", .08, 30, False), "delay5s": ("base", .04, 2.5, False), "spot1m": ("lag1", .04, 30, False)}
# the ten runs: name -> (signals used, seconds from the scan to the order reaching Kalshi)
RUNS = {"live": ("live", 60), "implied": ("implied", 60), "realised": ("realised", 60), "noskew": ("noskew", 60),
        "noworst": ("noworst", 60), "edge2": ("edge2", 60), "edge8": ("edge8", 60), "delay5s": ("delay5s", 5),
        "delay5m": ("live", 300), "spot1m": ("spot1m", 60)}
LABEL = {"live": "The live rules", "implied": "Implied volatility only", "realised": "Realised volatility only",
         "noskew": "No skew", "noworst": "No worst-case filter", "edge2": "Minimum edge 2c", "edge8": "Minimum edge 8c",
         "delay5s": "Order arrives after 5 seconds", "delay5m": "Order arrives after 5 minutes", "spot1m": "Spot one minute older"}
FAMILIES = ["base", "implied", "realised", "noskew", "lag1"]
PRICED_AT = {"base": 0.02}                                # the base pricing keeps levels down to 2c so three variants can share it
STAKE = 20.0
START = 100.0
# the pairs with ladders through the development period. In the holdout these are the primary set;
# pairs first listed in December are built, traded and scored apart (--set new).
PRIMARY = ["AUDUSD", "EURUSD", "GBPUSD", "NZDUSD", "USDBRL", "USDCAD", "USDCHF", "USDINR", "USDJPY", "USDMXN", "USDNOK", "USDSEK"]
THIN = ["USDSEK", "USDNOK"]                              # the replay bought over 40% of real volume here in development
HOLIDAY_WEEKS = ["2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27",
                 "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25"]
WATCHED = ["2026-12-24", "2026-12-25"]                   # the scanner was being written while these days' markets were on screen


def where(a):
    return OUT / (a.period + ("_new" if a.set == "new" else ""))


def named(a, name):
    """File name for an output that depends on outcomes; a rehearsal writes beside the real one, never over it."""
    stem, ext = name.rsplit(".", 1)
    return where(a) / f"{stem}{'_blind' if a.blind else ''}.{ext}"


def ladders_of(a):
    t = ladders_in(a.period, a.pairs)
    return t[t.pair.isin(PRIMARY)] if a.set == "primary" else t[~t.pair.isin(PRIMARY)]


def fixed(stake):
    """Settings that turn the scanner's sizing into a fixed stake per contract and side, with no account caps."""
    return dict(bankroll=1e9, max_trade=stake, probe_trade=stake, max_bet=1e9, max_per_settlement_frac=1.0, max_open_frac=1.0)


# ------------------------------------------------------------------------------------ build

def scan_times(opens, T):
    from bt_feed import S
    T, lo = pd.Timestamp(T), pd.Timestamp(opens).ceil("15min")
    near, far = pd.Timedelta(minutes=S.CFG["min_minutes"]), pd.Timedelta(days=S.CFG["max_days"])
    return [t for t in pd.date_range(lo, T, freq="15min")
            if near < T - t < far and not S.fx_shut(t.tz_convert(ET).to_pydatetime())]


def prep(x, min_edge, noworst):
    """A copy of a scanner row for one variant: offer levels that clear its minimum edge, and its worst-case rule."""
    from bt_feed import S
    y = dict(x)
    if "_levels" in y:
        y["_levels"] = [(p, n) for p, n in y["_levels"] if y["_fair_side"] - p - S.fee(p) >= min_edge]
        if noworst:
            y["worst"] = round(y["edge"] - S.CFG["model_err"], 4)
    return y


def num(v):
    return np.nan if v in ("", None) else float(v)


def build_event(job):
    """One ladder at every scan time of its life, every variant. The state that tracks how long a quote has sat still lives here."""
    from bt_feed import Replay, S, _SEEN as seen_prices
    global _R
    try:
        r = _R
    except NameError:
        r = _R = Replay(books="l2")
    pair, event, T, opens = job
    c, base_edge = S.ccy(pair), S.CFG["min_edge"]
    missed0, unpriced = Counter(r.missed), 0
    state = {v: {} for v in SIG}
    out, seen, errors, compact, moments = {v: [] for v in SIG}, {v: Counter() for v in SIG}, Counter(), [], 0
    try:
        for t in scan_times(opens, T):
            now = t.to_pydatetime()
            r.now = r.book_time = now
            seen_prices.clear()                            # answers remembered by the quick pricer belong to one scan time
            bk = r._books([m["ticker"] for m in r.markets(event)])
            if not any(y or n for y, n in bk.values()):
                continue                                   # no bid on either side of any contract: nothing can be bought
            moments += 1
            pooled = r.pooled({S.ccy(p) for p, _, _ in r.ladders(now)} | {c})
            fam = {}
            for f in FAMILIES:
                r.tweak, S.CFG["min_edge"] = (None if f == "base" else f), PRICED_AT.get(f, base_edge)
                try:
                    fam[f] = r.price(t, pair, event, T=T, pooled=pooled)
                except Exception as e:
                    errors[f"{type(e).__name__}: {str(e)[:50]}"] += 1
            unpriced += not fam.get("base", ([], []))[0]
            for v, (f, me, look, noworst) in SIG.items():
                rows, locks = fam.get(f, ([], []))
                if not rows:
                    continue
                mine = [prep(x, me, noworst) for x in rows]
                S.CFG["min_edge"] = me
                S.judge(mine, state[v], now)
                if any(x["status"] in S.HOT for x in mine):          # second look, as fx_scan.run does
                    r.tweak, S.CFG["min_edge"] = (None if f == "base" else f), PRICED_AT.get(f, base_edge)
                    again, _ = r.price(t, pair, event, T=T, pooled=pooled, deep=True, book_lag=look,
                                       only={x["ticker"] for x in mine if x["status"] in S.HOT})
                    again = [prep(x, me, noworst) for x in again]
                    S.CFG["min_edge"] = me
                    S.judge(again, state[v], now)
                    new = {x["ticker"]: x for x in again}
                    for i, x in enumerate(mine):
                        if x["status"] in S.HOT:
                            n = new.get(x["ticker"])
                            if n and n["status"] in S.HOT and n["side"] == x["side"]:
                                mine[i] = n
                            else:
                                x["status"] = "GONE"
                seen[v].update(x["status"] or "none" for x in mine if x["side"] != "")
                hot = [x for x in mine if x["status"] in S.HOT]
                if hot or locks:
                    out[v].append((t, event, rows[0]["eff"], hot, locks))
                if v == "live":
                    compact += [(t, event, pair, x["ticker"], x["fair_yes"], num(x["yes_bid"]), num(x["yes_ask"]), num(x["no_ask"]),
                                 x["side"], num(x["edge"]), num(x["worst"]), x["status"], x["age_min"])
                                for x in mine if x["yes_ask"] != "" or x["no_ask"] != ""]
    finally:
        S.CFG["min_edge"], r.tweak = base_edge, None
    cols = ["t", "event", "pair", "ticker", "fair", "yes_bid", "yes_ask", "no_ask", "side", "edge", "worst", "status", "age_min"]
    missed = Counter(r.missed) - missed0
    if unpriced:
        missed[f"scans with a book but nothing priced, {pair}"] = unpriced
    return event, out, seen, errors, pd.DataFrame(compact, columns=cols), moments, missed


def ladders_in(period, pairs=None):
    from bt_feed import Replay
    lo, hi = (pd.Timestamp(x, tz="UTC") for x in PERIODS[period])
    t = Replay(books="none").ladder_table
    t = t[(t.Tts >= lo) & (t.Tts < hi)]
    return t[t.pair.isin(pairs.split(","))] if pairs else t


def build(a):
    t = ladders_of(a)
    jobs = [(p, e, T, o) for p, e, T, o in zip(t.pair, t.event_ticker, t.Tts, t.opens)]
    if a.max:
        jobs = jobs[:: max(1, len(jobs) // a.max)]
    out = where(a)
    if a.recheck:                                          # a fifth of the ladders, rebuilt beside the build on file to be compared with it
        jobs, out = jobs[::5], where(a) / "recheck"
    out.mkdir(parents=True, exist_ok=True)
    print(f"{a.period}: {len(jobs)} ladders, {t.pair.nunique()} pairs, settling {PERIODS[a.period][0]} to {PERIODS[a.period][1]} (exclusive)", flush=True)
    sig, seen, errors, parts, moments, t0, missed = {v: {} for v in SIG}, {v: Counter() for v in SIG}, Counter(), [], 0, time.time(), Counter()
    with ProcessPoolExecutor(a.workers) as pool:
        for k, (event, o, s, e, comp, m, ms) in enumerate(pool.map(build_event, jobs, chunksize=2), 1):
            missed.update(ms)
            for v in SIG:
                for t_, ev, eff, hot, locks in o[v]:
                    sig[v].setdefault(t_, []).append((ev, eff, hot, locks))
                seen[v].update(s[v])
            errors.update(e)
            parts.append(comp)
            moments += m
            if k % 25 == 0:
                print(f"  {k} of {len(jobs)} ladders, {moments:,} ladder-moments with a book ({time.time() - t0:.0f}s)", flush=True)
    for v in SIG:
        (out / f"signals_{v}.pkl").write_bytes(pickle.dumps(sig[v]))
    rows = pd.concat(parts, ignore_index=True)
    rows.to_parquet(out / "rows.parquet", index=False)
    (out / "build.json").write_text(json.dumps(dict(ladders=len(jobs), moments=moments, seen={v: dict(seen[v]) for v in SIG},
                                                    errors=dict(errors), missed=dict(missed)), indent=1))
    print("inputs the stores could not supply (the scanner then prices on its fallbacks or skips the ladder, as it does live):")
    for k, n in sorted(missed.items()):
        print(f"   {n:6d} x {k}")
    if not missed:
        print("   none")
    print(f"ladder-moments with a book {moments:,}; contract rows with an offer {len(rows):,}; pricing errors {sum(errors.values())} ({time.time() - t0:.0f}s)")
    for k, n in errors.most_common(5):
        print(f"   {n} x {k}")
    print("contract-moments by status, per variant (a contract is counted at every scan it is seen):")
    print(pd.DataFrame({v: seen[v] for v in SIG}).fillna(0).astype(int).T.to_string(), flush=True)


# ------------------------------------------------------------------------------------ trade

class Account:
    """Cash and open positions. Payouts arrive at Kalshi's recorded settlement time.

    As on Kalshi, a contract is never held both ways: buying No while holding Yes closes Yes
    contracts one for one, and each closed pair pays its $1 at once."""

    def __init__(self, cash, info):
        self.cash, self.info, self.pos = cash, info, {}          # (ticker, side) -> [contracts, cost, eff, event, pays at]

    def pv(self):
        return sum(p[1] for p in self.pos.values())

    def holdings(self):
        out = {}
        for (tk, side), p in self.pos.items():
            if tk not in out or out[tk][1] < p[1]:
                out[tk] = (side, p[1])
        return out

    def settle(self, now):
        for key in [k for k, p in self.pos.items() if p[4] <= now]:
            n, cost = self.pos.pop(key)[:2]
            res = self.info[key[0]]["result"]
            self.cash += n if res == key[1].lower() else (cost if res not in ("yes", "no") else 0.0)

    def buy(self, k, f):
        i = self.info[k["ticker"]]
        self.cash -= f["cost"] + f["fee"]
        n, cost = f["filled"], f["cost"]
        other = (k["ticker"], "NO" if k["side"] == "YES" else "YES")
        o = self.pos.get(other)
        if o:
            m = min(n, o[0])
            self.cash += m
            cost, n = cost - cost * m / n, n - m
            o[1], o[0] = o[1] - o[1] * m / o[0], o[0] - m
            if o[0] < 1e-9:
                del self.pos[other]
        if n > 1e-9:
            p = self.pos.setdefault((k["ticker"], k["side"]), [0, 0.0, k["eff"], k["event"], i["pays"]])
            p[0] += n
            p[1] += cost


def contract_info():
    import kac_store as ks
    c = ks.contracts()
    pays = c.settled_at.where(c.settled_at.notna() & (c.settled_at >= c.settles), c.settles)
    return {t: dict(result=r, pays=p, T=s, value=v, pair=pr, frequency=f, event=e)
            for t, r, p, s, v, pr, f, e in zip(c.market_ticker, c.result, pays, c.settles, c.settle_value, c.pair, c.frequency, c.event_ticker)}


def simulate(sig, delay, cfg, cash, info, name, mode, opposite=False, once=None):
    """One run: the scanner's ticket code on a simulated account, orders filled against the recorded books.

    once: in the fixed-stake runs, the most ever paid (cost and fee) for one contract and side. The
    scanner would rebuild a position that buying the other side had closed; the fixed-stake rule is
    that each contract and side is built up to the stake once."""
    import bt_books as bb
    import kalshi_book as kb
    from bt_feed import S
    from bt_fill import Fills, fee
    saved = dict(S.CFG)
    S.CFG.update(cfg)
    acct, fills = Account(cash, info), Fills(book=bb.book)
    real = (S.account, S.holdings)
    S.account, S.holdings = (lambda: (acct.cash, acct.pv())), (lambda: acct.holdings())
    trades, sent, paid = [], Counter(), {}
    try:
        for t in sorted(sig):
            now = t.to_pydatetime()
            acct.settle(t)
            rows, locks = [], []
            for event, eff, hot, lk in sig[t]:
                rows += [dict(r) for r in hot]
                locks += [dict(l) for l in lk]
            rows += [dict(event=p[3], eff=p[2], status="") for p in acct.pos.values()]
            tks, bank, _, _ = S.make_tickets(rows, locks, now)
            src = {(r["ticker"], r["side"]): r for r in rows if r.get("ticker")}
            first, at = {}, now + timedelta(seconds=delay)
            for k in tks:
                n = k["count"]
                if k["tier"] == "LOCK" and k["event"] in first:      # as fx_trade.auto_send: match the first leg's fill
                    n = int(first[k["event"]])
                    if n < 1:
                        continue
                if once and k["tier"] != "LOCK":
                    n = min(n, int((once - paid.get((k["ticker"], k["side"]), 0.0) + 1e-9) // (k["limit"] + S.fee(k["limit"]))))
                    if n < 1:
                        sent["tickets_over_the_stake"] += 1
                        continue
                f = fills.execute(k["ticker"], k["side"], k["limit"], n, at)
                sent["tickets"] += 1
                sent["contracts_wanted"] += n
                if k["tier"] == "LOCK":
                    first.setdefault(k["event"], f["filled"])
                if f["filled"] < 1:
                    continue
                sent["tickets_filled"] += 1
                sent["contracts_filled"] += f["filled"]
                acct.buy(k, f)
                paid[k["ticker"], k["side"]] = paid.get((k["ticker"], k["side"]), 0.0) + f["cost"] + f["fee"]
                r = src.get((k["ticker"], k["side"]), {})
                row = dict(run=name, mode=mode, t=t, fill_t=pd.Timestamp(at), event=k["event"], ticker=k["ticker"], side=k["side"],
                           tier=k["tier"], limit=k["limit"], want=n, filled=f["filled"], avg=f["avg"], cost=f["cost"], fee=f["fee"],
                           fair=k["fair"], t_edge=k["edge"], t_worst=k["worst"], eff=k["eff"], bank=bank,
                           age_min=r.get("age_min", np.nan), drift_sd=r.get("drift_sd", np.nan), mf=num(r.get("mf", "")),
                           flags=r.get("flags", ""), fwd=r.get("fwd", np.nan), sd=r.get("sd_pct", np.nan) / 100,
                           why=k["why"], opp_price=np.nan, opp_n=0)
                if opposite:                                         # for the random-side benchmark: the other side, same second
                    b = bb.book(k["ticker"], at)
                    off = kb.offers(b, "no" if k["side"] == "YES" else "yes") if b else []
                    if off:
                        row["opp_price"], row["opp_n"] = off[0][0], int(min(f["filled"], math.floor(off[0][1] + 1e-9)))
                trades.append(row)
    finally:
        S.CFG.clear()
        S.CFG.update(saved)
        S.account, S.holdings = real
    return trades, dict(sent)


def favourites(rows, info, tight):
    """Benchmark 1: at every scan, buy each contract and side offered between 60c and 95c, up to the fixed stake, once."""
    import bt_books as bb
    from bt_fill import Fills, fee
    fills, spent, out = Fills(book=bb.book), {}, []
    r = rows
    if tight:
        r = r[(r.yes_ask + r.no_ask - 1) <= 0.20 + 1e-9]
    cand = pd.concat([r[(r.yes_ask >= 0.60) & (r.yes_ask <= 0.95)].assign(side="YES", ask=lambda d: d.yes_ask),
                      r[(r.no_ask >= 0.60) & (r.no_ask <= 0.95)].assign(side="NO", ask=lambda d: d.no_ask)])
    cand = cand.sort_values(["ticker", "t", "side"])            # contract by contract: no contract's fills depend on another's
    for t, ticker, side, ask, event in zip(cand.t, cand.ticker, cand.side, cand.ask, cand.event):
        key = (ticker, side)
        n = int((STAKE - spent.get(key, 0.0)) // (ask + fee(ask, 1)))
        if n < 1:
            continue
        f = fills.execute(ticker, side, ask, n, t.to_pydatetime() + timedelta(seconds=60))
        if f["filled"] < 1:
            continue
        spent[key] = spent.get(key, 0.0) + f["cost"] + f["fee"]
        out.append(dict(run="fav_tight" if tight else "fav", mode="fixed20", t=t, fill_t=t + pd.Timedelta(seconds=60), event=event,
                        ticker=ticker, side=side, tier="FAV", limit=ask, want=n, filled=f["filled"], avg=f["avg"], cost=f["cost"], fee=f["fee"]))
    return out


def settle_frame(tr, info):
    """Add the result, payout and profit to a table of fills."""
    d = pd.DataFrame(tr)
    if d.empty:
        return d
    g = lambda k: d.ticker.map(lambda t: info[t][k])
    d["pair"], d["frequency"], d["T"], d["result"], d["value"] = g("pair"), g("frequency"), g("T"), g("result"), g("value")
    won = d.result == d.side.str.lower()
    void = ~d.result.isin(["yes", "no"])
    d["payout"] = np.where(void, d.cost, np.where(won, d.filled, 0.0))
    d["won"] = won & ~void
    d["blind"] = bool(os.environ.get("BT_BLIND"))
    d["pnl"] = d.payout - d.cost - d.fee
    d["out"] = d.cost + d.fee
    d["day"] = d["T"].dt.strftime("%Y-%m-%d")
    d["void"] = void
    return d


def trade(a):
    out = where(a)
    info = contract_info()
    sig = {v: pickle.loads((out / f"signals_{v}.pkl").read_bytes()) for v in SIG}
    rows = pd.read_parquet(out / "rows.parquet")
    all_tr, orders, t0 = [], {}, time.time()
    for name, (v, delay) in ({} if a.benchmarks_only else RUNS).items():
        for mode, cfg, cash in (("fixed20", fixed(STAKE), 1e9), ("live", {}, START)):
            tr, sent = simulate(sig[v], delay, cfg, cash, info, name, mode, opposite=(name == "live" and mode == "fixed20"),
                                once=STAKE if mode == "fixed20" else None)
            all_tr += tr
            orders[f"{name}|{mode}"] = sent
            print(f"  {name:9s} {mode:8s} tickets {sent.get('tickets', 0):6d}, filled {sent.get('tickets_filled', 0):6d} ({time.time() - t0:.0f}s)", flush=True)
    for stake in (() if a.benchmarks_only else (5.0, 50.0)):
        tr, sent = simulate(sig["live"], 60, fixed(stake), 1e9, info, "live", f"fixed{stake:.0f}", once=stake)
        all_tr += tr
        orders[f"live|fixed{stake:.0f}"] = sent
    if not a.benchmarks_only:
        d = settle_frame(all_tr, info)
        d.to_parquet(named(a, "trades.parquet"), index=False)
        named(a, "orders.json").write_text(json.dumps(orders, indent=1))
    d = pd.read_parquet(named(a, "trades.parquet"))
    fav = settle_frame(favourites(rows, info, False) + favourites(rows, info, True), info)
    fav.to_parquet(named(a, "favourites.parquet"), index=False)
    print(f"fills written: {len(d):,} across runs; benchmark fills {len(fav):,} ({time.time() - t0:.0f}s)", flush=True)


# ------------------------------------------------------------------------------------ score

def days_of(a):
    return sorted(ladders_of(a).Tts.dt.strftime("%Y-%m-%d").unique())


def by_day(d, days, col="pnl"):
    return d.groupby("day")[col].sum().reindex(days).fillna(0.0).values if len(d) else np.zeros(len(days))


def boot_mean(x, draws=5000, seed=7, block=1):
    import bt_stats as st
    return st.day_bootstrap(np.arange(len(x)), lambda i: float(x[i].mean()), draws=draws, seed=seed, block=block)


def boot_ratio(num_, den, draws=5000, seed=7):
    import bt_stats as st
    return st.day_bootstrap(np.arange(len(num_)), lambda i: float(num_[i].sum() / den[i].sum()) if den[i].sum() > 0 else np.nan, draws=draws, seed=seed)


T95 = {1: 6.314, 2: 2.920, 3: 2.353, 4: 2.132, 5: 2.015, 6: 1.943, 7: 1.895, 8: 1.860, 9: 1.833, 10: 1.812, 11: 1.796, 12: 1.782}


def with_expected(d):
    """The scanner's own forecast of each fill's profit: contracts x model probability at the scan (central inputs,
    not the worst case), less what was actually paid and the fee. A locked pair's forecast is its locked gain."""
    d = d.copy()
    d["exp_profit"] = np.where(d.tier == "LOCK", d.filled * d.t_edge / 2, d.filled * d.fair - d.cost - d.fee)
    return d


def settled_only(d, what="fills"):
    """Leave out fills in contracts Kalshi has not settled, and say how many. Nothing is known about how they will settle,
    so they are neither a profit nor a loss, and their dollars are not counted."""
    if len(d) and d.void.any():
        v = d[d.void]
        print(f"left out, in contracts Kalshi has not settled: {len(v):,} {what}, ${v.out.sum():,.2f} paid, in {v.event.nunique()} ladders")
        d = d[~d.void].copy()
    return d


def genuine(d, a):
    """Refuse a file whose outcomes are not the kind this run asked for (real against rehearsal)."""
    if len(d) and "blind" in d and (d.blind.nunique() != 1 or bool(d.blind.iloc[0]) != bool(a.blind)):
        raise SystemExit("this file was settled on " + ("invented" if d.blind.iloc[0] else "real") + " outcomes, which is not what this run asked for")
    return d


def week_of(days):
    """Monday's date of each settlement day."""
    return pd.to_datetime(pd.Series(list(days))).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d").values


def marks(g, days, fav):
    """P1 to P3 on any set of fills: profit per settlement day with its lower bound, realised over expected,
    and the margin per dollar over buying the favourites as written (the same days resampled for both)."""
    import bt_stats as st
    x, o, e = by_day(g, days), by_day(g, days, "out"), by_day(g, days, "exp_profit")
    fx, fo = by_day(fav, days), by_day(fav, days, "out")
    lower = float(np.quantile(boot_mean(x), 0.05)) if len(g) else np.nan
    f = lambda i: (x[i].sum() / o[i].sum() if o[i].sum() > 0 else np.nan) - (fx[i].sum() / fo[i].sum() if fo[i].sum() > 0 else np.nan)
    idx = np.arange(len(days))
    diff = f(idx)
    lo = float(np.nanquantile(st.day_bootstrap(idx, f, draws=2000, seed=7), 0.05)) if len(g) else np.nan
    p2 = x.sum() / e.sum() if e.sum() > 0 else np.nan
    return dict(fills=len(g), dollars=round(float(o.sum()), 2), profit=round(float(x.sum()), 2),
                per_dollar=round(float(x.sum() / o.sum()), 4) if o.sum() else np.nan, per_day=round(float(x.mean()), 3), lower95=round(lower, 3),
                realised_over_expected=round(float(p2), 2), over_favourites=round(float(diff), 4), over_favourites_lo=round(lo, 4),
                P1=bool(x.mean() > 0 and lower > 0), P2=bool(p2 >= 0.5), P3=bool(diff > 0 and lo > 0))


def line(d, days):
    """Summary numbers of one set of fills."""
    x, o = by_day(d, days), by_day(d, days, "out")
    b = boot_mean(x)
    return dict(fills=len(d), contracts=int(d.filled.sum()) if len(d) else 0, dollars=o.sum(), profit=x.sum(),
                per_dollar=x.sum() / o.sum() if o.sum() else np.nan, per_day=x.mean(), lower95=float(np.quantile(b, 0.05)),
                days_traded=int((o > 0).sum()), win_days=int((x > 0).sum()), lose_days=int((x < 0).sum()))


def split(d, days, by, label):
    rows = []
    for k, g in d.groupby(by, observed=True):
        s = line(g, days)
        rows.append({label: k, "fills": s["fills"], "dollars": round(s["dollars"], 2), "profit": round(s["profit"], 2),
                     "per_dollar": round(s["per_dollar"], 4), "expected": round(g["exp_profit"].sum(), 2),
                     "win_rate": round(g.won.mul(g.filled).sum() / g.filled.sum(), 3),
                     "model_said": round(g.fair.mul(g.filled).sum() / g.filled.sum(), 3),
                     "price_paid": round(g.cost.sum() / g.filled.sum(), 3)})
    return pd.DataFrame(rows)


def markout(d):
    """Kalshi's midpoint some minutes after each fill, against the price paid and against the midpoint at the fill.
    A quote counts only once its minute has ended, and only if it is no wider than 20c."""
    import kac_store as ks
    parts = []
    for ev, g in d.groupby("event"):
        q = ks.quotes(ev)
        if q.empty:
            continue
        q = q[["minute", "market_ticker", "yes_bid", "yes_ask"]].rename(columns={"market_ticker": "ticker"})
        q["known"] = (q["minute"] + pd.Timedelta(minutes=1)).astype("datetime64[ns, UTC]")
        q = q.sort_values("known")
        x = g[["ticker", "side", "avg", "fill_t", "T", "filled"]].copy()
        x["fid"] = np.arange(len(x))
        x["at"] = x.fill_t.astype("datetime64[ns, UTC]")
        m0 = pd.merge_asof(x.sort_values("at"), q, left_on="at", right_on="known", by="ticker", direction="backward")
        good = m0.yes_bid.notna() & m0.yes_ask.notna() & (m0.yes_ask - m0.yes_bid <= 0.20 + 1e-9)
        mid0 = pd.Series(np.where(good, np.where(m0.side == "YES", (m0.yes_bid + m0.yes_ask) / 2, 1 - (m0.yes_bid + m0.yes_ask) / 2), np.nan), index=m0.fid.values)
        for mins in (5, 30, 60):
            y = x.copy()
            y["at"] = (y.fill_t + pd.Timedelta(minutes=mins)).astype("datetime64[ns, UTC]")
            y = y[y["at"] < y["T"]].sort_values("at")
            if y.empty:
                continue
            m = pd.merge_asof(y, q, left_on="at", right_on="known", by="ticker", direction="backward")
            m = m[m.yes_bid.notna() & m.yes_ask.notna() & (m.yes_ask - m.yes_bid <= 0.20 + 1e-9)]
            mid = np.where(m.side == "YES", (m.yes_bid + m.yes_ask) / 2, 1 - (m.yes_bid + m.yes_ask) / 2)
            m["move"] = mid - m.avg
            m["move_mid"] = mid - m.fid.map(mid0).values
            m["mins"] = mins
            parts.append(m[["mins", "move", "move_mid", "filled", "fill_t"]])
    return pd.concat(parts) if parts else pd.DataFrame(columns=["mins", "move", "move_mid", "filled", "fill_t"])


def bounds(events):
    """ticker -> (lo, hi]: the range of settlement rates that pays Yes, from the scanner's own reading of each contract."""
    import kac_store as ks
    from bt_feed import S
    c = ks.contracts()
    c = c[c.event_ticker.isin(events) & c.strike_type.notna()]
    out = {}
    for _, g in c.groupby("event_ticker"):
        ms = [dict(ticker=t, strike_type=st, floor_strike=None if pd.isna(lo) else float(lo), cap_strike=None if pd.isna(hi) else float(hi))
              for t, st, lo, hi in zip(g.market_ticker, g.strike_type, g.floor_strike, g.cap_strike)]
        for m, lo, hi in S.contracts(ms):
            out[m["ticker"]] = (lo, hi)
    return out


def shuffle_days(d, draws=2000, seed=3):
    """Give each settlement day's moves (in forecast-spread units) to another day's trades and settle on them."""
    b = bounds(set(d.event))
    d = d[(d.sd > 0) & d.value.notna() & d.fwd.notna() & (d.tier != "LOCK")].copy()
    d["z"] = np.log(d.value / d.fwd) / d.sd
    lo = d.ticker.map(lambda t: b[t][0]).astype(float).fillna(-np.inf).values
    hi = d.ticker.map(lambda t: b[t][1]).astype(float).fillna(np.inf).values
    yes_side, F, sd, n, cost = (d.side == "YES").values, d.fwd.values, d.sd.values, d.filled.values, (d.cost + d.fee).values

    def profit(z):
        s = F * np.exp(z * sd)
        yes = (s > lo) & (s <= hi)
        return n * (yes == yes_side) - cost

    agree = float(((profit(d.z.values) > -cost + 1e-9) == d.won.values).mean())
    d["key"] = d.pair + "|" + d.eff
    pool = {day: g.groupby("key").z.mean().values for day, g in d.groupby("day")}
    order = {day: {k: i for i, k in enumerate(sorted(g.key.unique()))} for day, g in d.groupby("day")}
    slot = np.array([order[day][k] for day, k in zip(d.day, d.key)])
    day_idx, names = pd.factorize(d.day)
    rng, tot = np.random.default_rng(seed), np.empty(draws)
    for k in range(draws):
        donor = rng.permutation(len(names))
        z = np.array([pool[names[donor[di]]][s % len(pool[names[donor[di]]])] for di, s in zip(day_idx, slot)])
        tot[k] = profit(z).sum()
    return dict(real=float(d.pnl.sum()), agree=agree, mean=float(tot.mean()), lo=float(np.quantile(tot, .05)), hi=float(np.quantile(tot, .95)),
                p=float((tot >= d.pnl.sum() - 1e-9).mean()), trades=len(d), days=len(names))


def score(a):
    import bt_stats as st
    pd.set_option("display.width", 250)
    out = where(a)
    d = settled_only(genuine(pd.read_parquet(named(a, "trades.parquet")), a), "fills across all runs")
    fav = settled_only(genuine(pd.read_parquet(named(a, "favourites.parquet")), a), "benchmark fills")
    orders = json.loads(named(a, "orders.json").read_text())
    built = json.loads((out / "build.json").read_text())
    days = days_of(a)
    if a.blind:
        print("\n*** REHEARSAL: every outcome below is invented (kac_store._made_up). None of these numbers is a result. ***")
    d = with_expected(d)
    d["hours"] = (d["T"] - d.t).dt.total_seconds() / 3600
    base = d[(d.run == "live") & (d["mode"] == "fixed20")]
    print(f"\n=== Phase 2 on {where(a).name}: {built['ladders']} ladders, {len(days)} settlement days, {built['moments']:,} ladder-moments with a book")

    print("\n=== The live rules at a fixed $20 per contract and side (the headline)")
    s, o = line(base, days), orders["live|fixed20"]
    x, dol = by_day(base, days), by_day(base, days, "out")
    print(f"tickets sent {o.get('tickets', 0)}, filled at least partly {o.get('tickets_filled', 0)}; contracts wanted {o.get('contracts_wanted', 0)}, filled {o.get('contracts_filled', 0)}")
    print(f"fills {s['fills']}, contracts {s['contracts']}, dollars paid out (cost and fees) ${s['dollars']:.2f}, fees ${base.fee.sum():.2f}")
    print(f"profit ${s['profit']:+.2f}, {s['per_dollar'] * 100:+.1f}% of dollars paid; days with a settlement from a trade {s['days_traded']} of {len(days)}: {s['win_days']} up, {s['lose_days']} down")
    wkk = week_of(days)
    wsum = np.array([x[wkk == w].sum() for w in sorted(set(wkk))])
    rw = np.random.default_rng(7).integers(0, len(wsum), (5000, len(wsum)))
    wk = wsum[rw].sum(axis=1) / len(x)                         # whole calendar weeks drawn, total over the fixed number of days
    print(f"profit per settlement day ${s['per_day']:+.3f}; one-sided 95% lower bound ${s['lower95']:+.3f} (resampling weeks: ${np.quantile(wk, .05):+.3f}); "
          f"sign-flip p {st.permutation_p(x):.3f}")
    ok1 = s["per_day"] > 0 and s["lower95"] > 0
    print(f"pass mark (positive, lower bound above zero): {'PASS' if ok1 else 'FAIL'}")
    e = by_day(base, days, "exp_profit")
    ratio = x.sum() / e.sum() if e.sum() else np.nan
    rb = boot_ratio(x, e)
    print(f"edge expected by the scanner ${e.sum():+.2f}; realised over expected {ratio:.2f} (90% interval {np.nanquantile(rb, .05):.2f} to {np.nanquantile(rb, .95):.2f})")
    ok2 = bool(e.sum() > 0 and ratio >= 0.5)
    print(f"pass mark (at least 0.5): {'PASS' if ok2 else 'FAIL'}")
    wt = pd.Series(x).groupby(week_of(days)).sum().values
    tw = float(wt.mean() / (wt.std(ddof=1) / math.sqrt(len(wt)))) if len(wt) > 1 and wt.std(ddof=1) > 0 else float("nan")
    okw = bool(tw > T95.get(len(wt) - 1, 1.75))
    print(f"P1-W, whole weeks as the unit: {len(wt)} weekly totals, {int((wt > 0).sum())} up; one-sided t-test t = {tw:.2f} against {T95.get(len(wt) - 1, 1.75):.3f} "
          f"at 5% with {len(wt) - 1} degrees of freedom: {'met' if okw else 'NOT met'}")
    if len(wt) > 3:
        w7 = wt[:-1]
        t7 = float(w7.mean() / (w7.std(ddof=1) / math.sqrt(len(w7)))) if w7.std(ddof=1) > 0 else float("nan")
        print(f"  the same without the last week (which holds the ladders Kalshi has not settled, in the holdout): t = {t7:.2f} against {T95.get(len(w7) - 1, 1.75):.3f}; "
              f"the version with every week is the one that counts")
    ri = np.random.default_rng(7).integers(0, len(x), (5000, len(x)))
    xs_ = x[ri]
    se_, se0 = xs_.std(axis=1, ddof=1) / math.sqrt(len(x)), x.std(ddof=1) / math.sqrt(len(x))
    tt = (xs_.mean(axis=1) - x.mean()) / np.where(se_ > 0, se_, np.nan)
    lower_t = float(x.mean() - np.nanquantile(tt, 0.95) * se0)
    print(f"the same lower bound by the studentised bootstrap: ${lower_t:+.3f}")
    ex_best = float(x.sum() - x.max())
    print(f"total profit without the best settlement day: ${ex_best:+.2f}")
    worst = base.sort_values("pnl").head(5)[["t", "ticker", "side", "tier", "filled", "avg", "fair", "pnl"]]
    print("five worst fills:")
    print(worst.to_string(index=False))
    print("profit by settlement day:")
    print(pd.DataFrame(dict(day=days, dollars=dol.round(2), profit=x.round(2)))[dol > 0].to_string(index=False))

    print("\n--- by tier (win rate against the model's own probability)")
    print(split(base, days, "tier", "tier").to_string(index=False))
    print("--- by side")
    print(split(base, days, "side", "side").to_string(index=False))
    print("--- by price paid")
    print(split(base.assign(band=pd.cut(base.avg, [0, .2, .5, .8, 1.0])), days, "band", "price").to_string(index=False))
    print("--- by pair")
    bp = split(base, days, "pair", "pair")
    pv = [st.permutation_p(by_day(base[base.pair == p], days)) for p in bp.pair]
    bp["p_sign_flip"], bp["clears_fdr_10pct"] = np.round(pv, 3), st.benjamini_hochberg(pv, 0.10)
    print(bp.to_string(index=False))
    print("--- daily against weekly ladders")
    print(split(base, days, "frequency", "ladder").to_string(index=False))
    print("--- by hours to settlement at the scan")
    print(split(base.assign(band=pd.cut(base.hours, [0, 2, 8, 24, 1000])), days, "band", "hours").to_string(index=False))
    print("--- quote unchanged for 30 minutes or more (static) against changed more recently (busy)")
    print(split(base.assign(book=np.where(base.age_min >= 30, "static", "busy")), days, "book", "book").to_string(index=False))

    print("\n--- markout: Kalshi midpoint after the fill, less the price paid (quotes no wider than 20c)")
    mo = markout(base.iloc[:0] if a.blind else base)           # real prices after real fills: not shown in a rehearsal
    for mins, g in mo.groupby("mins"):
        print(f"  {mins:3d} minutes: {len(g)} fills with a quote, average {np.average(g.move, weights=g.filled) * 100:+.2f}c per contract, "
              f"share positive {(g.move > 0).mean():.0%}")
    print("--- the same from midpoint to midpoint (the midpoint at the fill, not the price paid), so the spread is not counted")
    for mins, g in mo.dropna(subset=["move_mid"]).groupby("mins"):
        print(f"  {mins:3d} minutes: {len(g)} fills, average {np.average(g.move_mid, weights=g.filled) * 100:+.2f}c per contract in the direction bought, "
              f"share positive {(g.move_mid > 0).mean():.0%}")

    print("\n--- by settlement week (Monday's date)")
    wkd = dict(zip(days, week_of(days)))
    bw = base.assign(week=base.day.map(wkd))
    wtab = pd.DataFrame(dict(week=week_of(days), dollars=dol, profit=x)).groupby("week").sum()
    wtab["fills"] = bw.groupby("week").size().reindex(wtab.index).fillna(0).astype(int)
    wtab["ladders_with_a_fill"] = bw.groupby("week").event.nunique().reindex(wtab.index).fillna(0).astype(int)
    wtab["per_dollar"] = (wtab.profit / wtab.dollars.where(wtab.dollars > 0)).round(4)
    print(wtab.round(2).to_string())
    half = len(wtab) // 2
    for label, part in (("first half of the weeks", wtab.iloc[:half]), ("second half of the weeks", wtab.iloc[half:])):
        print(f"  {label}: ${part.dollars.sum():.2f} paid, {int(part.fills.sum())} fills, profit ${part.profit.sum():+.2f}, "
              f"{part.profit.sum() / part.dollars.sum() * 100 if part.dollars.sum() else float('nan'):+.1f}% per dollar; "
              f"{part.fills.mean():.0f} fills and ${part.dollars.mean():.0f} a week")
    late = wtab.iloc[half:]
    thin = bool(late.fills.mean() < 10 or late.dollars.mean() < 200)
    print(f"  settlement days with no fill: {int((dol == 0).sum())} of {len(days)}; opportunity thin by the protocol's rule "
          f"(second half under 10 fills or under $200 a week): {'YES' if thin else 'no'}")

    print("\n--- the headline on parts of the record (listed in the holdout protocol before the holdout was opened)")
    parts = [("everything", base, days),
             ("without USD/SEK and USD/NOK", base[~base.pair.isin(THIN)], days),
             ("without the US Thanksgiving and Christmas weeks", base[~base.day.isin(HOLIDAY_WEEKS)], [k for k in days if k not in HOLIDAY_WEEKS]),
             ("without 24 and 25 December", base[~base.day.isin(WATCHED)], [k for k in days if k not in WATCHED]),
             ("weekly ladders only", base[base.frequency == "weekly"], days),
             ("daily ladders only", base[base.frequency == "daily"], days)]
    rows = []
    for label, g, dd in parts:
        s_ = line(g, dd)
        ee = by_day(g, dd, "exp_profit").sum()
        rows.append(dict(part=label, days=len(dd), fills=s_["fills"], dollars=round(s_["dollars"], 2), profit=round(s_["profit"], 2),
                         per_dollar=round(s_["per_dollar"], 4), per_day=round(s_["per_day"], 3), lower95=round(s_["lower95"], 3),
                         realised_over_expected=round(s_["profit"] / ee, 2) if ee else np.nan))
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n=== Capacity: the live rules at other fixed stakes")
    cap = []
    for m in ("fixed5", "fixed20", "fixed50"):
        s = line(d[(d.run == "live") & (d["mode"] == m)], days)
        cap.append(dict(stake=m[5:], fills=s["fills"], dollars=round(s["dollars"], 2), profit=round(s["profit"], 2), per_dollar=round(s["per_dollar"], 4)))
    print(pd.DataFrame(cap).to_string(index=False))

    print(f"\n=== Live sizing and caps on a compounding account starting at ${START:.0f} (secondary)")
    lv = d[(d.run == "live") & (d["mode"] == "live")]
    s, x2 = line(lv, days), by_day(lv, days)
    eq = START + np.cumsum(x2)
    dd = float((np.maximum.accumulate(np.r_[START, eq]) - np.r_[START, eq]).max())
    print(f"fills {s['fills']}, dollars paid ${s['dollars']:.2f}, profit ${s['profit']:+.2f} ({s['per_dollar'] * 100:+.1f}% of dollars paid), "
          f"account ends at ${eq[-1]:.2f}, largest fall from a peak ${dd:.2f}")

    print("\n=== The ten runs at a fixed $20 (the live rules are the test; the others show which parts carry the result)")
    tab, M = [], []
    for name in RUNS:
        g = d[(d.run == name) & (d["mode"] == "fixed20")]
        s, xs, es = line(g, days), by_day(g, days), by_day(g, days, "exp_profit")
        M.append(xs)
        g2 = d[(d.run == name) & (d["mode"] == "live")]
        tab.append(dict(run=LABEL[name], fills=s["fills"], dollars=round(s["dollars"], 2), profit=round(s["profit"], 2),
                        per_dollar=round(s["per_dollar"], 4), per_day=round(s["per_day"], 3), lower95=round(s["lower95"], 3),
                        realised_over_expected=round(xs.sum() / es.sum(), 2) if es.sum() else np.nan,
                        sharpe_daily=round(st.sharpe(xs), 3), live_sizing_profit=round(g2.pnl.sum(), 2) if len(g2) else 0.0))
    print(pd.DataFrame(tab).to_string(index=False))
    M = np.array(M).T

    print("\n=== Benchmarks")
    fo, fx_ = {}, {}
    for name in ("fav", "fav_tight"):
        g = fav[fav.run == name] if len(fav) else fav
        s = line(g, days)
        fo[name], fx_[name] = by_day(g, days, "out"), by_day(g, days)
        print(f"buy the favourites{' (quotes no wider than 20c)' if name == 'fav_tight' else ' (as written)'}: fills {s['fills']}, dollars ${s['dollars']:.2f}, "
              f"profit ${s['profit']:+.2f}, {s['per_dollar'] * 100:+.2f}% of dollars paid")
    x, dol = by_day(base, days), by_day(base, days, "out")
    ok3, p3v = {}, {}
    for name in ("fav", "fav_tight"):
        import bt_stats as st2
        f = lambda i, n=name: (x[i].sum() / dol[i].sum() if dol[i].sum() > 0 else np.nan) - (fx_[n][i].sum() / fo[n][i].sum() if fo[n][i].sum() > 0 else np.nan)
        db = st2.day_bootstrap(np.arange(len(days)), f, draws=5000, seed=7)
        diff = f(np.arange(len(days)))
        lo, hi = np.nanquantile(db, .05), np.nanquantile(db, .95)
        ok3[name] = bool(diff > 0 and lo > 0)
        p3v[name] = float(diff)
        print(f"  scanner less favourites{' (tight)' if name == 'fav_tight' else ''}, profit per dollar: {diff * 100:+.2f} points, 90% interval {lo * 100:+.2f} to {hi * 100:+.2f}: "
              f"{'PASS' if ok3[name] else 'FAIL'}")
    rng, per = np.random.default_rng(5), []
    b = base[base.tier != "LOCK"]
    won_opp = (b.result != b.side.str.lower()) & b.result.isin(["yes", "no"])
    opp_cost = b.opp_n * b.opp_price + 0.07 * b.opp_n * b.opp_price * (1 - b.opp_price)
    opp_pnl = np.where(b.opp_n > 0, b.opp_n * won_opp - opp_cost, 0.0)
    for _ in range(1000):
        heads = rng.random(len(b)) < 0.5
        pnl, paid = np.where(heads, b.pnl, opp_pnl).sum(), np.where(heads, b.out, opp_cost.fillna(0)).sum()
        per.append(pnl / paid if paid > 0 else np.nan)
    per, mine = np.array(per), b.pnl.sum() / b.out.sum() if len(b) and b.out.sum() else np.nan
    print(f"same trades, random side (1,000 coins): profit per dollar averages {np.nanmean(per) * 100:+.1f}%, middle 90% {np.nanquantile(per, .05) * 100:+.1f}% to "
          f"{np.nanquantile(per, .95) * 100:+.1f}%; the scanner's {mine * 100:+.1f}% beats {np.nanmean(per < mine):.0%} of them "
          f"(the other side had an offer on {(b.opp_n > 0).mean():.0%} of fills)")

    print("\n=== Guarding against a fluke")
    sh = shuffle_days(base)
    print(f"days shuffled (2,000): settling each day's trades on another day's moves gives ${sh['mean']:+.2f} on average, middle 90% ${sh['lo']:+.2f} to ${sh['hi']:+.2f}; "
          f"the real ${sh['real']:+.2f} is matched or beaten in {sh['p']:.1%} "
          f"({sh['trades']} fills over {sh['days']} days; rebuilt outcomes agree with Kalshi's on {sh['agree']:.1%})")
    ds = st.deflated_sharpe(x, trials=len(RUNS), trial_sharpe_sd=float(np.std([st.sharpe(M[:, j]) for j in range(M.shape[1])], ddof=1)))
    print(f"deflated Sharpe ratio: daily Sharpe {ds['sharpe']:.3f}, best of ten worthless runs would show {ds['benchmark']:.3f}, skew {ds['skew']:+.2f}, "
          f"kurtosis {ds['kurtosis']:.1f}; probability the true Sharpe is above zero {ds['probability']:.2f}")
    pb = st.pbo(M, blocks=8)
    print(f"probability of backtest overfitting across the ten runs ({pb['splits']} splits of 8 blocks): {pb['pbo']:.2f}")
    favw = fav[fav.run == "fav"] if len(fav) else fav
    first = base[base.t == base.groupby("event").t.transform("min")]
    ftm = marks(first, days, favw)
    print("\n--- first touch: per ladder, only the fills from the first scan that filled anything there")
    print(pd.DataFrame([ftm]).to_string(index=False))
    x, dol = by_day(base, days), by_day(base, days, "out")
    enough = len(base) >= 300 and dol.sum() >= 3000
    lost = bool(x.sum() <= 0 or not (ratio >= 0.25) or not (p3v["fav"] > 0))
    verdict = "NOT ASSESSABLE" if not enough else "PASS" if (ok1 and ok2 and ok3["fav"]) else "FAIL" if lost else "INCONCLUSIVE"
    print(f"\nVerdict on P1 to P3 by the holdout protocol's rule: {verdict}")
    print("  (pass: all three met. fail: money lost, or realised under a quarter of expected, or no better than the favourites.")
    print("   not assessable: under 300 fills or under $3,000 paid. otherwise inconclusive. 1A and 1B are scored by bt_phase1.py.)")
    named(a, "verdict.json").write_text(json.dumps(dict(
        verdict=verdict, P1=bool(ok1), P2=bool(ok2), P3=bool(ok3["fav"]), per_day=float(x.mean()), lower95=float(np.quantile(boot_mean(x), 0.05)),
        lower95_studentised=lower_t, profit=float(x.sum()), dollars=float(dol.sum()), fills=int(len(base)), realised_over_expected=float(ratio),
        over_favourites=p3v["fav"], weekly_t=tw, P1W=okw, weeks=int(len(wt)), weeks_up=int((wt > 0).sum()), ex_best_day=ex_best, thin=thin,
        first_touch=ftm), indent=1))
    print(f"\nPhase 2 on {where(a).name}: profit per day {'PASS' if ok1 else 'FAIL'}, realised over expected {'PASS' if ok2 else 'FAIL'}, "
          f"against favourites as written {'PASS' if ok3['fav'] else 'FAIL'}, against favourites with tight quotes {'PASS' if ok3['fav_tight'] else 'FAIL'}")


# ---------------------------------------------------------------------------------- realism

def real_trades(tickers, lo, hi):
    """Every recorded trade in the given contracts between two dates, with the price the taker paid."""
    import kac_store as ks
    import pyarrow.parquet as pq
    parts = []
    for day in pd.date_range(lo, hi):
        folder = ks.ROOT / "trades" / f"{day.year:04d}" / f"{day.month:02d}" / f"{day.day:02d}"
        if folder.exists():
            parts += [pq.read_table(f, columns=["market_ticker", "timestamp", "yes_price", "no_price", "count", "taker_outcome_side"]).to_pandas()
                      for f in folder.glob("*.parquet") if f.stem in tickers]
    t = pd.concat(parts, ignore_index=True)
    for k in ("yes_price", "no_price", "count"):
        t[k] = t[k].astype(float)
    t["ts"] = pd.to_datetime(t.timestamp).dt.tz_localize("UTC")
    t["price"] = np.where(t.taker_outcome_side == "yes", t.yes_price, t.no_price)
    return t


def table(g_, by):
    rows = []
    for k, g in g_.groupby(by, observed=True):
        n = g["n"].sum()
        rows.append({"group": k, "fills": len(g), "dollars": round(g.out.sum(), 2), "profit": round(g.pnl.sum(), 2), "per_dollar": round(g.pnl.sum() / g.out.sum(), 4),
                     "won": round((g.won * g["n"]).sum() / n, 3), "price_paid": round((g.price * g["n"]).sum() / n, 3)})
    return pd.DataFrame(rows)


def realism(a):
    """Tables looked at after the phase 2 results were known. None of them was planned, and none has a pass mark."""
    import kac_store as ks
    pd.set_option("display.width", 250)
    lo, hi = PERIODS[a.period]
    d = settled_only(genuine(pd.read_parquet(named(a, "trades.parquet")), a), "fills across all runs")
    b = d[(d.run == "live") & (d["mode"] == "fixed20")].copy()
    c = ks.contracts()
    c = c[c.pair.isin(PRIMARY)] if a.set == "primary" else c[~c.pair.isin(PRIMARY)]
    dev = c[(c.settles >= lo) & (c.settles < hi)].set_index("market_ticker")
    if a.blind:
        print("\n*** REHEARSAL: every outcome below is invented. None of these numbers is a result. ***")
    b["n"], b["price"] = b.filled, b.avg
    st = b.ticker.map(dev.strike_type)
    higher = st.str.startswith("greater") == (b.side == "YES")
    b["bet"] = np.where(st == "between", "a range", np.where(higher == b.pair.str.startswith("USD"), "the dollar ends stronger", "the dollar ends weaker"))
    print(f"\n=== Where the profit comes from (live rules, fixed ${STAKE:.0f}; looked at after the results)")
    print("--- what each fill was a bet on")
    t = table(b, "bet")
    t["model_said"] = [round((g.fair * g.filled).sum() / g.filled.sum(), 3) for _, g in b.groupby("bet")]
    print(t.to_string(index=False))
    print("--- by price paid")
    print(table(b.assign(band=pd.cut(b.avg, [0, .05, .10, .30, .50, .70, .90, 1.0])), "band").to_string(index=False))
    print("--- how long the offer had stood unchanged when it was taken")
    age = pd.cut(b.age_min.fillna(0), [-1, 0, 60, 1e9], labels=["changed since the last scan", "up to an hour", "over an hour"])
    print(table(b.assign(age=age), "age").to_string(index=False))
    s_ = b.sort_values("pnl", ascending=False)
    k = max(1, len(b) // 100)
    ev = b.groupby("event").pnl.sum()
    print(f"concentration: the best 1% of fills ({k}) made ${s_.pnl.head(k).sum():+.2f} of ${b.pnl.sum():+.2f}; ladders traded {len(ev)}, {int((ev > 0).sum())} up and {int((ev < 0).sum())} down")

    print("\n=== The replay against what really traded")
    v = pd.DataFrame(dict(real_contracts=dev.groupby("pair").volume.sum(), replay_contracts=b.groupby("pair").filled.sum())).fillna(0)
    v["replay_over_real"] = (v.replay_contracts / v.real_contracts).round(2)
    v.loc["all"] = [v.real_contracts.sum(), v.replay_contracts.sum(), round(v.replay_contracts.sum() / v.real_contracts.sum(), 2)]
    print(v.round(0).assign(replay_over_real=v.replay_over_real).to_string())
    t = real_trades(set(dev.index), pd.Timestamp(lo) - pd.Timedelta(days=9), hi)
    by = {k: g for k, g in t.groupby("market_ticker")}
    later = []
    for r in b.itertuples():
        g = by.get(r.ticker)
        if g is None:
            later.append(False)
            continue
        px = g.yes_price if r.side == "YES" else g.no_price
        later.append(bool(((g.taker_outcome_side == r.side.lower()) & (px <= r.limit + 1e-9) & (g.ts > r.fill_t)).any()))
    b["taken"] = np.where(later, "a real trader later bought at that price or better", "no real trader ever did")
    print("--- was the offer the replay took also taken by a real trader afterwards?")
    print(table(b, "taken").to_string(index=False))

    t["result"] = t.market_ticker.map(dev.result)
    t = t[t.result.isin(["yes", "no"])].copy()
    t["n"], t["won"] = t["count"], t.result == t.taker_outcome_side
    t["out"] = t.n * t.price + 0.07 * t.n * t.price * (1 - t.price)
    t["pnl"] = t.n * t.won - t.out
    t["hours"] = (t.market_ticker.map(dev.settles) - t.ts).dt.total_seconds() / 3600
    t["ladder"] = t.market_ticker.map(dev.frequency)
    print(f"--- what real takers made: {len(t):,} recorded trades, {t.n.sum():,.0f} contracts, ${t.out.sum():,.0f} paid with fees, profit ${t.pnl.sum():+,.0f} "
          f"({t.pnl.sum() / t.out.sum() * 100:+.1f}% of dollars paid)")
    print(table(t, "ladder").rename(columns={"fills": "trades"}).to_string(index=False))
    print(table(t.assign(band=pd.cut(t.price, [0, .05, .10, .30, .50, .70, .90, 1.0])), "band").rename(columns={"fills": "trades"}).to_string(index=False))
    print(table(t.assign(band=pd.cut(t.hours, [0, 2, 8, 24, 1000])), "band").rename(columns={"fills": "trades", "group": "hours_to_settlement"}).to_string(index=False))

    days = days_of(a)
    b = with_expected(b)
    fav = settled_only(genuine(pd.read_parquet(named(a, "favourites.parquet")), a), "benchmark fills")
    favw = fav[fav.run == "fav"] if len(fav) else fav
    print("\n=== The account panel: the numbers nearest to what a small account could have had")
    hit = b[b.taken.str.startswith("a real")]
    k1 = marks(hit, days, favw)
    print("K1, P1 to P3 on fills whose offer a real trader also took later:")
    print(pd.DataFrame([k1]).to_string(index=False))
    hx, ho = by_day(hit, days), by_day(hit, days, "out")
    lb = float(np.nanquantile(boot_ratio(hx, ho), 0.05)) if ho.sum() > 0 else float("nan")
    wk = week_of(days)
    last4 = sorted(set(wk))[-4:]
    per_week = float(ho[np.isin(wk, last4)].sum() / 4)
    print(f"planning figure: one-sided 95% lower bound of return per dollar on those fills {lb * 100:+.1f}%, times ${per_week:.2f} a week paid on them "
          f"in the last four weeks = ${lb * per_week:+.2f} a week at the replay's scale")
    sf = named(a, "starts.json")
    if sf.exists():
        k2 = pd.DataFrame(json.loads(sf.read_text()))
        print("K2, the live sizing on a $100 account started on each Monday and run to the end of the period:")
        print(k2.round(2).to_string(index=False))
        print(f"  profit per week: lowest ${k2.per_week.min():+.2f}, middle ${k2.per_week.median():+.2f}, highest ${k2.per_week.max():+.2f}; "
              f"largest fall from a peak across the starts ${k2.largest_fall.max():.2f}")

    print("\n=== Dollar direction")
    up, dn = b[b.bet == "the dollar ends stronger"], b[b.bet == "the dollar ends weaker"]
    n_up, n_dn = float(up.out.sum()), float(dn.out.sum())
    r_up, r_dn = (float(up.pnl.sum() / n_up) if n_up else float("nan")), (float(dn.pnl.sum() / n_dn) if n_dn else float("nan"))
    mirror = n_up * r_dn + n_dn * r_up
    err = lambda g: float((g.won * g.filled).sum() / g.filled.sum() - (g.fair * g.filled).sum() / g.filled.sum()) if len(g) else float("nan")
    print(f"paid on a stronger dollar ${n_up:.2f} at {r_up * 100:+.1f}% per dollar; on a weaker dollar ${n_dn:.2f} at {r_dn * 100:+.1f}%; "
          f"lean {(n_up - n_dn) / (n_up + n_dn) if n_up + n_dn else float('nan'):+.2f} (+1 all stronger, -1 all weaker)")
    print(f"won less model said: stronger-dollar bets {err(up) * 100:+.1f} points, weaker-dollar bets {err(dn) * 100:+.1f} points")
    print(f"mirror profit (each side's dollars at the other side's return: the result had the book leaned the other way): ${mirror:+.2f} "
          f"against ${float(up.pnl.sum() + dn.pnl.sum()):+.2f} real; direction-dependent by the protocol's rule (mirror at or below zero): {'YES' if not mirror > 0 else 'no'}")
    bw = b[b.bet != "a range"].assign(week=b.day.map(dict(zip(days, wk))), up=lambda g: g.bet == "the dollar ends stronger")
    lw = bw.groupby("week").apply(lambda g: pd.Series(dict(stronger=g.out[g.up].sum(), weaker=g.out[~g.up].sum(), profit_stronger=g.pnl[g.up].sum(), profit_weaker=g.pnl[~g.up].sum())))
    if len(lw):
        lw["lean"] = (lw.stronger - lw.weaker) / (lw.stronger + lw.weaker)
        print(lw.round(2).to_string())

    print("\n=== Does the model add anything to buying cheap contracts?")
    t["event"], t["bk"] = t.market_ticker.map(dev.event_ticker), np.floor(t.price * 10).clip(0, 9)
    rt = t.groupby(["event", "bk"]).agg(out=("out", "sum"), pnl=("pnl", "sum"))
    rt["takers"] = rt.pnl / rt.out
    m = b.assign(bk=np.floor(b.avg * 10).clip(0, 9)).merge(rt[["takers"]], left_on=["event", "bk"], right_index=True, how="inner")
    if len(m):
        print(f"on the {len(m)} fills ({m.out.sum() / b.out.sum():.0%} of dollars) with real trades in the same ladder and the same 10c price band: "
              f"the scanner {m.pnl.sum() / m.out.sum() * 100:+.1f}% per dollar, real takers there {(m.takers * m.out).sum() / m.out.sum() * 100:+.1f}% "
              f"(weighted to the scanner's dollars)")

    vf = named(a, "verdict.json")
    if vf.exists():
        v = json.loads(vf.read_text())
        gates = [("K1: profit on offers real traders also took is positive", k1["profit"] > 0),
                 ("P1-W: the whole-week test is met", bool(v["P1W"])),
                 ("profit without the best settlement day is positive", v["ex_best_day"] > 0),
                 ("mirror profit is positive, with at least $500 paid on each side of the dollar", bool(mirror > 0 and n_up >= 500 and n_dn >= 500))]
        print("\n=== Gates on a pass (holdout protocol, section 6)")
        for label, good in gates:
            print(f"  {'met    ' if good else 'NOT met'} {label}")
        if v["verdict"] == "PASS":
            state = "FULL PASS" if all(g_ for _, g_ in gates) else "QUALIFIED PASS"
        elif v["verdict"] == "FAIL":
            state = "FAIL"
        else:
            state = v["verdict"] + (", with profit on offers real traders also took" if gates[0][1] else ", with no profit on offers real traders also took")
        print(f"P1 to P3 verdict: {v['verdict']}. State after the gates: {state}")


# ------------------------------------------------------------------------- power and checks

def starts(a):
    """K2: the live sizing on a $100 account started on each Monday of the period and run to its end."""
    info = contract_info()
    sig = pickle.loads((where(a) / "signals_live.pkl").read_bytes())
    days = days_of(a)
    wk = week_of(days)
    rows = []
    for monday in sorted(set(wk)):
        t0 = pd.Timestamp(monday, tz="UTC")
        tr, _ = simulate({t: v for t, v in sig.items() if t >= t0}, 60, {}, START, info, "live", "start")
        d = settle_frame(tr, info)
        d = d[~d.void] if len(d) else d
        dd = [k for k in days if k >= monday]
        x = by_day(d, dd)
        eq = np.r_[START, START + np.cumsum(x)]
        nw = len({w for k, w in zip(days, wk) if k >= monday})
        rows.append(dict(start=monday, weeks=nw, fills=len(d), paid=float(d.out.sum()) if len(d) else 0.0, profit=float(x.sum()), ends_at=float(eq[-1]),
                         per_week=float(x.sum() / nw), largest_fall=float((np.maximum.accumulate(eq) - eq).max())))
        print(f"  started {monday}: {rows[-1]['fills']} fills over {nw} weeks", flush=True)
    named(a, "starts.json").write_text(json.dumps(rows, indent=1))
    print(f"{len(rows)} starts written")


def power(a):
    """How big an edge could the holdout detect? Uses the development period's daily profits and the
    holdout's calendar only: no holdout price, fill or outcome is read."""
    dev = argparse.Namespace(period="development", set="primary", pairs="", blind=False)
    hold = argparse.Namespace(period="holdout", set="primary", pairs="", blind=False)
    d = pd.read_parquet(OUT / "development" / "trades.parquet")
    b = d[(d.run == "live") & (d["mode"] == "fixed20")]
    ddays, hdays = days_of(dev), days_of(hold)
    x = by_day(b, ddays)
    n, week = len(hdays), week_of(ddays)
    hweeks = len(set(week_of(hdays)))
    rng = np.random.default_rng(11)

    def passes(sample, inner=1000):
        m = sample[rng.integers(0, len(sample), (inner, len(sample)))].mean(axis=1)
        return sample.mean() > 0 and np.quantile(m, 0.05) > 0

    def rate(k, by_week, xs, wks, outer=1500):
        mean, resid = xs.mean(), xs - xs.mean()
        blocks = [resid[wks == w] for w in sorted(set(wks))]
        hits = 0
        for _ in range(outer):
            s_ = np.concatenate([blocks[i] for i in rng.integers(0, len(blocks), hweeks)]) if by_week else resid[rng.integers(0, len(resid), n)]
            hits += passes(s_ + k * mean)
        return hits / outer

    pct = lambda p: ">99%" if p > 0.99 else "<1%" if p < 0.01 else f"{p:.0%}"
    print(f"development: {len(ddays)} settlement days in {len(set(week))} weeks, profit per day ${x.mean():+.2f}, day-to-day standard deviation ${x.std(ddof=1):.2f}")
    print(f"holdout: {n} settlement days in {hweeks} weeks (calendar only)")
    print("chance that P1 is met (profit per day positive, one-sided 95% lower bound above zero), if the holdout's daily profits")
    print("vary as the development period's did around an edge that is the stated fraction of the one seen there:")
    rows = [dict(edge_as_fraction_of_development=k, per_day=round(k * x.mean(), 2), days_drawn_singly=pct(rate(k, False, x, week)),
                 whole_weeks_drawn=pct(rate(k, True, x, week))) for k in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5)]
    print(pd.DataFrame(rows).to_string(index=False))
    fine = np.arange(0.1, 2.01, 0.1)
    for label, bw in (("days drawn singly", False), ("whole weeks drawn", True)):
        p = np.array([rate(k, bw, x, week, outer=600) for k in fine])
        k80 = fine[np.argmax(p >= 0.8)] if (p >= 0.8).any() else np.nan
        print(f"smallest edge met four times in five, {label}: {k80:.1f} of the development edge (${k80 * x.mean():+.2f} a day)")
    late = np.isin(week, sorted(set(week))[-3:])
    lx, lw = x[late], week[late]
    print(f"the same with noise and edge taken from the last three development weeks only ({int(late.sum())} days, ${lx.mean():+.2f} a day, sd ${lx.std(ddof=1):.2f}):")
    rows = [dict(edge_as_fraction_of_those_weeks=k, per_day=round(k * lx.mean(), 2), days_drawn_singly=pct(rate(k, False, lx, lw)),
                 whole_weeks_drawn=pct(rate(k, True, lx, lw))) for k in (0.0, 0.5, 1.0)]
    print(pd.DataFrame(rows).to_string(index=False))
    print("If the edge and the noise both shrink in proportion (fewer dollars found to deploy), these chances do not change.")


def recheck(a):
    """Compare a partial rebuild (build --recheck) with the build on file: every candidate must be identical."""
    bad = n = 0
    for v in SIG:
        new = pickle.loads((where(a) / "recheck" / f"signals_{v}.pkl").read_bytes())
        old = pickle.loads((where(a) / f"signals_{v}.pkl").read_bytes())
        events = {e[0] for items in new.values() for e in items}
        for t in set(new) | {t for t, items in old.items() if any(e[0] in events for e in items)}:
            x = sorted((e for e in new.get(t, [])), key=lambda e: e[0])
            y = sorted((e for e in old.get(t, []) if e[0] in events), key=lambda e: e[0])
            n += len(x)
            bad += pickle.dumps(x) != pickle.dumps(y) and x != y
    keys = ["t", "event", "ticker"]
    rn = pd.read_parquet(where(a) / "recheck" / "rows.parquet").sort_values(keys).reset_index(drop=True)
    ro = pd.read_parquet(where(a) / "rows.parquet")
    ro = ro[ro.event.isin(set(rn.event))].sort_values(keys).reset_index(drop=True)
    same_rows = rn.shape == ro.shape and all(rn[c].equals(ro[c]) for c in rn.columns)
    print(f"priced contract rows for the rebuilt ladders: {len(rn):,} rebuilt, {len(ro):,} on file, {'identical' if same_rows else 'DIFFERENT'}")
    bad += not same_rows
    built = json.loads((where(a) / "recheck" / "build.json").read_text())
    print(f"{built['ladders']} ladders rebuilt; {n:,} scan results with a candidate compared across {len(SIG)} sets of signals; different: {bad}")
    print("inputs the stores could not supply in the rebuild:", built.get("missed") or "none")
    raise SystemExit(1 if bad else 0)


def preflight(a):
    """Checks of the period's inputs and calendar that read no outcome, no price path and no fill."""
    import inspect, subprocess
    import kac_store as ks
    from bt_feed import S
    lo, hi = (pd.Timestamp(x, tz="UTC") for x in PERIODS[a.period])
    allp = ladders_in(a.period)
    dev = ladders_in("development")
    prim = allp[allp.pair.isin(PRIMARY)]
    new = allp[~allp.pair.isin(PRIMARY)]
    ny = prim.Tts.dt.tz_convert(ET).dt.strftime("%H:%M")
    c = ks.contracts()
    c = c[(c.settles >= lo) & (c.settles < hi)]
    f = ks.files()
    f = f[f.market_ticker.isin(set(c.market_ticker))]
    import fx_pricer
    src = "".join(inspect.getsource(fn) for fn in (S.price_ladder, S.judge, S.make_tickets, S.why, S.contracts, S.fair, S.fx_shut, S.holiday_between))
    src += inspect.getsource(fx_pricer)
    frozen = subprocess.run(["git", "diff", "--quiet", "backtest-v1", "--", "scripts/fx_scan.py", "src/fx_pricer.py", "config.json"], cwd=ROOT).returncode == 0
    pin = ROOT / "data" / "vendor" / "backtest" / "pyth_schedule.json"
    res = [("the scanner's three files are unchanged since backtest-v1", frozen),
           ("the pairs with development ladders are exactly the primary list", sorted(dev.pair.unique()) == sorted(PRIMARY)),
           ("every other pair first lists on or after 1 December", bool(len(new) == 0 or new.opens.min() >= pd.Timestamp("2026-12-01", tz="UTC"))),
           (f"every primary settlement is at 10:00 or 17:00 New York ({ny.value_counts().to_dict()})", bool(ny.isin(["10:00", "17:00"]).all())),
           (f"settlement days in the primary set: {prim.Tts.dt.strftime('%Y-%m-%d').nunique()}", a.period != "holdout" or prim.Tts.dt.strftime("%Y-%m-%d").nunique() == 38),
           (f"every order book file readable and starting from a snapshot ({len(f):,} files)", bool((f.readable & f.starts_with_snapshot).all())),
           ("no order book file with crossed prices or a negative size", bool(((f.crossed_rows == 0) & (f.negative_levels == 0)).all())),
           (f"contracts with no strike definition (left out by the replay): {int(c.strike_type.isna().sum())} of {len(c):,}", int(c.strike_type.isna().sum()) == 0),
           ("the scanner functions the replay calls never read the clock", not any(k in src for k in ("utc()", ".now(", "time.time", "today("))),
           ("one named copy of the settlement feed's hours is on file", pin.exists())]
    never = c[c.days_recorded == 0]
    print(f"{a.period}: {len(allp)} ladders in {allp.pair.nunique()} pairs; primary {len(prim)}, new {len(new)}; contracts {len(c):,}, never recorded {len(never)} "
          f"({never.pair.value_counts().to_dict() if len(never) else ''}); contracts without a result: {int((~c.result.isin(['yes', 'no'])).sum())}")
    for label, good in res:
        print(f"  {'ok  ' if good else 'FAIL'} {label}")
    p1 = ROOT / "data" / "vendor" / "backtest" / "phase1"
    for per in ("development", a.period):
        if (p1 / per / "ladders.parquet").exists():
            L = pd.read_parquet(p1 / per / "ladders.parquet", columns=["event", "T", "eff", "error"])
            L = L[L.error.isna()]
            print(f"  {per}: {L.event.nunique()} ladders priced in phase 1; scans where the feed is shut at the settlement time (settles on an earlier print): {(L.eff < L['T']).mean():.2%}")
    raise SystemExit(0 if all(g for _, g in res) else 1)


def check(a):
    """Checks of the fills that do not depend on how any contract settled."""
    import random
    import kac_store as ks
    import kalshi_book as kb
    d = genuine(pd.read_parquet(named(a, "trades.parquet")), a)
    if not len(d):
        print("no fills at all: nothing to check")
        raise SystemExit(0)
    days = days_of(a)
    et = d.t.dt.tz_convert(ET)
    shut = ((et.dt.weekday == 5) | ((et.dt.weekday == 4) & (et.dt.hour >= 17)) | ((et.dt.weekday == 6) & (et.dt.hour < 17))).sum()
    one = d[(d.avg - d.limit).abs() < 1e-9]
    b = d[(d.run == "live") & (d["mode"] == "fixed20")]
    pos = (b[b.tier != "LOCK"].groupby(["ticker", "side"]).out.sum()).max()
    lv = d[(d.run == "live") & (d["mode"] == "live")]
    res = [("every fill is after its scan", bool((d.fill_t > d.t).all())),
           ("every fill is before its contract closes", bool((d.fill_t < d["T"]).all())),
           ("every scan is on a quarter hour", bool((d.t.dt.minute % 15 == 0).all())),
           ("no scan while the FX market is shut", int(shut) == 0),
           ("no fill above its limit price", bool((d.avg <= d.limit + 1e-9).all())),
           ("fee equals 7% x price x (1 - price) x contracts on single-price fills", bool(((one.fee - (0.07 * one.filled * one.avg * (1 - one.avg)).round(4)).abs() < 1.01e-4).all())),
           (f"fixed stake never exceeded (largest position ${pos:.2f})", pos <= STAKE + 1e-6),
           (f"live sizing never above the $20 trade cap (largest fill ${lv.out.max():.2f})", lv.out.max() <= 20 + 1e-6),
           ("every pair belongs to the set being run", bool(d.pair.isin(PRIMARY).all()) if a.set == "primary" else bool((~d.pair.isin(PRIMARY)).all())),
           ("every settlement falls inside the period", bool(((d["T"] >= pd.Timestamp(PERIODS[a.period][0], tz="UTC")) & (d["T"] < pd.Timestamp(PERIODS[a.period][1], tz="UTC"))).all()))]
    res.append(("every fill settles on one of the period's settlement days", bool(set(d.day) <= set(days))))
    res.append(("profit of every fill recomputed from side, contracts, cost, fee and result",
                bool(((np.where(d.void, d.cost, np.where(d.result == d.side.str.lower(), d.filled, 0.0)) - d.cost - d.fee - d.pnl).abs() < 1e-9).all())))
    twin = where(a) / "trades_blind.parquet"
    if not a.blind and a.period == "holdout" and not twin.exists():
        res.append(("the rehearsal's fills are on file to compare with", False))
    if not a.blind and twin.exists():                          # fixed-stake fills cannot depend on outcomes: real and rehearsal must agree
        cols = ["run", "mode", "t", "fill_t", "ticker", "side", "tier", "limit", "want", "filled", "avg", "cost", "fee", "fair"]
        fx = lambda z: z[z["mode"].str.startswith("fixed")][cols].sort_values(cols[:6]).reset_index(drop=True)
        x_, y_ = fx(d), fx(pd.read_parquet(twin))
        res.append((f"fixed-stake fills identical to the rehearsal's ({len(x_):,} rows)", x_.shape == y_.shape and all(x_[c].equals(y_[c]) for c in cols)))
        fa, fb = (pd.read_parquet(where(a) / n)[cols[:1] + cols[2:13]].sort_values(["run", "ticker", "side", "t"]).reset_index(drop=True)
                  for n in ("favourites.parquet", "favourites_blind.parquet"))
        res.append((f"benchmark fills identical to the rehearsal's ({len(fa):,} rows)", fa.shape == fb.shape and all(fa[c].equals(fb[c]) for c in fa.columns)))
    rng, ok = random.Random(3), 0
    idx = rng.sample(range(len(b)), min(40, len(b)))
    for i in idx:
        r = b.iloc[i]
        book = kb.book_at(kb.read(ks.l2_path(r.ticker, r.fill_t)), r.fill_t.tz_convert("UTC").tz_localize(None).to_pydatetime())
        off = [(p, s_) for p, s_ in kb.offers(book, r.side.lower()) if p <= r.limit + 1e-9]
        ok += bool(off) and sum(s_ for _, s_ in off) + 1e-9 >= r.filled and r.avg + 1e-9 >= off[0][0]
    res.append((f"a separate slow replay of the raw file shows the size taken ({ok} of {len(idx)} sampled fills)", ok == len(idx)))
    for label, good in res:
        print(f"  {'ok  ' if good else 'FAIL'} {label}")
    print(f"fills {len(d):,}; {'ALL CHECKS PASSED' if all(g for _, g in res) else 'A CHECK FAILED'}")
    raise SystemExit(0 if all(g for _, g in res) else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["build", "trade", "score", "realism", "power", "check", "starts", "recheck", "preflight"])
    ap.add_argument("--period", default="development", choices=list(PERIODS))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max", type=int, default=0, help="build: at most this many ladders, spread over the period (a trial)")
    ap.add_argument("--pairs", default="")
    ap.add_argument("--benchmarks-only", action="store_true", help="trade: keep the fills already written and redo benchmark 1 only")
    ap.add_argument("--set", default="primary", choices=["primary", "new"], help="the development pairs, or the pairs first listed in December")
    ap.add_argument("--blind", action="store_true", help="rehearsal: settle on invented outcomes and write beside the real files")
    ap.add_argument("--recheck", action="store_true", help="build: rebuild a fifth of the ladders into a side folder, to compare with the build on file")
    a = ap.parse_args()
    if bool(os.environ.get("BT_BLIND")) and not a.blind:
        raise SystemExit("BT_BLIND is set in the environment but --blind was not given: refusing to run")
    if a.blind:
        os.environ["BT_BLIND"] = "1"
    if a.period == "holdout" and (a.pairs or a.max or a.recheck or a.benchmarks_only):
        raise SystemExit("the holdout is run whole: --pairs, --max, --recheck and --benchmarks-only are refused")
    if a.period == "holdout" and a.what in ("trade", "score", "realism", "starts", "check") and not a.blind and os.environ.get("BT_HOLDOUT_RUN") != "1":
        raise SystemExit("scoring the holdout for real is done once, by scripts/bt_holdout.py open")
    {"build": build, "trade": trade, "score": score, "realism": realism, "power": power, "check": check, "starts": starts, "recheck": recheck, "preflight": preflight}[a.what](a)
