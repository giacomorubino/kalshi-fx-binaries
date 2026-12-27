#!/usr/bin/env python3
"""Download recorded Kalshi FX market data from KacData into data/vendor/kacdata/.

Kalshi's own API serves quotes, trades and results for settled markets but not past
order books. KacData recorded every book change from 8 September 2026.

    python scripts/kac_download.py --dry-run                      count what a run would fetch
    python scripts/kac_download.py                                every FX order book file
    python scripts/kac_download.py --types l2,trades,ticker,lifecycle
    python scripts/kac_download.py --date 2026-09-22 --series KXUSDSEKAW,KXUSDBRLAW
    python scripts/kac_download.py --list picks.csv               only the date,ticker rows in a file

File types (one file per market per UTC day, except lifecycle):
    l2          the order book at the start of the day, then every change in order
    trades      every trade, with price and which side took
    ticker      best bid and offer, last price, volume and open interest as they changed
    lifecycle   one file per day for all markets: status changes, determination, settlement

Layout:  data/vendor/kacdata/<type>/<YYYY>/<MM>/<DD>/<market_ticker>.parquet
         data/vendor/kacdata/markets.parquet     KacData's catalog of recorded markets
         data/vendor/kacdata/manifest.csv        one line per request made

The run is resumable: files already on disk, and days KacData has no file for, are skipped.
Each download uses the account's quota, so --max is a hard budget.

The files are licensed for the account holder's own research and may not be redistributed,
so data/vendor/ is git-ignored. Needs KACDATA_API_KEY in .env.
"""
import argparse, csv, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "vendor" / "kacdata"
API = "https://api.kacdata.com/v1/kalshi"
FX = re.compile(r"KX(USD[A-Z]{3}|(?:EUR|GBP|AUD|NZD)USD)(AD|AW|W)?")
MANIFEST = OUT / "manifest.csv"
DAILY = {"lifecycle": "markets_lifecycle"}               # types with one file per day, not per market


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


def target(kind, day, ticker):
    return OUT / kind / day.replace("-", "/") / f"{ticker}.parquet"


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
    jobs = set()
    for tk, a, b in zip(c.market_ticker, c.record_start, c.record_end):
        day, last = max(a.date(), d0), min(b.date(), d1)
        while day <= last:
            for t in types:
                jobs.add((t, day.isoformat(), DAILY.get(t, tk)))
            day += timedelta(days=1)
    return sorted(jobs, key=lambda j: (j[0] != "l2", j[1], j[2], j[0]))        # order books first


def fetch(session, job, stop):
    kind, day, tk = job
    if stop.is_set():
        return job, None, 0, ""
    url = f"{API}/{kind}/{day.replace('-', '/')}/{tk}.parquet"
    for attempt in range(6):
        try:
            r = session.get(url, timeout=180)
        except requests.RequestException as e:
            status, body = 0, str(e)[:120]
            time.sleep(2 * 2 ** attempt)
            continue
        status, body = r.status_code, ""
        if status not in (429, 500, 502, 503, 504):
            break
        time.sleep(2 * 2 ** attempt)
    if status == 200:
        f = target(kind, day, tk)
        f.parent.mkdir(parents=True, exist_ok=True)
        part = f.with_suffix(".part")
        part.write_bytes(r.content)                       # never leave a half-written file behind
        part.replace(f)
        return job, 200, len(r.content), ""
    if status not in (0, 404):
        body = r.text[:200]
    return job, status, 0, body


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--types", default="l2", help="comma list of l2, trades, ticker, lifecycle")
    ap.add_argument("--series", default="", help="comma list of Kalshi series tickers; default all FX")
    ap.add_argument("--events", default="", help="comma list of event tickers, e.g. KXUSDSEKAW-26SEP25")
    ap.add_argument("--date", help="a single UTC day, YYYY-MM-DD")
    ap.add_argument("--from", dest="d0", default="2026-09-08")
    ap.add_argument("--to", dest="d1", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--list", help="CSV with date,ticker columns; fetch exactly these files")
    ap.add_argument("--max", type=int, default=0, help="stop after about this many successful downloads")
    ap.add_argument("--workers", type=int, default=8, help="parallel downloads")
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
    todo = [j for j in jobs if done.get(j) != "404" and not target(*j).exists()]
    print(f"FX markets in catalog: {len(c)}. Files in scope: {len(jobs)}, already handled: {len(jobs) - len(todo)}, to fetch: {len(todo)}", flush=True)
    if a.dry_run or not todo:
        return
    key, got, nbytes, missing, failed, t0 = api_key(), 0, 0, 0, 0, time.time()
    stop, new = threading.Event(), not MANIFEST.exists()
    session = requests.Session()
    session.headers["api_key"] = key
    session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=a.workers, pool_maxsize=a.workers))
    with MANIFEST.open("a", newline="", encoding="utf-8") as h, ThreadPoolExecutor(a.workers) as pool:
        w = csv.writer(h)
        if new:
            w.writerow(["requested_utc", "type", "date", "ticker", "status", "bytes"])
        for fut in as_completed([pool.submit(fetch, session, j, stop) for j in todo]):
            (kind, day, tk), status, size, body = fut.result()
            if status is None:                            # skipped after a stop
                continue
            w.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), kind, day, tk, status, size])
            if status == 200:
                got, nbytes = got + 1, nbytes + size
                if a.max and got >= a.max:
                    stop.set()
            elif status == 404:
                missing += 1
            elif status in (401, 402, 403):               # bad key, plan limit or quota: stop, do not hammer
                if not stop.is_set():
                    print(f"stopped: HTTP {status} on {kind} {day} {tk}: {body.replace(key, '<key>')}", flush=True)
                stop.set()
            else:
                failed += 1
            if (got + missing + failed) % 2000 == 0:
                h.flush()
                print(f"  {got + missing + failed} of {len(todo)} done, {nbytes / 1e6:.0f} MB, {(got + missing + failed) / (time.time() - t0):.0f} files/s", flush=True)
    print(f"downloaded {got} files, {nbytes / 1e6:.1f} MB; {missing} days had no file; {failed} failed and will be retried on the next run. "
          f"Stored under {OUT.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
