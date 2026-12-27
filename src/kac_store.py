"""Read the historical order book store built by scripts/kac_build.py.

    import kac_store as ks
    ks.contracts()                                  every FX contract: pair, strike, settlement time
    ks.quotes("KXUSDSEKAW-26SEP25")                 top of book for a whole ladder, minute by minute
    ks.ladder("KXUSDSEKAW-26SEP25", when)           the ladder as it stood at one moment
    ks.book("KXUSDSEKAW-26SEP25-9.8070", when)      the full book of one contract at one moment

All times are UTC. `when` may be a datetime or anything pandas can parse.

No look-ahead: a row of the minute table describes the book at the END of its minute, so
ladder() only uses rows whose minute had fully finished by `when`. For the exact book at an
exact second, use book(), which replays the raw file.
"""
import os
from pathlib import Path

import pandas as pd

import kalshi_book as kb

ROOT = Path(os.environ.get("KACDATA_DIR", Path(__file__).resolve().parent.parent / "data" / "vendor" / "kacdata"))
DER = ROOT / "derived"


def _utc(when):
    t = pd.Timestamp(when)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


def contracts(include_old=False):
    """One row per FX contract.

    The recording picked up a few markets that had settled long before it began. They are
    left out unless include_old is True.

    settles        settlement time (UTC)
    kind, strike   read from the ticker: above, between (strike is the middle of the range) or tail
    strike_type, floor_strike, cap_strike   Kalshi's own definition of the contract
    result         yes or no; settle_value is the exchange rate it settled on
    volume         contracts traded over its life; days_recorded, book_changes from the order book files
    """
    c = pd.read_parquet(DER / "contracts.parquet")
    return c if include_old else c[~c.settled_before_recording].reset_index(drop=True)


def files():
    """One row per raw file, with the result of each integrity check."""
    return pd.read_parquet(DER / "files.parquet")


def events(pair=None, frequency=None):
    """One row per event (one ladder): series, pair, settlement time, number of contracts."""
    c = contracts()
    if pair:
        c = c[c.pair == pair]
    if frequency:
        c = c[c.frequency == frequency]
    return (c.groupby(["event_ticker", "series", "pair", "frequency"], as_index=False)
            .agg(settles=("settles", "max"), contracts=("market_ticker", "count"), recorded=("days_recorded", "sum"))
            .sort_values("settles").reset_index(drop=True))


def quotes(event_ticker):
    """Minute table for every contract of one event. Empty if nothing was recorded."""
    series = event_ticker.split("-")[0]
    f = DER / "quotes_1m" / series / f"{event_ticker}.parquet"
    return pd.read_parquet(f) if f.exists() else pd.DataFrame()


def ladder(event_ticker, when, max_age=None):
    """The top of every contract's book as known at `when`, one row per contract, by strike.

    `age` is how long the book had gone without any change. max_age (a pandas Timedelta or a
    string such as "6h") drops contracts whose last row is older than that.
    """
    when = _utc(when)
    q = quotes(event_ticker)
    if q.empty:
        return q
    q = q[q.minute + pd.Timedelta(minutes=1) <= when]
    last = q.sort_values("minute").groupby("market_ticker", as_index=False).tail(1).copy()
    last["age"] = when - (last.minute + pd.Timedelta(minutes=1))
    if max_age is not None:
        last = last[last.age <= pd.Timedelta(max_age)]
    c = contracts()
    c = c[[k for k in ("market_ticker", "kind", "strike", "label", "settles", "result", "settle_value") if k in c]]
    return last.merge(c, on="market_ticker").sort_values(["kind", "strike"]).reset_index(drop=True)


def l2_path(market_ticker, day):
    d = pd.Timestamp(day)
    return ROOT / "l2" / f"{d.year:04d}" / f"{d.month:02d}" / f"{d.day:02d}" / f"{market_ticker}.parquet"


def book(market_ticker, when):
    """The full book of one contract just before `when`, every price level. None if not recorded."""
    when = _utc(when)
    f = l2_path(market_ticker, when)
    if not f.exists():
        return None
    return kb.book_at(kb.read(f), when.tz_localize(None).to_pydatetime())
