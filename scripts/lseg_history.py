#!/usr/bin/env python3
"""Download the LSEG history the backtest needs into data/vendor/lseg/.

    python scripts/lseg_history.py                 everything not yet on disk, up to now
    python scripts/lseg_history.py --ccys EUR,SEK  only these currencies
    python scripts/lseg_history.py --check         summarise what is on disk, fetch nothing

Needs LSEG Workspace running and logged in on this machine, and LSEG_APP_KEY in .env.

For each of the 27 currencies Kalshi lists against the dollar it stores:

    spot_1m/<CCY>.parquet    spot, one row per minute       time, bid, ask, bid_high, bid_low, ask_high, ask_low, updates
    spot_1h/<CCY>.parquet    spot, one row per hour, from June (the scanner's 90-day statistics need the run-up)
    surface/<CCY>.parquet    option and forward quotes, one row per minute in which a quote changed
                             time, item, bid, ask   with item one of:
                               vol_on vol_1w vol_2w vol_1m   at-the-money implied volatility, in percent
                               rr_1w bf_1w                   one-week 25-delta risk reversal and butterfly, in vol points
                               pts_1w pts_on                 forward points, as quoted

Times are UTC and mark the START of each bar; bid and ask are the last quote in the bar.
A run only fetches what is newer than the files on disk, so re-running tops the store up.

Requests go one at a time with a pause between them, and stop around each quarter hour so
they never compete with the live scanner for the same LSEG session. The data is licensed,
so data/vendor/ is git-ignored.
"""
import argparse, sys, time, warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

warnings.filterwarnings("ignore")
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "vendor" / "lseg"
START_1M = "2026-09-01"            # Kalshi order books start 8 September; a week of run-up
START_1H = "2026-06-01"            # 90 days before that, for hour-of-day and realised-vol statistics
CCYS = ["AUD", "EUR", "GBP", "NZD", "BRL", "CAD", "CHF", "CNH", "CNY", "CZK", "HKD", "HUF", "IDR", "INR", "JPY",
        "KRW", "MXN", "MYR", "NOK", "PHP", "PLN", "SEK", "SGD", "THB", "TRY", "TWD", "ZAR"]
ITEMS = {"vol_on": "ONO", "vol_1w": "SWO", "vol_2w": "2WO", "vol_1m": "1MO",
         "rr_1w": "SWRR", "bf_1w": "SWBF", "pts_1w": "SW", "pts_on": "ON"}
SPOT_COLS = {"BID": "bid", "ASK": "ask", "BID_HIGH_1": "bid_high", "BID_LOW_1": "bid_low",
             "ASK_HIGH_1": "ask_high", "ASK_LOW_1": "ask_low", "BID_NUMMOV": "updates"}


def polite(pause):
    """Wait between requests, and sit out the minutes around each quarter hour when the scanner runs."""
    time.sleep(pause)
    while True:
        now = datetime.now()
        m = now.minute % 15
        if m in (0, 1) or (m == 14 and now.second >= 30):
            time.sleep(5)
        else:
            return


def fetch(ld, ric, fields, interval, start, end, pause):
    """One history request -> DataFrame indexed by UTC time, or an empty frame."""
    for attempt in range(4):
        polite(pause)
        try:
            h = ld.get_history(universe=ric, fields=fields, interval=interval, start=start, end=end)
            break
        except Exception as e:
            msg = str(e)
            if "No data" in msg or "not found" in msg.lower() or "invalid" in msg.lower():
                return pd.DataFrame()
            time.sleep(5 * 2 ** attempt)
    else:
        print(f"    gave up on {ric} {interval} {start}", flush=True)
        return pd.DataFrame()
    if h is None or h.empty:
        return pd.DataFrame()
    h = h.apply(pd.to_numeric, errors="coerce")
    h.index = pd.DatetimeIndex(h.index).tz_localize("UTC")
    h.index.name = "time"
    return h


def months(start, end):
    """[(start, end), ...] one calendar month at a time."""
    out, a = [], pd.Timestamp(start)
    while a < end:
        b = min((a + pd.offsets.MonthBegin(1)).normalize(), end)
        out.append((a, b))
        a = b
    return out


