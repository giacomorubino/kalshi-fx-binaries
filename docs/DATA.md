# Data

What the project uses, where each piece comes from, and what is and is not in this repository.

## Sources

| Data | Source | In this repository |
|---|---|---|
| Fills, settlements and contract terms for the account's FX trades | Kalshi API (`scripts/export_history.py`) | Yes: `data/fills.csv`, `data/settlements.csv`, `data/markets.csv` |
| Order books recorded while trading in September 2026 | Kalshi API | Yes: `data/recorded_books.json`, replayed by `scripts/replay.py` |
| Live spot, forward points and implied volatility | LSEG Workspace (`src/lseg_feed.py`) | No: licensed |
| The same, minute by minute since September 2026 | LSEG Workspace (`scripts/lseg_history.py`) | No: licensed |
| Scanner output, order tickets and the order log | `scripts/fx_scan.py`, `scripts/fx_trade.py` | No: `data/scans/` holds LSEG values |
| Historical order books, trades and quotes for every FX contract | KacData (`scripts/kac_download.py`) | No: licensed |
| How every FX contract settled | Kalshi public market data (`scripts/kalshi_outcomes.py`) | No: kept with the store it completes |

Licensed data stays on the machine that downloaded it. `data/scans/` and `data/vendor/` are
git-ignored. The code that fetches, checks and reads the data is here, so the store can be
rebuilt by anyone with their own access.

## The historical store

Kalshi's API returns one-minute quotes, every trade and the result for a settled market, but
not the order book as it stood at a past moment. A backtest needs that: the size available at
a price decides how much of a signal could have been traded.

KacData recorded every Kalshi order book from 8 September 2026. The store holds every FX
contract from then to 25 December 2026:

| | |
|---|---|
| Contracts | 25,081, in 1,142 ladders across 39 series (27 currency pairs, daily and weekly) |
| Order book files | 52,948, one per contract per UTC day, 1.39 GB |
| Order book rows | 150 million snapshots and changes |
| Minute table | 10.4 million rows, 63 MB |

### Building it

```bash
python scripts/lseg_history.py                                      # LSEG spot and option quotes; needs Workspace running
python scripts/kac_download.py --types l2,trades,ticker,lifecycle   # raw files; resumable, needs KACDATA_API_KEY in .env
python scripts/kalshi_outcomes.py                                   # results and settlement values, no key needed
python scripts/kac_build.py                                         # check every file and build the tables below
python scripts/kac_build.py --verify 1500                           # compare the tables with a full replay
```

Each step only does what is new, so the same five commands bring the store up to date.

### Layout

```
data/vendor/
    kacdata/
        markets.parquet                              the vendor's catalog of recorded markets
        manifest.csv                                 one line per download request
        l2/<YYYY>/<MM>/<DD>/<market_ticker>.parquet       the book at the start of the day, then every change
        trades/<YYYY>/<MM>/<DD>/<market_ticker>.parquet   every trade, with price and which side took
        ticker/<YYYY>/<MM>/<DD>/<market_ticker>.parquet   best bid and offer, last price, volume, open interest
        lifecycle/<YYYY>/<MM>/<DD>/markets_lifecycle.parquet   status changes for all markets that day
        derived/
            contracts.parquet                        one row per contract
            files.parquet                            one row per order book file, with the result of each check
            quotes_1m/<series>/<event_ticker>.parquet     top of book for one ladder, minute by minute
            lifecycle.parquet                        created, opened, closed, determined, settled: FX only
    kalshi/
        outcomes.parquet                             result and settlement value per contract
    lseg/
        spot_1m/<CCY>.parquet                        spot, one row per minute, from 1 September 2026
        spot_1h/<CCY>.parquet                        spot, one row per hour, from 1 June 2026
        surface/<CCY>.parquet                        option and forward quotes, one row per change
```

`<CCY>` is the non-dollar side of the pair, as LSEG names it: `SEK` for USD/SEK, `EUR` for
EUR/USD.

