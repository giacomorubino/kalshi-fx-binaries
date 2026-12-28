#!/usr/bin/env python3
"""Checks for src/bt_stats.py and src/bt_fill.py on numbers worked out by hand."""
import math, sys
from collections import namedtuple
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import bt_stats as st
from bt_fill import Fills, fee

# ---- scores
p, y = [0.9, 0.9, 0.1, 0.5], [1, 0, 0, 1]
assert abs(st.brier(p, y) - (0.01 + 0.81 + 0.01 + 0.25) / 4) < 1e-12
assert abs(st.log_score([0.5, 0.5], [1, 0]) - math.log(2)) < 1e-12
assert st.log_score([1.0], [0]) < 10                       # a failed certainty is clipped, not infinite

# Murphy: forecasts 0.2 (5 cases, 1 happens) and 0.8 (5 cases, 4 happen) are perfectly reliable
p = [0.2] * 5 + [0.8] * 5
y = [1, 0, 0, 0, 0, 1, 1, 1, 1, 0]
m = st.murphy(p, y)
assert abs(m["reliability"]) < 1e-12 and abs(m["uncertainty"] - 0.25) < 1e-12
assert abs(m["resolution"] - 0.09) < 1e-12                  # each band sits 0.3 from the base rate of 0.5
assert abs(m["brier"] - 0.16) < 1e-12 and abs(m["brier_banded"] - m["brier"]) < 1e-12
# the same outcomes forecast at 0.4 and 0.6 are less reliable and score worse
m2 = st.murphy([0.4] * 5 + [0.6] * 5, y)
assert abs(m2["reliability"] - 0.04) < 1e-12 and m2["brier"] > m["brier"]
assert st.reliability_table(p, y) == [(2, 5, 0.2, 0.2), (8, 5, 0.8, 0.8)]

# ---- moves
assert abs(st.pit([0.0])[0] - 0.5) < 1e-12 and st.pit([-10])[0] < 1e-6
assert st.qlike([4.0], [4.0]) == 0.0 and st.qlike([1.0], [4.0]) > st.qlike([3.0], [4.0]) > 0

# ---- bootstrap by day: 3 days, the statistic is a mean, every draw is a mean of whole days
vals = np.array([1.0, 1.0, 1.0, 5.0, 9.0, 9.0])
days = np.array(["a", "a", "a", "b", "c", "c"])
d = st.day_bootstrap(days, lambda i: vals[i].mean(), draws=500, seed=1)
assert len(d) == 500 and d.min() >= 1.0 and d.max() <= 9.0
assert set(np.round(d, 6)) <= {round(float(np.mean(np.concatenate([vals[days == a], vals[days == b], vals[days == c]]))), 6)
                              for a in "abc" for b in "abc" for c in "abc"}
lo, hi = st.interval(d, 0.9)
assert lo < vals.mean() < hi
# resampling contracts instead of days would understate the spread: the day-level interval is wider
rng = np.random.default_rng(1)
naive = np.array([vals[rng.integers(0, 6, 6)].mean() for _ in range(500)])
assert d.std() > naive.std()
# blocks of consecutive days still return one statistic per draw
assert len(st.day_bootstrap(days, lambda i: vals[i].mean(), draws=50, block=2)) == 50

# ---- permutation: every day positive is as extreme as it gets; a balanced record is not
assert st.permutation_p([1.0] * 12, draws=4000) < 0.01
assert st.permutation_p([1, -1, 1, -1, 1, -1], draws=4000) > 0.3

# ---- Benjamini-Hochberg on a textbook case: thresholds 0.01, 0.02, 0.03, 0.04, 0.05 at q = 5%
assert list(st.benjamini_hochberg([0.001, 0.008, 0.039, 0.041, 0.9], q=0.05)) == [True, True, False, False, False]
assert list(st.benjamini_hochberg([0.03, 0.02, 0.01], q=0.05)) == [True, True, True]

# ---- deflated Sharpe: more trials raise the bar; a long steady record clears it, a short lumpy one does not
rng = np.random.default_rng(0)
steady = 0.3 + rng.normal(0, 1, 400)
one, many = st.deflated_sharpe(steady, trials=1), st.deflated_sharpe(steady, trials=50)
assert one["benchmark"] == 0 and many["benchmark"] > 0 and many["probability"] < one["probability"]
assert one["probability"] > 0.99
lumpy = np.array([0.2] * 19 + [-3.5])                       # small wins and one large loss: the shape of selling longshots
assert st.deflated_sharpe(lumpy, trials=9)["probability"] < 0.6 and st.deflated_sharpe(lumpy, trials=1)["skew"] < -3

# ---- probability of backtest overfitting: noise overfits, a real edge does not
noise = rng.normal(0, 1, (160, 20))
real = noise.copy()
real[:, 0] += 1.0
assert st.pbo(noise)["splits"] == 70                         # 8 blocks, choose 4
assert st.pbo(real)["pbo"] < 0.05 < st.pbo(noise)["pbo"]

# ---- fees and fills
assert fee(0.14, 52) == 0.4383 and fee(0.20, 1) == 0.0112 and fee(0.10, 100) == 0.63      # as charged on real fills
Book = namedtuple("Book", "time yes no")
book = Book(None, {0.15: 25.0}, {0.75: 25.0, 0.60: 40.0})   # YES offered at 0.25 x 25 and 0.40 x 40
sim = Fills(book=lambda ticker, when: book)
assert sim.available("T", "yes", None) == [(0.25, 25.0), (0.40, 40.0)]
got = sim.execute("T", "yes", 0.30, 30, None)               # limit stops at the first level
assert got["filled"] == 25 and got["levels"] == [(0.25, 25)] and abs(got["avg"] - 0.25) < 1e-12
assert got["fee"] == fee(0.25, 25)
# the same quote cannot be bought twice
assert sim.execute("T", "yes", 0.30, 30, None)["filled"] == 0
assert sim.available("T", "yes", None) == [(0.40, 40.0)]
# if the recording later shows more at that price, only the excess is available
book = Book(None, {0.15: 25.0}, {0.75: 40.0, 0.60: 40.0})
assert sim.available("T", "yes", None)[0] == (0.25, 15.0)
# a deeper limit walks the book; other contracts and the other side are untouched
got = sim.execute("T", "yes", 0.40, 100, None)
assert got["levels"] == [(0.25, 15), (0.40, 40)] and got["filled"] == 55
assert sim.execute("U", "yes", 0.25, 5, None)["filled"] == 5 and sim.available("T", "no", None) == [(0.85, 25.0)]

print("all backtest library checks passed")
