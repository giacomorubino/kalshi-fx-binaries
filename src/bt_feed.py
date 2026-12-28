"""Run the live scanner's own code at any past moment, fed from the historical stores.

The scanner (scripts/fx_scan.py) reads three things from the outside world: LSEG quotes,
Kalshi's list of open contracts, and Kalshi's order books. Replay puts store readers in place
of each and then calls the scanner's functions unchanged, so what is tested is the code that
trades, not a copy of it.

    from bt_feed import Replay
    r = Replay()
    rows, locks = r.price("2026-10-14 15:00", "USDSEK", "KXUSDSEKAW-26OCT16")

Nothing here can see ahead of `now`: quotes come from lseg_store (bars that had finished),
books from the recorded file replayed up to that second, statistics from the days before.
"""
import json, statistics, sys
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fx_scan as S                       # the frozen scanner
import kac_store as ks
import kalshi_book as kb
import lseg_store as ls


@lru_cache(maxsize=512)
def _rows(path):
    return kb.read(path)


def settle_time(closes):
    """Observation time of a ladder from its closing time: some close a minute early (16:59 for 17:00)."""
    t = pd.Timestamp(closes)
    return (t + pd.Timedelta(minutes=1) if t.minute in (29, 59) else t).to_pydatetime()


class Replay:
    def __init__(self, quality=True, sched=None, books="l2"):
        """books: "l2" replays the recorded order book at every call; "none" gives the scanner empty
        books, which leaves every fair value unchanged and is far quicker when only the model's
        probabilities are wanted (the Kalshi quotes are then joined from the minute table)."""
        c = ks.contracts()
        c = c[c.strike_type.notna()]
        self.events = {e: g.sort_values("floor_strike") for e, g in c.groupby("event_ticker")}
        ev = c.groupby(["event_ticker", "pair"], as_index=False).agg(opens=("opens", "min"), closes=("settles", "max"))
        ev["T"] = ev.closes.map(settle_time)
        ev["Tts"] = ev["T"].map(pd.Timestamp)
        self.ladder_table = ev
        self.quality, self.book_mode = quality, books
        self.lseg_shift = timedelta(0)                 # placebo only: read LSEG as it stood this long before `now`
        self.sched = self._schedules() if sched is None else sched
        self.now = self.book_time = None
        self.spot = None                               # (bid, ask) or (bid, ask, age in seconds) to use in place of the store's spot
        self._stats = {}
        S.get, S.books = self._get, self._books        # the scanner now reads the stores

    # ---- what the scanner asks Kalshi for
    def _get(self, path, **q):
        if path != "/markets" or "event_ticker" not in q:
            raise RuntimeError(f"replay has no answer for {path}")
        return {"markets": self.markets(q["event_ticker"])}

    def markets(self, event):
        """Contracts of a ladder that were open at `now`, in the shape Kalshi's API returns."""
        g = self.events.get(event)
        if g is None:
            return []
        now = pd.Timestamp(self.now)
        g = g[(g.opens <= now) & (g.settles + pd.Timedelta(minutes=1) > now)]
        return [dict(ticker=t, status="active", strike_type=st, floor_strike=None if pd.isna(lo) else float(lo),
                     cap_strike=None if pd.isna(hi) else float(hi), yes_sub_title=lab)
                for t, st, lo, hi, lab in zip(g.market_ticker, g.strike_type, g.floor_strike, g.cap_strike, g.label)]

    def _books(self, tickers):
        """{ticker: (YES bids, NO bids)} best first, every price level, as recorded at book_time."""
        if self.book_mode == "none":
            return {}
        when, out = pd.Timestamp(self.book_time), {}
        naive = when.tz_convert("UTC").tz_localize(None).to_pydatetime()
        for t in tickers:
            f = ks.l2_path(t, when.tz_convert("UTC"))
            if not f.exists():
                continue
            b = kb.book_at(_rows(str(f)), naive)
            out[t] = (sorted(b.yes.items(), reverse=True), sorted(b.no.items(), reverse=True))
        return out

    # ---- what the scanner asks LSEG for (the `L` argument of price_ladder)
    def level_at(self, c, when):
        return ls.level_at(c, when, asof=self.now)

    def recent_range(self, c):
        return ls.recent_range(c, self.now)

    def quotes(self, c, deep=False):
        try:
            q = ls.quotes_at(c, self.now - self.lseg_shift, quality=self.quality)
        except FileNotFoundError:
            return None
        if q and self.spot:
            q["spot_bid"], q["spot_ask"] = self.spot[:2]
            if len(self.spot) > 2:
                q["spot_age_s"] = self.spot[2]
        if q and deep:                                 # as live: a wide quote also gets its recent range
            st = self.stats(c)
            d = st["realised_day"] if st else 0.005
            if (q["spot_ask"] - q["spot_bid"]) / 2 > 0.1 * d * q["spot_bid"]:
                q["rng"] = self.recent_range(c)
        return q

    def stats(self, c):
        """Hour-of-day profile and realised vol as the live scanner would have cached them that UTC day."""
        day = pd.Timestamp(self.now).tz_convert("UTC").normalize()
        if (c, day) not in self._stats:
            try:
                self._stats[c, day] = ls.history_stats(c, day)
            except Exception:
                self._stats[c, day] = None
        return self._stats[c, day]

    # ---- the scan itself
    def ladders(self, now):
        """(pair, event, settlement time) of every ladder the live scanner would have looked at."""
        now = pd.Timestamp(now)
        t = self.ladder_table
        lo, hi = timedelta(minutes=S.CFG["min_minutes"]), timedelta(days=S.CFG["max_days"])
        t = t[(t.opens <= now) & (t.Tts - now > lo) & (t.Tts - now < hi)]
        return [(p, e, T) for p, e, T in zip(t.pair, t.event_ticker, t["T"])]

    def pooled(self, ccys):
        prof = [s["profile"] for s in (self.stats(c) for c in sorted(ccys)) if s]
        return [statistics.mean(p[i] for p in prof) for i in range(24)] if prof else None

    def price(self, now, pair, event, T=None, pooled=None, only=None, deep=False, notes=None, book_lag=0.0):
        """One ladder through fx_scan.price_ladder at `now`. Returns (rows, locked pairs)."""
        now = pd.Timestamp(now)
        now = (now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")).to_pydatetime()
        self.now, self.book_time = now, now + timedelta(seconds=book_lag)
        if T is None:
            T = settle_time(self.events[event].settles.max())
        c = S.ccy(pair)
        if pooled is None:
            pooled = self.pooled({S.ccy(p) for p, _, _ in self.ladders(now)} | {c})
        notes = [] if notes is None else notes
        return S.price_ladder(now, pair, event, T, self.quotes(c, deep), self.stats(c), pooled,
                              self.sched.get(f"FX.{pair[:3]}/{pair[3:]}"), notes, self, only)

    @staticmethod
    def _schedules():
        """Pyth feed hours: the latest copy the live scanner cached. The rules are weekly, so one copy serves."""
        files = sorted((ROOT / "data" / "scans" / "cache").glob("pyth_*.json"))
        return json.loads(files[-1].read_text()) if files else {}
