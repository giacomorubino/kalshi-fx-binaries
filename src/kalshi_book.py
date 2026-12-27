"""Rebuild a Kalshi order book from a recorded file of snapshots and changes.

A Kalshi book has two lists of resting BIDS: bids for YES and bids for NO. There are no
separate offers, because an offer to sell YES at p is the same order as a bid for NO at
1 - p. So the best price to buy YES is 1 minus the best NO bid, and the best price to buy
NO is 1 minus the best YES bid.

A recorded file (one market, one UTC day) is a list of rows in the order they happened:
  orderbook_snapshot   the whole book: yes_prices/yes_sizes and no_prices/no_sizes
  orderbook_delta      one change: add delta_size (signed) at delta_price on delta_side
Rows must be replayed in file order. A snapshot with no levels means the market closed.
"""
from collections import namedtuple

Book = namedtuple("Book", "time yes no")       # yes, no: {price: size} of resting bids


def replay(rows):
    """Yield (time, yes_bids, no_bids, row) after every row. The dicts are live: copy to keep one."""
    yes, no = {}, {}
    for r in rows:
        if r["event_type"] == "orderbook_snapshot":
            yes = {float(p): float(s) for p, s in zip(_l(r["yes_prices"]), _l(r["yes_sizes"]))}
            no = {float(p): float(s) for p, s in zip(_l(r["no_prices"]), _l(r["no_sizes"]))}
            t = r["local_timestamp"]
        else:
            side = yes if r["delta_side"] == "yes" else no
            p = round(float(r["delta_price"]), 4)
            size = side.get(p, 0.0) + float(r["delta_size"])
            if size > 1e-9:
                side[p] = size
            else:
                side.pop(p, None)
            t = r["timestamp"] if r["timestamp"] is not None and r["timestamp"] == r["timestamp"] else r["local_timestamp"]
        yield t, yes, no, r


def _l(x):
    return [] if x is None else list(x)


def read(path):
    """Rows of a recorded parquet file as dicts, in file order."""
    import pyarrow.parquet as pq
    return pq.read_table(path).to_pylist()


def book_at(rows, when):
    """The book as it stood just before `when` (a naive UTC datetime)."""
    last = Book(None, {}, {})
    for t, yes, no, _ in replay(rows):
        if t is not None and t >= when:
            break
        last = Book(t, dict(yes), dict(no))
    return last


def best(side):
    """(price, size) of the highest bid, or (None, 0)."""
    if not side:
        return None, 0.0
    p = max(side)
    return p, side[p]


def offers(book, outcome):
    """Offers to buy `outcome` ('yes' or 'no') from, cheapest first: [(price, size), ...]."""
    other = book.no if outcome == "yes" else book.yes
    return [(round(1 - p, 4), s) for p, s in sorted(other.items(), reverse=True)]


def fill(book, outcome, dollars, limit=1.0):
    """Walk the offers with a budget. Returns (contracts, average price, worst price paid)."""
    n = cost = 0.0
    worst = None
    for p, s in offers(book, outcome):
        if p > limit or cost >= dollars:
            break
        take = min(s, (dollars - cost) / p)
        n, cost, worst = n + take, cost + take * p, p
    return n, (cost / n if n else None), worst