### Tables

`contracts.parquet`, one row per contract:

| Column | Meaning |
|---|---|
| `market_ticker`, `event_ticker`, `series`, `pair` | Identity. An event is one ladder: one pair, one settlement time |
| `frequency` | `daily` or `weekly` |
| `kind`, `strike` | From the ticker: `above` a level, `between` two levels (strike is the middle), or `tail` |
| `strike_type`, `floor_strike`, `cap_strike` | Kalshi's own definition of the contract |
| `opens`, `settles` | Trading start and settlement time, UTC |
| `result`, `settle_value`, `settled_at` | `yes` or `no`, the exchange rate it settled on, and when |
| `volume` | Contracts traded over its life |
| `days_recorded`, `book_changes` | Coverage in the order book files |

`quotes_1m`, one row per contract per minute in which its book changed, showing the book at
the end of that minute:

| Column | Meaning |
|---|---|
| `minute`, `market_ticker` | Start of the minute, UTC |
| `yes_bid`, `yes_bid_size` | Best bid for YES and the contracts there. Buying NO costs `1 - yes_bid` |
| `yes_ask`, `yes_ask_size` | Best offer of YES and the contracts there |
| `*_size_2c`, `*_size_5c` | Contracts within 2c and 5c of the best price on that side |
| `changes` | Book changes in that minute |

A missing price means that side of the book was empty. Prices are dollars, sizes contracts.

`lseg/spot_1m`, one row per minute: `time` (start of the minute, UTC), `bid` and `ask` (the
last quote in the minute), `bid_high`, `bid_low`, `ask_high`, `ask_low`, and `updates`.

`lseg/surface`, one row per minute in which a quote changed: `time`, `item`, `bid`, `ask`.

| Item | Meaning |
|---|---|
| `vol_on`, `vol_1w`, `vol_1m` | At-the-money implied volatility for overnight, one week and one month, in percent |
| `rr_1w`, `bf_1w` | One-week 25-delta risk reversal and butterfly, in volatility points: the skew and curvature of the smile |
| `pts_1w`, `pts_on` | Forward points for one week and overnight, as quoted |

Not every item exists for every currency. Of the 27, as downloaded on 28 December 2026
(81 files, 92 MB):

| Item | Currencies with history |
|---|---|
| Spot every minute, around the clock | 21. BRL, CNY, IDR, INR, MYR and PHP only quote during their local sessions |
| One-week and one-month volatility, butterfly | all 27 |
| One-week risk reversal | 26 (not MYR) |
| Overnight volatility | 14: AUD, CAD, CHF, CNY, EUR, GBP, JPY, MXN, NOK, NZD, PLN, SEK, SGD, TRY |
| Two-week volatility | 6: BRL, CAD, CNY, EUR, JPY, TRY |
| Forward points | 26 (not BRL) |

The live scanner reads overnight and two-week volatility where they exist. A replay has to
rebuild them where they do not, and the currencies that do have them are the test of any
rebuilding method.

**Check against settlement.** For each settled ladder, the LSEG mid in the settlement minute
was compared with the rate Kalshi settled on (which comes from a different feed, Pyth). In
basis points, hundredths of a percent:

| Currencies | Ladders matched | Typical gap | 95% within |
|---|---|---|---|
| EUR, JPY, CAD, GBP, AUD, CHF, MXN | 587 of 590 | 0.4 to 1.8 | 3.4 to 7.7 |
| NZD, NOK | 150 of 151 | 2.9 to 4.3 | 17 to 22 |
| SEK, PLN, CZK, HUF, ZAR, TRY, SGD, HKD, CNH, KRW, THB, TWD | 181 of 181 | 0.1 to 1.5 | 0.4 to 22 |
| BRL | 70 of 74 | 3.9 | 24 |
| CNY, PHP | 18 of 32 | 0.7 to 2.0 | 1.2 to 4.9 |
| INR, IDR, MYR | 3 of 104 | no LSEG quote within 45 minutes of settlement | |

