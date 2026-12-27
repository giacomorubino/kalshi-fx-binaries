#!/usr/bin/env python3
"""Checks for the order book replay in src/kalshi_book.py, on a small hand-built recording."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import kalshi_book as kb

T0 = datetime(2026, 9, 22)


def snap(t, yes, no):
    return {"event_type": "orderbook_snapshot", "timestamp": None, "local_timestamp": t,
            "yes_prices": [p for p, _ in yes], "yes_sizes": [s for _, s in yes],
            "no_prices": [p for p, _ in no], "no_sizes": [s for _, s in no],
            "delta_price": None, "delta_size": None, "delta_side": None}


def delta(t, side, price, size):
    return {"event_type": "orderbook_delta", "timestamp": t, "local_timestamp": t,
            "yes_prices": None, "yes_sizes": None, "no_prices": None, "no_sizes": None,
            "delta_price": price, "delta_size": size, "delta_side": side}


ROWS = [
    snap(T0, [(0.15, 25), (0.01, 200)], [(0.75, 25), (0.60, 40)]),
    delta(T0 + timedelta(hours=1), "no", 0.80, 10),          # a better NO bid: YES now offered at 0.20
    delta(T0 + timedelta(hours=2), "no", 0.80, -10),         # and it is pulled again
    delta(T0 + timedelta(hours=3), "yes", 0.15, -25),        # the best YES bid is hit in full
    snap(T0 + timedelta(hours=4), [], []),                   # market closed
]

# the opening book: YES is offered at 1 - 0.75 and NO at 1 - 0.15
b = kb.book_at(ROWS, T0 + timedelta(minutes=30))
assert kb.best(b.yes) == (0.15, 25.0) and kb.best(b.no) == (0.75, 25.0)
assert kb.offers(b, "yes") == [(0.25, 25.0), (0.40, 40.0)]
assert kb.offers(b, "no")[0] == (0.85, 25.0)

# a change is applied only from its own time onwards
assert kb.offers(kb.book_at(ROWS, T0 + timedelta(hours=1)), "yes")[0] == (0.25, 25.0)
assert kb.offers(kb.book_at(ROWS, T0 + timedelta(hours=1, seconds=1)), "yes")[0] == (0.20, 10.0)
assert kb.offers(kb.book_at(ROWS, T0 + timedelta(hours=2, seconds=1)), "yes")[0] == (0.25, 25.0)

# a level taken to zero disappears, and an empty snapshot clears the book
assert kb.best(kb.book_at(ROWS, T0 + timedelta(hours=3, seconds=1)).yes) == (0.01, 200.0)
end = kb.book_at(ROWS, T0 + timedelta(hours=5))
assert end.yes == {} and end.no == {} and kb.best(end.yes) == (None, 0.0)

# walking the offers with a budget: $5 buys 20 at 0.25; $10 takes all 25 and continues at 0.40
n, avg, worst = kb.fill(b, "yes", 5)
assert abs(n - 20) < 1e-9 and abs(avg - 0.25) < 1e-9 and worst == 0.25
n, avg, worst = kb.fill(b, "yes", 10)
assert abs(n - (25 + 3.75 / 0.40)) < 1e-9 and worst == 0.40
# a limit stops the walk at the first level
n, avg, worst = kb.fill(b, "yes", 10, limit=0.30)
assert abs(n - 25) < 1e-9 and worst == 0.25

# the two best bids never add to more than $1 at any point in the replay
for _, yes, no, _ in kb.replay(ROWS):
    by, bn = kb.best(yes)[0], kb.best(no)[0]
    assert by is None or bn is None or by + bn <= 1.0

print("all order book checks passed")