def merge(path, new, keys):
    """Add new rows to a parquet file, newest copy of a row wins. Returns the row count."""
    if path.exists():
        new = pd.concat([pd.read_parquet(path), new], ignore_index=True)
    new = new.drop_duplicates(keys, keep="last").sort_values(keys).reset_index(drop=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    new.to_parquet(part, index=False)
    part.replace(path)
    return len(new)


def resume(path, default, item=None):
    """Where to start: a day before the last row on disk, or the default start."""
    if not path.exists():
        return pd.Timestamp(default)
    d = pd.read_parquet(path, columns=["time"] + (["item"] if item else []))
    if item:
        d = d[d.item == item]
    return pd.Timestamp(default) if d.empty else (d.time.max().tz_localize(None) - pd.Timedelta(days=1))


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def spot(ld, c, end, pause):
    f1, fh = OUT / "spot_1m" / f"{c}.parquet", OUT / "spot_1h" / f"{c}.parquet"
    parts = []
    for a, b in months(resume(f1, START_1M), end):
        h = fetch(ld, f"{c}=", list(SPOT_COLS), "1min", iso(a), iso(b), pause)
        if len(h):
            parts.append(h.rename(columns=SPOT_COLS).reindex(columns=list(SPOT_COLS.values())).dropna(subset=["bid", "ask"], how="all").reset_index())
    n1 = merge(f1, pd.concat(parts, ignore_index=True), ["time"]) if parts else (len(pd.read_parquet(f1)) if f1.exists() else 0)
    h = fetch(ld, f"{c}=", ["BID", "ASK"], "1h", iso(resume(fh, START_1H)), iso(end), pause)
    nh = merge(fh, h.rename(columns=SPOT_COLS).dropna(how="all").reset_index(), ["time"]) if len(h) else (len(pd.read_parquet(fh)) if fh.exists() else 0)
    return n1, nh


def surface(ld, c, end, pause):
    f, parts, got = OUT / "surface" / f"{c}.parquet", [], {}
    for item, suffix in ITEMS.items():
        h = fetch(ld, f"{c}{suffix}=", ["BID", "ASK"], "1min", iso(resume(f, START_1M, item)), iso(end), pause)
        got[item] = len(h)
        if len(h):
            h = h.rename(columns=SPOT_COLS).dropna(how="all").reset_index()
            h.insert(1, "item", item)
            parts.append(h[["time", "item", "bid", "ask"]])
    n = merge(f, pd.concat(parts, ignore_index=True), ["item", "time"]) if parts else (len(pd.read_parquet(f)) if f.exists() else 0)
    return n, got


def check():
    """What is on disk: rows, date range and gaps, per currency."""
    rows = []
    for c in CCYS:
        r = {"ccy": c}
        f = OUT / "spot_1m" / f"{c}.parquet"
        if f.exists():
            d = pd.read_parquet(f)
            wk = d[d.time.dt.dayofweek < 5]
            gap = wk.time.diff().dt.total_seconds().div(60)
            r.update(spot_rows=len(d), spot_from=d.time.min().strftime("%d %b"), spot_to=d.time.max().strftime("%d %b %H:%M"),
                     bid_above_ask=int((d.bid > d.ask).sum()), gaps_over_1h=int((gap > 60).sum()))
        f = OUT / "spot_1h" / f"{c}.parquet"
        if f.exists():
            d = pd.read_parquet(f)
            r.update(hourly_rows=len(d), hourly_from=d.time.min().strftime("%d %b"))
        f = OUT / "surface" / f"{c}.parquet"
        if f.exists():
            d = pd.read_parquet(f)
            n = d.groupby("item").size()
            r.update({k: int(n.get(k, 0)) for k in ITEMS})
            r["surface_from"] = d.time.min().strftime("%d %b")
        rows.append(r)
    t = pd.DataFrame(rows).fillna(0)
    pd.set_option("display.width", 260); pd.set_option("display.max_columns", 40)
    print(t.to_string(index=False))
    files = [x for x in OUT.rglob("*.parquet")]
    print(f"{len(files)} files, {sum(x.stat().st_size for x in files) / 1e6:.0f} MB under {OUT.relative_to(ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ccys", default="", help="comma list; default all 27")
    ap.add_argument("--pause", type=float, default=0.5, help="seconds between requests")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.check:
        return check()
    sys.path.insert(0, str(ROOT / "src"))
    import lseg_feed
    import lseg.data as ld
    lseg_feed.connect()
    end = pd.Timestamp(datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0))
    for c in [x for x in a.ccys.split(",") if x] or CCYS:
        t = time.time()
        n1, nh = spot(ld, c, end, a.pause)
        n, got = surface(ld, c, end, a.pause)
        missing = [k for k, v in got.items() if v == 0]
        print(f"{c}: spot {n1:,} minutes, {nh:,} hours; surface {n:,} rows" + (f"; nothing new for {missing}" if missing else "") + f" ({time.time() - t:.0f}s)", flush=True)
    check()


if __name__ == "__main__":
    main()
