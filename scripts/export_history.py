#!/usr/bin/env python3
"""Export this project's fill and settlement history to data/*.csv.

Kalshi serves recent records from its live endpoints and moves older ones to
/historical/*. This script reads both and MERGES them into the existing CSVs:
a re-run can add rows but can never lose one. The CSVs are the source of truth
for pnl.py, so the P&L is reconciled against the exchange's own records.

Scope: FX and Treasury-yield contracts traded since PROJECT_START. The account
has unrelated earlier history that does not belong in this repository.

Kalshi has no historical settlements endpoint. Where a position's settlement
record is no longer served, its row is rebuilt from the fills and the market's
final result and marked source=reconstructed. That assumes positions are bought
and held to settlement, which is how this project trades.

    python scripts/export_history.py
"""
import csv
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from kalshi_client import Kalshi  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
V2 = "/trade-api/v2"
PROJECT_START = "2026-09-21"
IN_SCOPE = re.compile(r"KX(USD[A-Z]{3}|[A-Z]{3}USD|UST\d+)[A-Z]*")

FILL_COLS = ["created_time", "ticker", "outcome_side", "count_fp",
             "yes_price_dollars", "no_price_dollars", "is_taker",
             "fee_cost", "order_id", "trade_id"]

SETTLE_COLS = ["settled_time", "ticker", "market_result", "yes_count_fp",
               "no_count_fp", "revenue", "fee_cost",
               "yes_total_cost_dollars", "no_total_cost_dollars", "source"]

MARKET_COLS = ["ticker", "series_ticker", "yes_sub_title", "close_time", "status"]


def in_scope(ticker, when=""):
    return bool(IN_SCOPE.fullmatch(ticker.split("-")[0])) and (not when or when[:10] >= PROJECT_START)


def get(k, path):
    for i in range(6):
        sc, r = k.call("GET", V2 + path)
        if sc != 429:
            break
        time.sleep(0.6 * 2 ** i)
    return sc, r


def pages(k, path, key):
    out, cur = [], ""
    for _ in range(200):
        sc, r = get(k, f"{path}?limit=200" + (f"&cursor={cur}" if cur else ""))
        if sc != 200 or not isinstance(r, dict):
            raise SystemExit(f"Kalshi {path} answered HTTP {sc}. CSVs left untouched.")
        out += r.get(key) or []
        cur = r.get("cursor")
        if not cur or not r.get(key):
            break
    return out


def load(name):
    path = DATA / name
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def dump(rows, cols, path):
    DATA.mkdir(exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"  wrote {len(rows):>3} rows -> {path.relative_to(path.parent.parent)}")


def main():
    k = Kalshi(trading=False)                      # reading history needs no trading key

    # ---- fills: what is on file, plus anything new from the live and historical endpoints
    fills = load("fills.csv")
    seen = {(f["trade_id"], f["order_id"], f["ticker"]) for f in fills}
    on_file = len(fills)
    for f in pages(k, "/portfolio/fills", "fills") + pages(k, "/historical/fills", "fills"):
        t = f.get("ticker") or f.get("market_ticker") or ""
        key = (str(f.get("trade_id")), str(f.get("order_id")), t)
        if in_scope(t, f.get("created_time", "")) and key not in seen:
            seen.add(key)
            fills.append(dict(f, ticker=t))
    if not fills:
        raise SystemExit("No fills on file and none from Kalshi. CSVs left untouched.")
    fills.sort(key=lambda x: x["created_time"])
    print(f"  fills: {on_file} on file, {len(fills) - on_file} new")

    # ---- settlements: records on file, plus live ones
    settles = [dict(s, source=s.get("source") or "api") for s in load("settlements.csv")]
    have = {s["ticker"] for s in settles}
    for s in pages(k, "/portfolio/settlements", "settlements"):
        if in_scope(s["ticker"], s.get("settled_time", "")) and s["ticker"] not in have:
            have.add(s["ticker"])
            settles.append(dict(s, source="api"))

    # ---- the exchange's own label and result for every ticker touched.
    # Ticker strike conventions differ by product -- a range bucket's ticker
    # names its CENTRE (B1.137 is 1.13600-1.13799) and a rates threshold sits
    # one tick below its stated strike (T5.17 is "5.18% or above") -- so the
    # subtitle is the only reliable label. Settled markets move to /historical.
    on_file_markets = {m["ticker"]: m for m in load("markets.csv")}
    markets, record = [], {}
    for t in sorted({f["ticker"] for f in fills} | have):
        for path in (f"/markets/{t}", f"/historical/markets/{t}"):
            sc, d = get(k, path)
            if sc == 200 and isinstance(d, dict) and d.get("market"):
                record[t] = d["market"]
                break
        if t in record:
            markets.append(record[t])
        elif t in on_file_markets:
            markets.append(on_file_markets[t])
        else:
            print(f"  WARNING: no market record for {t}")

    # ---- settlement rows Kalshi no longer serves: rebuild from fills + final result
    held = defaultdict(lambda: {"yes": 0.0, "no": 0.0, "yes_cost": 0.0, "no_cost": 0.0, "fee": 0.0})
    for f in fills:
        side, n, h = f["outcome_side"].lower(), float(f["count_fp"]), held[f["ticker"]]
        h[side] += n
        h[side + "_cost"] += n * float(f[side + "_price_dollars"])
        h["fee"] += float(f["fee_cost"])
    rebuilt = 0
    for t, h in sorted(held.items()):
        m = record.get(t) or {}
        if t in have or m.get("result") not in ("yes", "no"):
            continue
        rebuilt += 1
        settles.append({
            "settled_time": m.get("settlement_ts") or m.get("expiration_time") or m.get("close_time") or "",
            "ticker": t, "market_result": m["result"],
            "yes_count_fp": f"{h['yes']:.2f}", "no_count_fp": f"{h['no']:.2f}",
            "revenue": int(round(100 * h[m["result"]])), "fee_cost": f"{h['fee']:.6f}",
            "yes_total_cost_dollars": f"{h['yes_cost']:.6f}", "no_total_cost_dollars": f"{h['no_cost']:.6f}",
            "source": "reconstructed"})
    settles.sort(key=lambda x: (x["settled_time"], x["ticker"]))
    print(f"  settlements: {len(settles) - rebuilt} from Kalshi, {rebuilt} rebuilt from fills and results")

    dump(fills, FILL_COLS, DATA / "fills.csv")
    dump(settles, SETTLE_COLS, DATA / "settlements.csv")
    dump(markets, MARKET_COLS, DATA / "markets.csv")

    sc, bal = get(k, "/portfolio/balance")
    if sc == 200:
        print(f"  cash ${bal['balance_dollars']}  open positions ${bal.get('portfolio_value_dollars', '0')}")


if __name__ == "__main__":
    main()
