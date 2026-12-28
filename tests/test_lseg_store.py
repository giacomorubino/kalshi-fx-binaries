#!/usr/bin/env python3
"""Checks for src/lseg_store.py on a small hand-built store. Uses no licensed data."""
import os, sys, tempfile
from pathlib import Path

import pandas as pd

tmp = tempfile.TemporaryDirectory()
os.environ["LSEG_STORE_DIR"] = tmp.name
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import lseg_store as ls

T = pd.Timestamp("2026-09-22 10:00", tz="UTC")
m = lambda k: T + pd.Timedelta(minutes=k)

for sub in ("spot_1m", "spot_1h", "surface"):
    (Path(tmp.name) / sub).mkdir()
# three minute bars; the 10:02 bar jumps
pd.DataFrame({"time": [m(0), m(1), m(2)], "bid": [150.00, 150.02, 150.50], "ask": [150.02, 150.04, 150.52]}
             ).to_parquet(Path(tmp.name) / "spot_1m" / "JPY.parquet", index=False)
pd.DataFrame({"time": [m(-600), m(1), m(-600), m(-600), m(-600), m(-600 - 5 * 1440), m(5)],
              "item": ["vol_1w", "vol_1w", "vol_on", "pts_1w", "rr_1w", "vol_2w", "vol_on"],
              "bid": [7.9, 8.9, 6.0, -16.0, -0.6, 9.0, 0.17], "ask": [8.1, 9.1, 6.4, -14.0, -0.4, 9.4, 3.2]}
             ).to_parquet(Path(tmp.name) / "surface" / "JPY.parquet", index=False)

assert ls.ccy("USDJPY") == "JPY" and ls.ccy("EURUSD") == "EUR"

# nothing is visible before the first bar has finished
assert ls.quotes_at("JPY", m(0) + pd.Timedelta(seconds=30)) is None

# at 10:01:30 only the 10:00 bar has finished; the 10:01 quotes are not yet known
q = ls.quotes_at("JPY", m(1) + pd.Timedelta(seconds=30))
assert (q["spot_bid"], q["spot_ask"]) == (150.00, 150.02) and q["spot_age_s"] == 30
assert abs(q["vol"]["SW"] - 0.080) < 1e-12 and abs(q["vol"]["ON"] - 0.062) < 1e-12
assert abs(q["pts_week"] - (-0.15)) < 1e-12              # -15 points on a yen pair is -0.15
assert abs(q["rr"] - (-0.005)) < 1e-12 and q["bf"] == 0  # no butterfly quote on file
assert "2W" not in q["vol"]                              # its only quote is more than four days old

# at 10:02:00 the 10:01 bar and the new one-week vol have arrived
q = ls.quotes_at("JPY", m(2))
assert q["spot_bid"] == 150.02 and abs(q["vol"]["SW"] - 0.090) < 1e-12

# a quote whose bid-to-offer gap is wider than its midpoint is not priced from: 0.17 bid, 3.2 offered
q = ls.quotes_at("JPY", m(7))
assert "ON" not in q["vol"] and abs(q["vol"]["SW"] - 0.090) < 1e-12

# the level at 10:02, asked for later, is the bar that contains it; asked for at once, the one before
assert ls.level_at("JPY", m(2), asof=m(10)) == (150.50, 150.52)
assert ls.level_at("JPY", m(2), asof=m(2)) == (150.02, 150.04)
assert ls.level_at("JPY", m(120), asof=m(130)) is None   # nothing within 45 minutes

# the range uses finished bars only
assert ls.recent_range("JPY", m(2)) == (150.00, 150.04)
assert ls.recent_range("JPY", m(3)) == (150.00, 150.52)

# hour-of-day profile and realised vol: a flat series with one known daily move
hrs = pd.date_range("2026-08-01", "2026-09-20", freq="1h", tz="UTC")
px = pd.Series(100.0, index=hrs)
px[hrs >= pd.Timestamp("2026-09-10 12:00", tz="UTC")] = 101.0
pd.DataFrame({"time": hrs, "bid": px.values - 0.01, "ask": px.values + 0.01}).to_parquet(Path(tmp.name) / "spot_1h" / "JPY.parquet", index=False)
s = ls.history_stats("JPY", "2026-09-20")
assert len(s["profile"]) == 24 and abs(sum(s["profile"]) / 24 - 1) < 1e-9 and s["realised_day"] > 0
before = ls.history_stats("JPY", "2026-09-10 11:00")
assert before["realised_day"] == 0                       # the move had not happened yet

# the pip table matches the live feed's
src = (ROOT / "src" / "lseg_feed.py").read_text(encoding="utf-8")
live = eval(src[src.index("PIP = ") + 6: src.index("}", src.index("PIP = ")) + 1])
assert live == ls.PIP

print("all LSEG store checks passed")
