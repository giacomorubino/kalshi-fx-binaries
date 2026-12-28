"""Fill simulator: what an order would have got against the recorded order book.

Rules (docs/TEST_PLAN.md, phase 2):
  * an order is matched against the book as recorded at the second it arrives, every price
    level, cheapest first, up to its limit price;
  * only displayed size can be bought;
  * size the replay has already taken at a price is never available again. If the recording
    later shows MORE at that price than the replay has taken there, only the excess is;
  * the order is immediate-or-cancel: what does not fill is dropped;
  * Kalshi's taker fee is 7% x price x (1 - price) per contract, charged to a hundredth of a
    cent. (The account's real fills show this: 52 contracts at 14c cost $0.4383 in fees.)
"""
import math

import kac_store as ks
import kalshi_book as kb


def fee(price, count):
    """Taker fee in dollars for `count` contracts at `price`, as Kalshi charges it."""
    return round(0.07 * count * price * (1 - price), 4)


class Fills:
    """Remembers what the replay has taken, so the same resting quote is not bought twice."""

    def __init__(self, book=ks.book):
        self.taken = {}                                  # (ticker, outcome, price) -> contracts taken so far
        self._book = book

    def available(self, ticker, outcome, when):
        """Offers still open to the replay: [(price, size), ...] cheapest first."""
        b = self._book(ticker, when)
        if b is None:
            return []
        out = []
        for p, s in kb.offers(b, outcome):
            left = s - self.taken.get((ticker, outcome, p), 0.0)
            if left > 1e-9:
                out.append((p, left))
        return out

    def execute(self, ticker, outcome, limit, count, when):
        """Send an immediate-or-cancel buy. Returns dict(filled, cost, fee, avg, levels)."""
        outcome = outcome.lower()
        want, levels = float(count), []
        for p, s in self.available(ticker, outcome, when):
            if p > limit + 1e-9 or want <= 1e-9:
                break
            take = math.floor(min(s, want) + 1e-9)       # whole contracts
            if take < 1:
                continue
            levels.append((p, take))
            self.taken[ticker, outcome, p] = self.taken.get((ticker, outcome, p), 0.0) + take
            want -= take
        n = sum(k for _, k in levels)
        cost = sum(p * k for p, k in levels)
        return dict(filled=n, cost=round(cost, 4), fee=sum(fee(p, k) for p, k in levels) if n else 0.0,
                    avg=cost / n if n else None, levels=levels)
