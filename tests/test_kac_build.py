#!/usr/bin/env python3
"""Checks for the minute-table build in scripts/kac_build.py, on a hand-built recording.

Uses no licensed data: the recording is written to a temporary folder in the vendor's format.
"""
import sys, tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
import kac_build as kbuild
import kalshi_book as kb

D = datetime(2026, 9, 22)
US = pa.timestamp("us")
LIST = pa.list_(pa.float64())


def write(path, rows):
    cols = {"market_ticker": pa.array(["KXTEST-26SEP25-1.0000"] * len(rows)),
            "timestamp": pa.array([r.get("ts") for r in rows], US),
            "local_timestamp": pa.array([r["local"] for r in rows], US),
            "event_type": pa.array(["orderbook_snapshot" if "yes" in r else "orderbook_delta" for r in rows]),
            "yes_prices": pa.array([[p for p, _ in r["yes"]] if "yes" in r else None for r in rows], LIST),
            "yes_sizes": pa.array([[s for _, s in r["yes"]] if "yes" in r else None for r in rows], LIST),
            "no_prices": pa.array([[p for p, _ in r["no"]] if "yes" in r else None for r in rows], LIST),
            "no_sizes": pa.array([[s for _, s in r["no"]] if "yes" in r else None for r in rows], LIST),
            "delta_price": pa.array([r.get("price") for r in rows], pa.float64()),
            "delta_size": pa.array([r.get("size") for r in rows], pa.float64()),
            "delta_side": pa.array([r.get("side") for r in rows], pa.string())}
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(cols), path)


def change(t, side, price, size):
    return {"ts": t, "local": t, "side": side, "price": price, "size": size}


def day(end_yes):
    return [
        {"local": D, "yes": [(0.15, 25), (0.01, 200)], "no": [(0.75, 25), (0.74, 5), (0.60, 40)]},
        change(D + timedelta(hours=1, seconds=10), "no", 0.80, 10),     # a better NO bid appears
        change(D + timedelta(hours=1, seconds=50), "no", 0.80, -10),    # and goes within the same minute
        change(D + timedelta(hours=3, seconds=5), "yes", 0.15, -25),    # the best YES bid is taken
        {"local": D + timedelta(days=1), "yes": end_yes, "no": [(0.75, 25), (0.74, 5), (0.60, 40)]},
    ]


with tempfile.TemporaryDirectory() as tmp:
    good = Path(tmp) / "2026" / "09" / "22" / "KXTEST-26SEP25-1.0000.parquet"
    write(good, day([(0.01, 200)]))
    st, rows = kbuild.one_file(good)

    # the checks on the file itself
    assert st["readable"] and st["starts_with_snapshot"] and st["rows"] == 5 and st["snapshots"] == 2 and st["changes"] == 3
    assert st["crossed_rows"] == 0 and st["negative_levels"] == 0 and st["end_of_day_match"] is True
    assert st["path"] == "2026/09/22/KXTEST-26SEP25-1.0000.parquet"

    # one row per minute in which the book changed, stamped with the start of that minute
    us = lambda t: int((t - datetime(1970, 1, 1)).total_seconds()) * 1_000_000
    assert [r[0] for r in rows] == [us(D), us(D + timedelta(hours=1)), us(D + timedelta(hours=3))]
    # 00:00: YES bid 0.15 x 25 (the 0.01 bid is more than 5c away); YES offered at 1 - 0.75 = 0.25 x 25,
    # 30 within 2c (adds the 0.74 bid), still 30 within 5c
    assert rows[0][1:9] == (0.15, 25.0, 25.0, 25.0, 0.25, 25.0, 30.0, 30.0) and rows[0][9] == 1
    # 01:00: two changes that cancel out, so the row shows the same book
    assert rows[1][1:9] == rows[0][1:9] and rows[1][9] == 2
    # 03:00: the best YES bid has gone, the next is 0.01 x 200
    assert rows[2][1:3] == (0.01, 200.0) and rows[2][5:7] == (0.25, 25.0)

    # the minute rows agree with an independent full replay at the end of each minute
    raw = kb.read(good)
    for r in rows:
        b = kb.book_at(raw, datetime(1970, 1, 1) + timedelta(microseconds=r[0]) + timedelta(minutes=1))
        assert kb.best(b.yes)[0] == r[1] and round(1 - kb.best(b.no)[0], 4) == r[5]

    # a recording with a missing change is caught: the replay no longer reproduces the end-of-day book
    bad = Path(tmp) / "2026" / "09" / "23" / "KXTEST-26SEP25-1.0000.parquet"
    write(bad, day([(0.15, 10), (0.01, 200)]))
    assert kbuild.one_file(bad)[0]["end_of_day_match"] is False

    # a change that takes a level below zero is counted
    neg = Path(tmp) / "2026" / "09" / "24" / "KXTEST-26SEP25-1.0000.parquet"
    write(neg, day([(0.01, 200)])[:1] + [change(D + timedelta(hours=2), "yes", 0.15, -30)])
    assert kbuild.one_file(neg)[0]["negative_levels"] == 1

# strikes and contract types are read from the ticker
import pandas as pd
m = pd.Series(["KXUSDSEKAW-26SEP25-9.8070", "KXEURUSD-26SEP2810-B1.137", "KXUSDJPY-26SEP2810-T156.500"]).str.extract(r"-([BT]?)(\d+(?:\.\d+)?)$")
assert list(m[0]) == ["", "B", "T"] and list(m[1].astype(float)) == [9.807, 1.137, 156.5]

print("all build checks passed")