Gaps this small confirm that the two stores share a clock. The last two rows are a real hole:
for those currencies the composite LSEG quote is asleep when Kalshi settles at 5pm New York,
so a replay cannot price them near settlement from this data.

### Reading it

```python
import kac_store as ks

ks.contracts()                                   # every contract, with result and settlement value
ks.events(pair="USDSEK", frequency="weekly")     # one row per ladder
ks.quotes("KXUSDSEKAW-26SEP25")                  # minute table for a whole ladder
ks.ladder("KXUSDSEKAW-26SEP25", "2026-09-22 22:56")        # the ladder as it stood at one moment
ks.book("KXUSDSEKAW-26SEP25-9.8070", "2026-09-22 22:56:39")  # every price level of one contract

import kalshi_book as kb
kb.offers(book, "yes")       # [(price, size), ...] cheapest first
kb.fill(book, "yes", 20)     # contracts, average price and worst price for a $20 order
```

`ladder()` uses only minutes that had fully finished by the time asked for, so a backtest
built on it cannot see ahead. `book()` replays the raw file for the exact book at an exact
second.

The LSEG side is read the same way, through functions that mirror the live feed's:

```python
import lseg_store as ls

ls.quotes_at("SEK", "2026-09-22 22:56")      # spot, forward points and vols as the scanner would have seen them
ls.level_at("SEK", settle_time, asof=now)    # spot at a past moment, as known at a later one
ls.recent_range("SEK", "2026-09-22 22:56")   # lowest bid and highest offer over the last 15 minutes
ls.history_stats("SEK", "2026-09-22")        # hour-of-day variance shape and realised daily vol, from the 90 days before
```

`quotes_at()` returns the same dictionary as the live `lseg_feed.quotes()`, so a replay can
run the scanner's pricing code unchanged. A minute bar only becomes visible once its minute
has ended.

A Kalshi book holds bids only. An offer to sell YES at p is a bid for NO at 1 - p, so the
price to buy YES is 1 minus the best NO bid.

### Checks

`scripts/kac_build.py` runs these on every order book file and records the result in
`files.parquet`. On the store above, all 52,948 files pass all of them.

| Check | Result |
|---|---|
| Readable, with the expected columns | 52,948 of 52,948 |
| Starts with a full snapshot of the book | 52,948 of 52,948 |
| Best YES bid and best NO bid never add to more than $1 | no file fails |
| No change takes a price level below zero | no file fails |
| Replaying the day's changes reproduces the vendor's end-of-day book | 52,948 of 52,948 |

Further checks tie the store to things outside it:

- **Against the minute table.** 1,333 randomly chosen minute rows were compared with an
  independent full replay of the raw file (`--verify`): no differences.
- **Against real fills.** For each of the 14 orders on this account that took a resting quote
  in September 2026, the rebuilt book showed at least the filled size at the filled price
  immediately beforehand, and a removal of exactly that size at that price within three
  seconds.

- **Results against settlement values.** For all 22,661 settled "above" contracts the result
  equals whether the settlement value is above the strike, and for all 1,924 settled "between"
  contracts whether it lies in the range.
- **Results against a second source.** The result Kalshi's API gives equals the one in the
  vendor's status files for all 24,921 settled contracts.

Known gaps:

- The catalog lists 53,278 contract-days on which a market was open. 330 of them (0.6%) have
  no order book file.
- 160 contracts dated 25 December 2026 had no result on Kalshi when the store was built.
- The recording also picked up 226 listings that had settled long before it began (2023
  markets Kalshi still broadcast). They are flagged `settled_before_recording` and left out by
  `kac_store.contracts()`.

`tests/test_kalshi_book.py`, `tests/test_kac_build.py` and `tests/test_lseg_store.py` check
the replay, the build and the LSEG reader on hand-built data, without any licensed data.
