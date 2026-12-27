#!/usr/bin/env python3
"""Download recorded Kalshi FX order books from KacData into data/vendor/kacdata/.

Kalshi's own API serves quotes, trades and results for settled markets but not past
order books. KacData recorded every book change from 8 September 2026. One file holds
one market for one UTC day.

    python scripts/kac_download.py --dry-run                      count what a run would fetch
    python scripts/kac_download.py --date 2026-09-22 --series KXUSDSEKAW,KXUSDBRLAW
    python scripts/kac_download.py --from 2026-09-08 --to 2026-12-01 --max 500
    python scripts/kac_download.py --types l2,trades,ticker       everything, all FX series
    python scripts/kac_download.py --list picks.csv               only the date,ticker rows in a file

Layout:  data/vendor/kacdata/<type>/<YYYY>/<MM>/<DD>/<market_ticker>.parquet
         data/vendor/kacdata/markets.parquet     KacData's catalog of recorded markets
         data/vendor/kacdata/manifest.csv        one line per request made

The run is resumable: files already on disk, and days KacData has no file for, are skipped.
Each successful download uses one unit of the account's quota, so --max is a hard budget.

The files are licensed for the account holder's own research and may not be redistributed,
so data/vendor/ is git-ignored. Needs KACDATA_API_KEY in .env.
"""
import argparse, csv, re, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "vendor" / "kacdata"
API = "https://api.kacdata.com/v1/kalshi"
FX = re.compile(r"KX(USD[A-Z]{3}|(?:EUR|GBP|AUD|NZD)USD)(AD|AW|W)?")
MANIFEST = OUT / "manifest.csv"


def api_key():
    m = re.search(r"^KACDATA_API_KEY=(\S+)", (ROOT / ".env").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("KACDATA_API_KEY missing from .env")
    return m.group(1)


def catalog(refresh=False):
    """KacData's free list of every market it recorded, restricted to FX."""
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / "markets.parquet"
    if refresh or not f.exists() or time.time() - f.stat().st_mtime > 86400:
        r = requests.get(f"{API}/markets.parquet", timeout=300)
        r.raise_for_status()
        f.write_bytes(r.content)
    c = pd.read_parquet(f, columns=["event_ticker", "market_ticker", "record_start", "record_end", "series"])
    return c[c.series.map(lambda s: bool(FX.fullmatch(str(s))))].reset_index(drop=True)


def seen():
    """(type, date, ticker) -> last status, from earlier runs."""
    if not MANIFEST.exists():
        return {}
    with MANIFEST.open(newline="", encoding="utf-8") as h:
        return {(r["type"], r["date"], r["ticker"]): r["status"] for r in csv.DictReader(h)}


def plan(c, types, series, d0, d1, events):
    """Every (type, date, ticker) the catalog says may exist inside the filters."""
    if series:
        c = c[c.series.isin(series)]
    if events:
        c = c[c.event_ticker.isin(events)]
    jobs = []
    for tk, a, b in zip(c.market_ticker, c.record_start, c.record_end):
        day, last = max(a.date(), d0), min(b.date(), d1)
        while day <= last:
            jobs += [(t, day.isoformat(), tk) for t in types]
            day += timedelta(days=1)
    return sorted(set(jobs), key=lambda j: (j[1], j[2], j[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--types", default="l2", help="comma list of l2, trades, ticker")
    ap.add_argument("--series", default="", help="comma list of Kalshi series tickers; default all FX")
    ap.add_argument("--events", default="", help="comma list of event tickers, e.g. KXUSDSEKAW-26SEP25")
    ap.add_argument("--date", help="a single UTC day, YYYY-MM-DD")
    ap.add_argument("--from", dest="d0", default="2026-09-08")
    ap.add_argument("--to", dest="d1", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--list", help="CSV with date,ticker columns; fetch exactly these files")
    ap.add_argument("--max", type=int, default=0, help="stop after this many successful downloads")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-catalog", action="store_true")
    a = ap.parse_args()
    d0 = datetime.fromisoformat(a.date or a.d0).date()
    d1 = datetime.fromisoformat(a.date or a.d1).date()
    types = [t for t in a.types.split(",") if t]
    c = catalog(a.refresh_catalog)
    if a.list:
        with open(a.list, newline="", encoding="utf-8") as h:
            jobs = sorted({(t, r["date"], r["ticker"]) for r in csv.DictReader(h) for t in types}, key=lambda j: (j[1], j[2], j[0]))
    else:
        jobs = plan(c, types, [s for s in a.series.split(",") if s], d0, d1, [e for e in a.events.split(",") if e])
    done = seen()
    todo = [j for j in jobs if not (OUT / j[0] / j[1].replace("-", "/") / f"{j[2]}.parquet").exists()
            and done.get(j) != "404"]
    print(f"FX markets in catalog: {len(c)}. Files in scope: {len(jobs)}, already handled: {len(jobs) - len(todo)}, to fetch: {len(todo)}")
    if a.dry_run or not todo:
        return
    key, got, nbytes, missing = api_key(), 0, 0, 0
    new = not MANIFEST.exists()
    with MANIFEST.open("a", newline="", encoding="utf-8") as h, requests.Session() as s:
        w = csv.writer(h)
        if new:
            w.writerow(["requested_utc", "type", "date", "ticker", "status", "bytes"])
        s.headers["api_key"] = key
        for kind, day, tk in todo:
            if a.max and got >= a.max:
                print(f"stopped at the --max budget of {a.max}")
                break
            for attempt in range(4):
                r = s.get(f"{API}/{kind}/{day.replace('-', '/')}/{tk}.parquet", timeout=120)
                if r.status_code not in (429, 500, 502, 503):
                    break
                time.sleep(2 * 2 ** attempt)
            w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), kind, day, tk, r.status_code, len(r.content) if r.ok else 0])
            h.flush()
            if r.status_code == 200:
                f = OUT / kind / day.replace("-", "/") / f"{tk}.parquet"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(r.content)
                got, nbytes = got + 1, nbytes + len(r.content)
            elif r.status_code == 404:
                missing += 1
            else:                                         # plan limit, bad key, quota: stop, do not hammer
                print(f"stopped: HTTP {r.status_code} on {kind} {day} {tk}: {r.text[:200].replace(key, '<key>')}")
                break
            time.sleep(0.05)
    print(f"downloaded {got} files, {nbytes / 1e6:.1f} MB; {missing} days had no file. Stored under {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
