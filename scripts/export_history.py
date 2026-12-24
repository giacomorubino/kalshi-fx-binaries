#!/usr/bin/env python3
"""Export the account's full fill and settlement history to data/*.csv.

Idempotent: re-running refreshes the CSVs from the API. These CSVs are the
source of truth for pnl.py, so the P&L is always reconciled against the
exchange's own records rather than hand-maintained notes.

    python scripts/export_history.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from kalshi_client import Kalshi  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"

FILL_COLS = ["created_time", "ticker", "outcome_side", "count_fp",
             "yes_price_dollars", "no_price_dollars", "is_taker",
             "fee_cost", "order_id", "trade_id"]

SETTLE_COLS = ["settled_time", "ticker", "market_result", "yes_count_fp",
               "no_count_fp", "revenue", "fee_cost",
               "yes_total_cost_dollars", "no_total_cost_dollars"]

MARKET_COLS = ["ticker", "series_ticker", "yes_sub_title", "close_time", "status"]


def dump(rows, cols, path):
    DATA.mkdir(exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"  wrote {len(rows):>3} rows -> {path.relative_to(path.parent.parent)}")


def main():
    k = Kalshi(trading=True)

    fills = sorted(k.fills()["fills"], key=lambda x: x["created_time"])
    if not fills:
        # Kalshi now serves anything older than its cutoff from /trade-api/v2/historical/*.
        # An empty reply here means "moved", not "no history": never overwrite the CSVs with it.
        raise SystemExit("Kalshi returned no fills from the live endpoint (history has moved to "
                         "/historical/). CSVs left untouched.")
    dump(fills, FILL_COLS, DATA / "fills.csv")

    settles = k.call("GET", "/trade-api/v2/portfolio/settlements")[1]["settlements"]
    settles = sorted(settles, key=lambda x: (x["settled_time"], x["ticker"]))
    dump(settles, SETTLE_COLS, DATA / "settlements.csv")

    # Store the exchange's own label for every ticker we have touched.
    # Ticker strike conventions differ by product -- a range bucket's ticker
    # names its CENTRE (B1.137 is 1.13600-1.13799) and a rates threshold sits
    # one tick below its stated strike (T5.17 is "5.18% or above") -- so the
    # subtitle is the only reliable label. Settled markets still return one.
    tickers = sorted({r["ticker"] for r in fills} | {r["ticker"] for r in settles})
    markets = []
    for t in tickers:
        sc, d = k.call("GET", f"/trade-api/v2/markets/{t}")
        if sc == 200 and isinstance(d, dict) and d.get("market"):
            markets.append(d["market"])
        else:
            print(f"  WARNING: no market record for {t} (http {sc})")
    dump(markets, MARKET_COLS, DATA / "markets.csv")

    bal = k.balance()
    print(f"  cash ${bal['balance_dollars']}  "
          f"portfolio_value ${bal['portfolio_value'] / 100:.2f}")


if __name__ == "__main__":
    main()
