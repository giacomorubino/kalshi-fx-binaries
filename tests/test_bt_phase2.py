"""The phase 2 replay's own bookkeeping: scan times, the simulated account, and how a fill is settled.

    python tests/test_bt_phase2.py
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import bt_phase2 as P

ts = lambda s: pd.Timestamp(s, tz="UTC")


def test_scan_times():
    # a ladder listed Thursday 13:30 UTC that settles Friday 21:00 UTC (5pm New York, summer time)
    g = P.scan_times(ts("2026-09-10 13:30"), ts("2026-09-11 21:00"))
    assert g[0] == ts("2026-09-10 13:30") and g[-1] == ts("2026-09-11 20:45")        # last scan is more than 10 minutes out
    assert all(t.minute % 15 == 0 for t in g)
    # a weekly ladder listed Friday: nothing between Friday 17:00 and Sunday 17:00 New York
    g = P.scan_times(ts("2026-09-11 13:30"), ts("2026-09-18 21:00"))
    shut = [t for t in g if ts("2026-09-11 21:00") <= t < ts("2026-09-13 21:00")]
    assert not shut and ts("2026-09-11 20:45") in g and ts("2026-09-13 21:00") in g
    # nothing further than eight days from settlement
    assert min(P.scan_times(ts("2026-09-01 00:00"), ts("2026-09-18 21:00"))) > ts("2026-09-10 21:00")


def test_account():
    info = {"A": dict(result="yes", pays=ts("2026-09-11 21:05")), "B": dict(result="no", pays=ts("2026-09-11 21:05")),
            "C": dict(result=None, pays=ts("2026-09-11 21:05"))}
    a = P.Account(100.0, info)
    buy = lambda t, side, n, price, fee: a.buy(dict(ticker=t, side=side, eff="e", event="E"), dict(filled=n, cost=n * price, fee=fee))
    buy("A", "YES", 10, 0.60, 0.17)                        # wins: pays 10
    buy("B", "YES", 5, 0.40, 0.08)                         # loses
    buy("B", "NO", 4, 0.55, 0.07)                          # closes 4 of the 5 Yes: pays 4 at once
    buy("C", "NO", 2, 0.50, 0.03)                          # no recorded result: stake back
    assert abs(a.cash - (100 - 6.17 - 2.08 - 2.27 + 4 - 1.03)) < 1e-9
    assert abs(a.pv() - (6 + 0.4 + 1)) < 1e-9
    h = a.holdings()
    assert h["A"] == ("YES", 6.0) and h["B"][0] == "YES" and abs(h["B"][1] - 0.4) < 1e-9      # one side per contract, as on Kalshi
    a.settle(ts("2026-09-11 21:00"))
    assert len(a.pos) == 3                                 # not paid yet
    a.settle(ts("2026-09-11 21:05"))
    assert not a.pos and abs(a.cash - (100 - 6.17 - 2.08 - 2.27 + 4 - 1.03 + 10 + 1.0)) < 1e-9


def test_settle_frame():
    info = {"A": dict(result="yes", T=ts("2026-09-11 20:59"), value=1.1, pair="EURUSD", frequency="daily"),
            "B": dict(result="no", T=ts("2026-09-11 20:59"), value=1.1, pair="EURUSD", frequency="daily")}
    tr = [dict(ticker="A", side="YES", filled=10, cost=6.0, fee=0.17), dict(ticker="A", side="NO", filled=10, cost=4.2, fee=0.17),
          dict(ticker="B", side="NO", filled=3, cost=2.7, fee=0.02)]
    d = P.settle_frame(tr, info)
    assert [round(x, 2) for x in d.pnl] == [3.83, -4.37, 0.28]
    assert list(d.day) == ["2026-09-11"] * 3 and not d.void.any()


def test_fixed_stake_settings():
    f = P.fixed(20.0)
    assert f["max_trade"] == f["probe_trade"] == 20.0 and f["max_bet"] >= 1e9 and f["max_open_frac"] == 1.0
    assert len(P.RUNS) == 10 and set(v for v, _ in P.RUNS.values()) == set(P.SIG)


def test_weeks_and_expected():
    assert list(P.week_of(["2026-11-02", "2026-11-06", "2026-11-09", "2026-12-25"])) == ["2026-11-02", "2026-11-02", "2026-11-09", "2026-12-21"]
    d = pd.DataFrame(dict(tier=["SIGNAL", "LOCK"], filled=[10, 4], fair=[0.6, 1.0], cost=[4.0, 3.6], fee=[0.17, 0.05], t_edge=[0.18, 0.08]))
    e = P.with_expected(d).exp_profit
    assert abs(e[0] - (10 * 0.6 - 4.0 - 0.17)) < 1e-9 and abs(e[1] - 4 * 0.08 / 2) < 1e-9


def test_unsettled_and_rehearsal_guards():
    import argparse
    d = pd.DataFrame(dict(void=[False, True, False], out=[5.0, 7.0, 3.0], event=["A", "B", "A"], blind=[False, False, False]))
    assert len(P.settled_only(d)) == 2 and len(d) == 3                 # fills in unsettled contracts are left out, the input is untouched
    real, blind = argparse.Namespace(blind=False), argparse.Namespace(blind=True)
    assert P.genuine(d, real) is d
    try:
        P.genuine(d, blind)
        raise AssertionError("a file settled on real outcomes was accepted by a rehearsal")
    except SystemExit:
        pass
    try:
        P.genuine(d.assign(blind=True), real)
        raise AssertionError("a rehearsal file was accepted by a real run")
    except SystemExit:
        pass


def test_invented_outcomes():
    import kac_store as ks
    c = pd.DataFrame(dict(event_ticker=["E1"] * 4 + ["E2"] * 2, market_ticker=list("abcdef"),
                          strike_type=["greater", "greater", "between", "less", "greater", "greater"],
                          floor_strike=[1.10, 1.20, 1.10, None, 150.0, 151.0], cap_strike=[None, None, 1.20, 1.10, None, None],
                          result=["yes", "no", "yes", "no", None, None], settle_value=[1.15, 1.15, 1.15, 1.15, None, None]))
    m = ks._made_up(c)
    assert m.result[4] is None and m.result[5] is None and m.settle_value[4:].isna().all()     # an unsettled contract stays unsettled
    v = m.settle_value[0]
    assert (m.settle_value[:4] == v).all()                             # one invented rate per ladder
    want = ["yes" if v > 1.10 else "no", "yes" if v > 1.20 else "no", "yes" if 1.10 <= v <= 1.20 else "no", "yes" if v < 1.10 else "no"]
    assert list(m.result[:4]) == want                                  # results follow from the invented rate
    assert list(c.result[:4]) == ["yes", "no", "yes", "no"]            # the real table is not touched


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("all phase 2 bookkeeping checks passed")
