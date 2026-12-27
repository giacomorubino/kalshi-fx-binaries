# Data

What the project uses, where each piece comes from, and what is and is not in this repository.

## Sources

| Data | Source | In this repository |
|---|---|---|
| Fills, settlements and contract terms for the account's FX trades | Kalshi API (`scripts/export_history.py`) | Yes: `data/fills.csv`, `data/settlements.csv`, `data/markets.csv` |
| Order books recorded while trading in September 2026 | Kalshi API | Yes: `data/recorded_books.json`, replayed by `scripts/replay.py` |
| Spot, forward points and implied volatility | LSEG Workspace (`src/lseg_feed.py`) | No: licensed |
| Scanner output, order tickets and the order log | `scripts/fx_scan.py`, `scripts/fx_trade.py` | No: `data/scans/` holds LSEG values |
| Historical order books for every FX contract | KacData (`scripts/kac_download.py`) | No: licensed |

Licensed data stays on the machine that downloaded it. `data/scans/` and `data/vendor/` are
git-ignored, and the code that fetches and reads them is here so the data can be rebuilt by
anyone with their own access.

## Historical order books

Kalshi's API returns one-minute quotes, every trade and the result for a settled market, but
not the order book as it stood at a past moment. A backtest needs that: the size available at
a price decides how much of a signal could have been traded.

KacData recorded every Kalshi order book from 8 September 2026. Its catalog lists 25,307 FX
contracts in 40 series up to 25 December 2026. One file holds one contract for one UTC day:
the book at the start of the day, then every change in order.

```
data/vendor/kacdata/
    markets.parquet                          KacData's catalog of recorded markets
    manifest.csv                             one line per download request
    l2/<YYYY>/<MM>/<DD>/<market_ticker>.parquet
```

```bash
python scripts/kac_download.py --dry-run                 # count the files a run would fetch
python scripts/kac_download.py --date 2026-09-22 --series KXUSDSEKAW
python scripts/kac_download.py --from 2026-09-08 --max 500
```

The downloader is resumable and takes a hard budget (`--max`), because each file uses one
unit of the account's download quota. It needs `KACDATA_API_KEY` in `.env`.

### Reading a file

`src/kalshi_book.py` replays a file into the book at any moment:

```python
import kalshi_book as kb
from datetime import datetime

rows = kb.read("data/vendor/kacdata/l2/2026/09/22/KXUSDBRLAW-26SEP25-5.0910.parquet")
book = kb.book_at(rows, datetime(2026, 9, 22, 23, 19, 46))
kb.offers(book, "no")        # [(price, size), ...] cheapest first
kb.fill(book, "no", 20)      # contracts, average price and worst price for a $20 order
```

A Kalshi book holds bids only. An offer to sell YES at p is a bid for NO at 1 - p, so the
price to buy YES is 1 minus the best NO bid.

### Check against real fills

The recording was checked against this account's own trades. For each of the 14 orders that
took a resting quote in September 2026, the rebuilt book showed at least the filled size at
the filled price immediately beforehand, and a removal of exactly that size at that price
within three seconds. `tests/test_kalshi_book.py` checks the replay logic on a hand-built
recording.
