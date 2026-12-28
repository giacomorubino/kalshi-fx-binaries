"""A recorded order book at any second, quickly.

kalshi_book.book_at replays a file from its first row every time it is asked. The backtest
asks millions of times, so DayBook reads a file once, keeps the book as it stood every few
hundred rows, and answers from the nearest of those. The answer is the same book, level for
level, as kalshi_book.book_at gives (tests/test_bt_books.py checks this on recorded files).

    import bt_books as bb
    b = bb.book("KXUSDJPY-26OCT1410-T152.000", "2026-10-14 13:45:00")     # kalshi_book.Book or None
"""
from collections import OrderedDict
from datetime import datetime, timezone

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

import kac_store as ks
import kalshi_book as kb

STEP = 256                       # rows between kept copies of the book (more in very long files)
KEEP = 96                        # files held in memory per process, at most
ROWS = 16_000_000                # and at most this many rows between them
NEVER = np.iinfo(np.int64).min
COLS = ["timestamp", "local_timestamp", "event_type", "yes_prices", "yes_sizes", "no_prices", "no_sizes",
        "delta_price", "delta_size", "delta_side"]
EPOCH = datetime(1970, 1, 1)


def _micros(when):
    """A time as microseconds since 1970, UTC. Naive datetimes are taken as UTC."""
    if isinstance(when, datetime):
        if when.tzinfo is not None:
            when = when.astimezone(timezone.utc).replace(tzinfo=None)
        d = when - EPOCH
        return (d.days * 86400 + d.seconds) * 1_000_000 + d.microseconds
    import pandas as pd
    t = pd.Timestamp(when)
    t = t.tz_convert("UTC").tz_localize(None) if t.tzinfo is not None else t
    return int(t.value // 1000)


class DayBook:
    """One market, one UTC day of recorded snapshots and changes."""

    def __init__(self, path):
        t = pq.read_table(path, columns=COLS)
        n = self.n = t.num_rows
        col = lambda k: t.column(k).combine_chunks()
        snap = pc.fill_null(pc.equal(col("event_type"), "orderbook_snapshot"), False).to_numpy(zero_copy_only=False)
        ts = pc.fill_null(col("timestamp").cast(pa.int64()), NEVER).to_numpy(zero_copy_only=False)
        loc = pc.fill_null(col("local_timestamp").cast(pa.int64()), NEVER).to_numpy(zero_copy_only=False)
        when = np.where(snap | (ts == NEVER), loc, ts)                   # the time kalshi_book.replay gives each row
        self.reach = np.maximum.accumulate(when) if n else when          # first row at or after t = first reach >= t
        self.snap = snap
        self.yes_side = pc.fill_null(pc.equal(col("delta_side"), "yes"), False).to_numpy(zero_copy_only=False)
        self.price = pc.fill_null(col("delta_price").cast(pa.float64()), 0.0).to_numpy(zero_copy_only=False)
        self.size = pc.fill_null(col("delta_size").cast(pa.float64()), 0.0).to_numpy(zero_copy_only=False)
        self.full = {}                                                   # row -> (yes bids, no bids) for snapshot rows
        idx = np.flatnonzero(snap)
        if len(idx):
            rows = t.select(["yes_prices", "yes_sizes", "no_prices", "no_sizes"]).take(pa.array(idx)).to_pylist()
            for i, r in zip(idx.tolist(), rows):
                self.full[i] = ({float(p): float(s) for p, s in zip(r["yes_prices"] or [], r["yes_sizes"] or [])},
                                {float(p): float(s) for p, s in zip(r["no_prices"] or [], r["no_sizes"] or [])})
        self.step = max(STEP, n // 200)
        self.kept = []                                                   # kept[k] = book after the first k * step rows
        yes, no = {}, {}
        for a in range(0, n + 1, self.step):
            self.kept.append((dict(yes), dict(no)))
            yes, no = self._apply(yes, no, a, min(a + self.step, n))
        self._last = (None, None, None)

    def _apply(self, yes, no, a, b):
        """Apply rows a..b-1 to the two dicts (changed in place, or replaced at a snapshot)."""
        if a >= b:
            return yes, no
        snap, side, price, size = (x[a:b].tolist() for x in (self.snap, self.yes_side, self.price, self.size))
        for j in range(b - a):
            if snap[j]:
                y, n_ = self.full[a + j]
                yes, no = dict(y), dict(n_)
                continue
            d = yes if side[j] else no
            p = round(price[j], 4)
            s = d.get(p, 0.0) + size[j]
            if s > 1e-9:
                d[p] = s
            else:
                d.pop(p, None)
        return yes, no

    def at(self, when):
        """The book just before `when`: every row whose time is earlier, up to the first that is not."""
        i = int(np.searchsorted(self.reach, _micros(when), side="left"))
        if self._last[0] != i:
            k = i // self.step
            y, n_ = self.kept[k]
            y, n_ = self._apply(dict(y), dict(n_), k * self.step, i)
            self._last = (i, y, n_)
        return kb.Book(None, dict(self._last[1]), dict(self._last[2]))


_open = OrderedDict()


def day(path):
    """The DayBook for a file, kept in memory for the most recently used KEEP files."""
    key = str(path)
    b = _open.get(key)
    if b is None:
        b = _open[key] = DayBook(path)
        while len(_open) > 1 and (len(_open) > KEEP or sum(x.n for x in _open.values()) > ROWS):
            _open.popitem(last=False)
    else:
        _open.move_to_end(key)
    return b


def book(market_ticker, when):
    """The full book of one contract just before `when`. None if that day was not recorded."""
    f = ks.l2_path(market_ticker, ks._utc(when))
    if not f.exists():
        return None
    return day(f).at(when)
