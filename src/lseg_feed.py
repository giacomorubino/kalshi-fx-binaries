"""LSEG Workspace feed: spot, forward points, vol surface and hourly history.
Needs the Workspace desktop app open and logged in on this machine."""
import json, math, os, re, warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

warnings.filterwarnings("ignore")
import lseg.data as ld
import pandas as pd

from fx_pricer import market_hours, quote_ok

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "scans" / "cache"
ET = ZoneInfo("America/New_York")
# forward points -> price units (default 1e4)
PIP = {"JPY": 1e2, "HUF": 1e2, "THB": 1e2, "INR": 1e2, "KRW": 1e2, "CZK": 1e3,
       "MXN": 1.0, "TWD": 1.0, "PHP": 1.0, "IDR": 1.0}


def app_key():
    if os.environ.get("LSEG_APP_KEY"):
        return os.environ["LSEG_APP_KEY"]
    m = re.search(r"^LSEG_APP_KEY=(\S+)", (ROOT / ".env").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("LSEG_APP_KEY missing from .env")
    return m.group(1)


def connect():
    s = ld.session.desktop.Definition(app_key=app_key()).get_session()
    s.open()
    if "Opened" not in str(s.open_state):
        raise RuntimeError("LSEG session did not open: is Workspace running and logged in?")
    ld.session.set_default(s)
    return s


def _num(x):
    try:
        return None if pd.isna(x) else float(x)
    except (TypeError, ValueError):
        return None


def quotes(ccys):
    """{ccy: {spot_bid, spot_ask, spot_age_s, pts_week, vol:{ON,SW,2W}, rr, bf}}"""
    suf = ["", "SW", "ONO", "SWO", "2WO", "SWRR", "SWBF"]
    rics = [f"{c}{x}=" for c in ccys for x in suf]
    df = pd.concat([ld.get_data(rics[i:i + 90], ["CF_BID", "CF_ASK", "CF_DATE", "CF_TIME"])
                    for i in range(0, len(rics), 90)]).set_index("Instrument")
    now, out = datetime.now(timezone.utc), {}

    def mid(ric, max_days=4):
        r = df.loc[ric]
        b, a = _num(r.CF_BID), _num(r.CF_ASK)
        if b is None or a is None or pd.isna(r.CF_DATE):
            return None
        if (now.date() - pd.Timestamp(r.CF_DATE).date()).days > max_days:
            return None
        return (a + b) / 2

    def vol(ric):
        """Mid of a volatility quote, or None if it is too old or too wide to price from."""
        r = df.loc[ric]
        b, a = _num(r.CF_BID), _num(r.CF_ASK)
        try:
            at = datetime.fromisoformat(f"{str(r.CF_DATE)[:10]}T{r.CF_TIME}+00:00")
        except (ValueError, TypeError):
            return None
        return (a + b) / 2 if quote_ok(b, a, market_hours(at, now)) else None

    for c in ccys:
        r = df.loc[f"{c}="]
        b, a = _num(r.CF_BID), _num(r.CF_ASK)
        if not b or not a:
            continue
        try:
            ts = datetime.fromisoformat(f"{str(r.CF_DATE)[:10]}T{r.CF_TIME}+00:00")
            age = max(0.0, (now - ts).total_seconds())
        except ValueError:
            age = 9e9
        vols = {t: vol(f"{c}{t}O=") for t in ("ON", "SW", "2W")}
        pts = mid(f"{c}SW=")
        out[c] = dict(spot_bid=b, spot_ask=a, spot_age_s=age,
                      pts_week=(pts or 0.0) / PIP.get(c, 1e4),
                      vol={k: v / 100 for k, v in vols.items() if v and v > 0},
                      rr=(mid(f"{c}SWRR=") or 0) / 100, bf=(mid(f"{c}SWBF=") or 0) / 100)
    return out


def history_stats(c):
    """Hour-of-day variance shape and realised daily vol, 90 days. Cached per day."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{c}_{datetime.now(timezone.utc):%Y%m%d}.json"
    if f.exists():
        return json.loads(f.read_text())
    end = datetime.now(timezone.utc).date()
    h = ld.get_history(f"{c}=", fields=["BID", "ASK"], interval="1h",
                       start=str(end - timedelta(days=90)), end=str(end))
    m = ((h["BID"].astype(float) + h["ASK"].astype(float)) / 2).dropna()
    m.index = pd.DatetimeIndex(m.index).tz_localize("UTC").tz_convert(ET)
    r = m.map(math.log).diff()
    gap = m.index.to_series().diff().dt.total_seconds()
    r = r[(gap <= 3700)].dropna()
    r = r.clip(-5 * r.std(), 5 * r.std())
    v = (r ** 2).groupby(r.index.hour).mean().reindex(range(24))
    v = v.fillna(v.mean())
    d = m[m.index.hour == 16]                       # last hourly mid of each FX session
    dr = d.map(math.log).diff().dropna()
    out = dict(profile=list((v / v.mean()).astype(float)),
               realised_day=float(math.sqrt((dr ** 2).mean())), n=int(len(dr)))
    f.write_text(json.dumps(out))
    return out

def recent_range(c, minutes=15):
    """(lowest bid, highest ask) over the last few one-minute bars, or None."""
    w = datetime.now(timezone.utc)
    try:
        h = ld.get_history(f"{c}=", fields=["BID", "ASK"], interval="1min",
                           start=(w - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S"),
                           end=(w + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S")).dropna()
        return (float(h["BID"].min()), float(h["ASK"].max())) if len(h) else None
    except Exception:
        return None


def level_at(c, when):
    """(bid, ask) of the last one-minute bar at or before `when` (aware datetime), or None."""
    w = when.astimezone(timezone.utc)
    try:
        h = ld.get_history(f"{c}=", fields=["BID", "ASK"], interval="1min",
                           start=(w - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%S"),
                           end=(w + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return None
    if h is None or h.empty:
        return None
    h = h.dropna()
    h.index = pd.DatetimeIndex(h.index).tz_localize("UTC")
    h = h[h.index <= w]
    if h.empty:
        return None
    return float(h["BID"].iloc[-1]), float(h["ASK"].iloc[-1])
