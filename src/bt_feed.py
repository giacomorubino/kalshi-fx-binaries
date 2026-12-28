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
import json, math, statistics, sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fx_scan as S                       # the frozen scanner
import bt_books as bb
import kac_store as ks
import lseg_store as ls
from fx_pricer import Z25

ROOT2 = math.sqrt(2)

TOTAL_VAR = S.total_var                   # the scanner's own variance function, kept so a variant can stand in for it
_SEEN = {}                                # prob_above answers already worked out at this scan time


def prob_above(F, K, w, rr_ratio=0.0, bf_ratio=0.0, usd_base=False):
    """fx_pricer.prob_above with its helper functions written out in line, and its answers remembered.

    The scanner's test of whether a maker is quoting a coherent curve calls prob_above about
    16,000 times per ladder. This does the same floating-point operations in the same order, so
    the result is the same number bit for bit (tests/test_bt_fast.py checks that on random
    inputs), and it is several times quicker. The replay uses it in place of the original.
    """
    key = (F, K, w, rr_ratio, bf_ratio, usd_base)
    p = _SEEN.get(key)
    if p is not None:
        return p
    if w <= 1e-14:
        return float(F > K)
    s = math.sqrt(w)
    b, c = rr_ratio / (2 * Z25), bf_ratio / Z25 ** 2
    h = F * s * 1e-3
    k = K - h
    x = 2 * math.tanh(math.log(k / F) / s / 2)
    y = 1 + b * x + c * x * x
    v = s * (y if y > 0.25 else 0.25)
    d = math.log(F / k) / v + v / 2
    lo = F * (0.5 * math.erfc(-d / ROOT2)) - k * (0.5 * math.erfc(-(d - v) / ROOT2))
    k = K + h
    x = 2 * math.tanh(math.log(k / F) / s / 2)
    y = 1 + b * x + c * x * x
    v = s * (y if y > 0.25 else 0.25)
    d = math.log(F / k) / v + v / 2
    hi = F * (0.5 * math.erfc(-d / ROOT2)) - k * (0.5 * math.erfc(-(d - v) / ROOT2))
    p = (lo - hi) / (2 * h)
    if usd_base:
        x = 2 * math.tanh(math.log(K / F) / s / 2)
        y = 1 + b * x + c * x * x
        v = s * (y if y > 0.25 else 0.25)
        d = math.log(F / K) / v + v / 2
        p = (F * (0.5 * math.erfc(-d / ROOT2)) - K * (0.5 * math.erfc(-(d - v) / ROOT2)) + K * p) / F
    p = min(1.0, max(0.0, p))
    _SEEN[key] = p
    return p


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
        self.tweak = None                              # phase 2 variants: "implied", "realised", "noskew" or "lag1"
        self._bk = (None, None)
        self._mk = (None, None)
        self._qs = (None, None)
        self._stats = {}
        self.missed = Counter()                        # inputs the stores could not supply, by kind and currency
        S.get, S.books = self._get, self._books        # the scanner now reads the stores
        S.prob_above = prob_above                      # same numbers as the scanner's own, quicker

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
        if self._mk[0] == (event, self.now):           # asked again at the same moment by a variant
            return [dict(m) for m in self._mk[1]]
        now = pd.Timestamp(self.now)
        g = g[(g.opens <= now) & (g.settles + pd.Timedelta(minutes=1) > now)]
        out = [dict(ticker=t, status="active", strike_type=st, floor_strike=None if pd.isna(lo) else float(lo),
                    cap_strike=None if pd.isna(hi) else float(hi), yes_sub_title=lab)
               for t, st, lo, hi, lab in zip(g.market_ticker, g.strike_type, g.floor_strike, g.cap_strike, g.label)]
        self._mk = ((event, self.now), out)
        return [dict(m) for m in out]

    def _books(self, tickers):
        """{ticker: (YES bids, NO bids)} best first, every price level, as recorded at book_time."""
        if self.book_mode == "none":
            return {}
        key = (self.book_time, tuple(tickers))
        if self._bk[0] == key:                         # the same ladder at the same second, asked again by a variant
            return self._bk[1]
        out = {}
        for t in tickers:
            b = bb.book(t, self.book_time)
            if b is not None:
                out[t] = (sorted(b.yes.items(), reverse=True), sorted(b.no.items(), reverse=True))
        self._bk = (key, out)
        return out

    # ---- what the scanner asks LSEG for (the `L` argument of price_ladder)
    def level_at(self, c, when):
        return ls.level_at(c, when, asof=self.now)

    def recent_range(self, c):
        return ls.recent_range(c, self.now)

    def quotes(self, c, deep=False):
        key = (c, self.now - self.lseg_shift, self.quality)
        if self._qs[0] == key:                         # asked again at the same moment by a variant
            q = self._qs[1]
            q = q and dict(q, vol=dict(q["vol"]))
        else:
            try:
                q = ls.quotes_at(c, self.now - self.lseg_shift, quality=self.quality)
            except FileNotFoundError:
                self.missed[f"no LSEG file for {c}"] += 1
                return None
            self._qs = (key, q and dict(q, vol=dict(q["vol"])))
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
                self.missed[f"no history statistics for {c}"] += 1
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
        if now != self.now:
            _SEEN.clear()
        self.now, self.book_time = now, now + timedelta(seconds=book_lag)
        if T is None:
            T = settle_time(self.events[event].settles.max())
        c = S.ccy(pair)
        if pooled is None:
            pooled = self.pooled({S.ccy(p) for p, _, _ in self.ladders(now)} | {c})
        notes = [] if notes is None else notes
        st, keep = self.stats(c), self.spot
        if self.tweak == "lag1":                       # the spot quote of a minute earlier
            old = ls.quotes_at(c, now - self.lseg_shift - timedelta(seconds=60), quality=self.quality)
            if old:
                self.spot = (old["spot_bid"], old["spot_ask"], old["spot_age_s"] + 60)
        q = self.quotes(c, deep)
        self.spot = keep
        if q and self.tweak == "noskew":
            q["rr"] = q["bf"] = 0.0
        if st and self.tweak == "implied":             # no realised alternative; daily move from the one-week quote
            st = dict(st, n=0)
        S.total_var = TOTAL_VAR
        if st and st["n"] >= 30 and self.tweak == "realised":
            rd = st["realised_day"]
            S.total_var = lambda a, b, quotes, profile, hol_min=0.0: rd ** 2 * S.var_time(a, b, profile)
        try:
            return S.price_ladder(now, pair, event, T, q, st, pooled,
                                  self.sched.get(f"FX.{pair[:3]}/{pair[3:]}"), notes, self, only)
        finally:
            S.total_var = TOTAL_VAR

    @staticmethod
    def _schedules():
        """Pyth feed hours: the latest copy the live scanner cached. The rules are weekly, so one copy serves."""
        pinned = ROOT / "data" / "vendor" / "backtest" / "pyth_schedule.json"
        if not pinned.exists():                        # one named copy, so a run cannot pick up a newer file part way through
            raise RuntimeError(f"the replay needs the pinned copy of the settlement feed's hours: {pinned}")
        return json.loads(pinned.read_text())
