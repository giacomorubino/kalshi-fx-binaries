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


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v()
    print("all phase 2 bookkeeping checks passed")
