#!/usr/bin/env python3
"""Fetch how every FX contract settled, from Kalshi's public market data.

    python scripts/kalshi_outcomes.py            every FX event in the catalog not yet fetched
    python scripts/kalshi_outcomes.py --refresh  fetch everything again

Writes data/vendor/kalshi/outcomes.parquet, one row per contract:
    result             yes or no (empty while a market is still open)
    settle_value       the exchange rate the contract settled on
    strike_type        greater, less or between, with floor_strike and cap_strike
    volume             contracts traded over the life of the market
    opens, closes, settled_at

Recent markets come from /markets and older ones from /historical/markets; Kalshi moves a
market to the historical endpoint some weeks after it settles. No key is needed.

Requests are spaced out (--pause seconds apart, one at a time) so the run never competes
with the live scanner for Kalshi's rate limit.
"""
import argparse, sys, time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import kac_build

API = "https://api.elections.kalshi.com/trade-api/v2"
OUT = ROOT / "data" / "vendor" / "kalshi" / "outcomes.parquet"


PAUSE = 0.5


def get(path, **q):
    for attempt in range(6):
        time.sleep(PAUSE)
        try:
            r = requests.get(API + path, params=q, timeout=30)
        except requests.RequestException:
            time.sleep(2 * 2 ** attempt)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(1.5 * 2 ** attempt)
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"no answer from Kalshi for {path}")


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def event(ticker, old):
    """Every market of one event, from whichever endpoint has it. `old`: try the historical endpoint first."""
    for path in (("/historical/markets", "/markets") if old else ("/markets", "/historical/markets")):
        rows, cursor = [], ""
        while True:
            j = get(path, event_ticker=ticker, limit=1000, **({"cursor": cursor} if cursor else {}))
            rows += j.get("markets", [])
            cursor = j.get("cursor") or ""
            if not cursor:
                break
        if rows:
            return [{"market_ticker": m["ticker"], "event_ticker": ticker, "status": m.get("status"), "result": m.get("result") or None,
                     "settle_value": num(m.get("expiration_value")), "strike_type": m.get("strike_type"),
                     "floor_strike": num(m.get("floor_strike")), "cap_strike": num(m.get("cap_strike")),
                     "volume": num(m.get("volume_fp")), "opens": m.get("open_time"), "closes": m.get("close_time"),
                     "settled_at": m.get("settlement_ts"), "source": path} for m in rows]
    return []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--pause", type=float, default=0.5, help="seconds between requests")
    a = ap.parse_args()
    global PAUSE
    PAUSE = a.pause
    c = kac_build.contracts()
    settles = c.groupby("event_ticker").settles.max()
    events = sorted(settles.index)
    cutoff = pd.Timestamp(get("/historical/cutoff")["market_settled_ts"])
    old = pd.read_parquet(OUT) if OUT.exists() and not a.refresh else pd.DataFrame()
    final = set() if old.empty else set(old[old.result.notna()].event_ticker)
    todo = [e for e in events if e not in final]                    # settled events never change again
    print(f"FX events {len(events)}, already settled on file {len(final)}, to fetch {len(todo)}", flush=True)
    rows = []
    for k, e in enumerate(todo, 1):
        rows += event(e, settles[e] < cutoff)
        if k % 100 == 0:
            print(f"  {k} of {len(todo)} events", flush=True)
    new = pd.DataFrame(rows)
    if len(new):
        for col in ("opens", "closes", "settled_at"):
            new[col] = pd.to_datetime(new[col], utc=True, errors="coerce", format="ISO8601")
        if not old.empty:
            old = old[~old.event_ticker.isin(set(new.event_ticker))]
        out = pd.concat([old, new], ignore_index=True).sort_values(["event_ticker", "floor_strike", "market_ticker"]).reset_index(drop=True)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(OUT, index=False)
    else:
        out = old
    if len(out):
        print(f"contracts {len(out)} in {out.event_ticker.nunique()} events: settled yes {int((out.result == 'yes').sum())}, "
              f"settled no {int((out.result == 'no').sum())}, not settled {int(out.result.isna().sum())}; "
              f"events Kalshi returned nothing for: {len(set(events) - set(out.event_ticker))}", flush=True)


if __name__ == "__main__":
    main()
