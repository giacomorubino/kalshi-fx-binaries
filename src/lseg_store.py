"""Read the LSEG history store built by scripts/lseg_history.py, as the scanner would have seen it.

    import lseg_store as ls
    ls.spot("SEK")                           minute bars: bid, ask, highs and lows
    ls.surface("SEK")                        every option and forward quote change, by item
    ls.quotes_at("SEK", when)                the same dictionary lseg_feed.quotes() gives live
    ls.level_at("SEK", when, asof)           spot at a past moment, as known at a later one
    ls.recent_range("SEK", when)             lowest bid and highest offer over the last 15 minutes
    ls.history_stats("SEK", asof)            hour-of-day variance shape and realised daily vol

The last four mirror the live functions in lseg_feed.py, so a replay can swap one module for
the other. Currencies are named as LSEG does: the non-dollar side of the pair (ccy("USDSEK")
is "SEK", ccy("EURUSD") is "EUR").

No look-ahead: a bar is stamped with the START of its minute and holds the last quote in it,
so it only becomes visible once that minute has ended. All times are UTC.
"""
import math, os
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from fx_pricer import market_hours, quote_ok

ROOT = Path(os.environ.get("LSEG_STORE_DIR", Path(__file__).resolve().parent.parent / "data" / "vendor" / "lseg"))
ET = ZoneInfo("America/New_York")
BAR, HOUR = pd.Timedelta(minutes=1), pd.Timedelta(hours=1)
# forward points -> price units (default 1e4); the same table as lseg_feed.PIP
PIP = {"JPY": 1e2, "HUF": 1e2, "THB": 1e2, "INR": 1e2, "KRW": 1e2, "CZK": 1e3,
       "MXN": 1.0, "TWD": 1.0, "PHP": 1.0, "IDR": 1.0}


def ccy(pair):
    """LSEG's name for a pair: its non-dollar side."""
    return pair[3:] if pair.startswith("USD") else pair[:3]


def _utc(when):
    t = pd.Timestamp(when)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


@lru_cache(maxsize=None)
def spot(c):
    """Minute bars for one currency, indexed by bar start."""
    return pd.read_parquet(ROOT / "spot_1m" / f"{c}.parquet").set_index("time").sort_index()


@lru_cache(maxsize=None)
def hourly(c):
    """Hourly bars for one currency, from June 2026."""
    return pd.read_parquet(ROOT / "spot_1h" / f"{c}.parquet").set_index("time").sort_index()


@lru_cache(maxsize=None)
def surface(c):
    """{item: frame of bid and ask indexed by bar start} for vol_on, vol_1w, vol_2w, vol_1m, rr_1w, bf_1w, pts_1w, pts_on."""
    d = pd.read_parquet(ROOT / "surface" / f"{c}.parquet")
    return {k: g.drop(columns="item").set_index("time").sort_index() for k, g in d.groupby("item")}


def _last(df, when, width=BAR):
    """(row, bar start) of the last bar that had finished by `when`, or (None, None)."""
    i = df.index.searchsorted(when - width, side="right") - 1
    return (None, None) if i < 0 else (df.iloc[i], df.index[i])


def quotes_at(c, when, max_days=4, quality=True):
    """What lseg_feed.quotes([c])[c] would have returned at `when`, or None if there was no spot yet.

    {spot_bid, spot_ask, spot_age_s, pts_week, vol: {ON, SW, 2W}, rr, bf}. As live, a volatility
    quote is used only if it is recent and tight (fx_pricer.quote_ok), and a skew or forward
    quote more than max_days old is ignored. quality=False reads volatility as the scanner did
    before that rule existed (28 December 2026), for comparison with its older logs.
    """
    when = _utc(when)
    row, t = _last(spot(c), when)
    if row is None or pd.isna(row.bid) or pd.isna(row.ask):
        return None
    items = surface(c)

    def mid(item):
        if item not in items:
            return None
        r, at = _last(items[item], when)
        if r is None or pd.isna(r.bid) or pd.isna(r.ask) or (when.date() - at.date()).days > max_days:
            return None
        return (float(r.ask) + float(r.bid)) / 2

    def vol_mid(item):
        if item not in items:
            return None
        r, at = _last(items[item], when)
        if r is None or pd.isna(r.bid) or pd.isna(r.ask):
            return None
        b, a = float(r.bid), float(r.ask)
        if not quality:
            return None if (when.date() - at.date()).days > max_days else (a + b) / 2
        return (a + b) / 2 if quote_ok(b, a, market_hours(at.to_pydatetime(), when.to_pydatetime())) else None

    vol = {k: vol_mid(i) for k, i in (("ON", "vol_on"), ("SW", "vol_1w"), ("2W", "vol_2w"))}
    return dict(spot_bid=float(row.bid), spot_ask=float(row.ask), spot_age_s=(when - (t + BAR)).total_seconds(),
                pts_week=(mid("pts_1w") or 0.0) / PIP.get(c, 1e4),
                vol={k: v / 100 for k, v in vol.items() if v and v > 0},
                rr=(mid("rr_1w") or 0) / 100, bf=(mid("bf_1w") or 0) / 100)


def level_at(c, when, asof=None):
    """(bid, ask) of the last minute bar at or before `when`, within 45 minutes, using only bars finished by `asof`."""
    when = _utc(when)
    asof = when + BAR if asof is None else _utc(asof)
    h = spot(c)
    h = h[(h.index > when - pd.Timedelta(minutes=45)) & (h.index <= when) & (h.index + BAR <= asof)].dropna(subset=["bid", "ask"])
    return None if h.empty else (float(h.bid.iloc[-1]), float(h.ask.iloc[-1]))


def recent_range(c, when, minutes=15):
    """(lowest bid, highest ask) over the minute bars finished in the last `minutes`, or None."""
    when = _utc(when)
    h = spot(c)
    h = h[(h.index >= when - pd.Timedelta(minutes=minutes)) & (h.index + BAR <= when)].dropna(subset=["bid", "ask"])
    return (float(h.bid.min()), float(h.ask.max())) if len(h) else None


def history_stats(c, asof, days=90):
    """Hour-of-day variance shape and realised daily vol over the `days` before `asof`, as lseg_feed.history_stats()."""
    asof = _utc(asof)
    h = hourly(c)
    h = h[(h.index >= asof.normalize() - pd.Timedelta(days=days)) & (h.index + HOUR <= asof)]
    m = ((h.bid.astype(float) + h.ask.astype(float)) / 2).dropna()
    m.index = m.index.tz_convert(ET)
    r = m.map(math.log).diff()
    gap = m.index.to_series().diff().dt.total_seconds()
    r = r[(gap <= 3700)].dropna()
    r = r.clip(-5 * r.std(), 5 * r.std())
    v = (r ** 2).groupby(r.index.hour).mean().reindex(range(24))
    v = v.fillna(v.mean())
    d = m[m.index.hour == 16]                       # last hourly mid of each FX session
    dr = d.map(math.log).diff().dropna()
    return dict(profile=list((v / v.mean()).astype(float)), realised_day=float(math.sqrt((dr ** 2).mean())), n=int(len(dr)))
