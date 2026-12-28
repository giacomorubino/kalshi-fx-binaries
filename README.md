# Kalshi FX Binaries

Trading FX binary options on [Kalshi](https://kalshi.com), a CFTC-regulated US
event-contract exchange, against the fair value implied by the interbank FX
options market.

Kalshi's FX contracts are binary options on exchange rates — a contract paying
$1 if, say, USD/SEK is above 9.807 at 5pm ET on Friday. The same probability is
priced, continuously and in enormous size, by the interbank FX options market.
The two markets should agree. They don't, and the disagreement is systematic
enough to trade.

The idea came from factor rotation models. The factor that caught my eye was SMB
(small minus big, the size factor): small and micro-cap companies are
structurally mispriced because liquidity constraints and thin analyst coverage
mean they are traded less, which leaves opportunity to make money at smaller
size. My portfolio isn't large, so I wanted to see how much I could make per week
from the mispricings in the smaller, less covered finance contracts on prediction
markets. FX is one of the more unglamorous contract types there. It doesn't give
the high of 'BTC Up-Down' or even the S&P dailies, so I expected the illiquidity
to leave some opportunity for practice algorithms and small strategies, for my
own training and some humble money on the side.

More technically, this is market segmentation. The interbank options market is
big dealers with fancy volatility surfaces and good pricing. Kalshi's FX ladders
are a small number of retail participants who are often misinformed, and whose
orders often don't update as spot moves. Normally the big boys would arbitrage
the gap away, but event contracts sit far outside any fund's mandate and
compliance, and the capacity is far too small to be worth their while.

So I take the option-implied probability as fair value and trade Kalshi contracts
where their price deviates from it by more than the round-trip cost. The strategy
isn't directional. I don't particularly care where these pairs go. I just care
that the interbank surface is a better estimate of the distribution than a retail
limit chucked on with a "whatever" mentality. The full reasoning is in
[`THESIS.md`](THESIS.md).

The repository holds the live system and its record: the pricer, a scanner that
runs every 15 minutes, the order handling, and every fill and settlement,
reconciled against the exchange's own records through its API.

## Results

FX contracts, as of 27 December 2026.

| | |
|---|---|
| **Return on capital deployed** | **+82.3%** |
| **Realised P&L** | **+$86.27** on $104.82 deployed |
| Positions settled | 14: 6 win / 8 loss (43% hit rate) |
| Fees paid | $3.90 (3.7% of capital deployed) |
| Open positions | none |

Regenerate with `python scripts/pnl.py`. Position-level detail is in
[`PNL.md`](PNL.md); every order, including the ones that never filled, is in
[`TRADE_LOG.md`](TRADE_LOG.md).

## Backtest

Fourteen settled positions cannot prove an edge. So the scanner was tested against history:
every Kalshi FX order book since September 2026 (150 million book changes, bought from a data
vendor) and LSEG spot and option quotes minute by minute.

**How it was kept honest**

- The tests, their order and their pass marks were written down and committed before any
  result existed ([`docs/TEST_PLAN.md`](docs/TEST_PLAN.md)). Later changes are dated
  amendments that say what was known when they were made.
- The scanner was frozen first (git tag `backtest-v1`). The replay runs that code, not a copy
  of it, and at each moment sees only what was known then.
- Orders are filled against the recorded book a minute after the scan, displayed size only,
  with fees as charged. The fill simulator reproduces 15 of 15 real fills to the cent.
- The history is split in two: the development half (8 September to 29 October) and the
  holdout (1 November to 25 December), which stayed sealed and was then opened once.
  Everything below is the development half unless it says holdout.
- Every run is logged, including the tests that failed and a run that was thrown away.

**Results on the development period and the holdout**

| Test | Question | Result |
|---|---|---|
| 1B | Is the model a better forecaster than Kalshi's price? | **Pass**, by a small margin against quotes someone could trade on |
| 2 | Would the scanner have made money? | **+$9,086 on $37,096 paid (+24.5%)** at a fixed $20 a contract: 3,995 fills, 26 settlement days up and 11 down |
| 2, holdout | Did it also make money on weeks the code never saw? | **+$1,555 on $8,388 paid (+18.5%)** at a fixed $20 a contract: 619 fills |

**Benchmarks: would anyone have made this?** Each is run under the same conditions as the
scanner.

- *Buy the favourites* (every contract offered at 60c to 95c, no model): lost 25%, or 12.5%
  using only tight quotes. The profit is not the usual underpricing of likely outcomes.
- *Same trades, side chosen by a coin*: lost 8% on average. The scanner beat all 1,000 coins,
  so the model is choosing the right side, not just finding loose quotes.
- *Placebos*: fed day-old data, or another currency pair's moves, the model loses to Kalshi's
  own price. Its advantage comes from the information.

**Fluke checks: is it luck?**

- *Resampling settlement days* 5,000 times: 95% of the resampled averages stay above +$107 a
  day, against +$246 in the real record. Whole days are drawn, never single trades, because
  trades settling on one day share one market move.
- *Sign-flip*: turning each day's profit into a loss at random matches the real record in at
  most 2 of 5,000 tries.
- *Days shuffled*: settling each day's trades on another day's market moves leaves the profit
  where it was. It comes from a standing difference between Kalshi's prices and the model's,
  not from catching particular moves.
- *Ten versions fixed in advance* (different volatility inputs, minimum edges, order delays):
  all ten made money, and an order arriving five minutes late keeps 91% of the profit. The
  result is reported with the standard corrections for trying several versions (deflated
  Sharpe ratio, probability of backtest overfitting).
- *Real traders*: across the 38,079 trades actually recorded in these ladders, buyers of
  contracts priced 10c to 50c made 14% to 15% and buyers of contracts at 70c to 90c lost 7%.
  The mispricing the scanner trades shows up in other people's results too.

**Limits.** These are the weeks the code was built on. Weekly ladders carry most of the
profit, the opportunity shrank through October, and the replay buys more than could really be
bought in the thinnest pairs. Whether it holds is what the holdout is for. The full
account, including how far to trust each number, is in
[`docs/BACKTEST_RESULTS.md`](docs/BACKTEST_RESULTS.md).

## How it works

1. **Fair value.** Each contract is priced as a digital option off the LSEG
   volatility surface (overnight, 1-week and 2-week at-the-money volatility,
   risk reversal and butterfly). The digital is taken as the slope of call
   prices across strikes, so the skew is included. The pricer averages 1.4c
   from eight Bloomberg OVML reference prices.
2. **Settlement.** Contracts settle on the Pyth price feed. The scanner reads
   that feed's opening hours, so a contract observed while the feed is shut is
   priced to the feed's last print.
3. **Worst case.** An edge has to survive alternative volatility inputs, no
   skew, both ends of a spot-level band and, where a market maker is quoting
   the ladder, the maker's own curve, after fees and a 2c allowance for pricer
   error.
4. **Stale orders.** Quotes left behind when spot moves are also found without
   the model: a quote unchanged while spot ran through it, a quote out of line
   with a tightly quoted neighbouring strike, or two legs that together cost
   less than the $1 they must pay.
5. **Sizing.** Quarter Kelly on the worst-case edge, capped per trade, per pair
   and settlement, per settlement time, and by what the order book holds.
6. **Execution.** Orders are immediate-or-cancel, so nothing is left resting.
   Automatic sending fails closed: it stops if cash or positions cannot be
   read, or if a fill does not show up as the expected position.

The full design, its rules and its known gaps are in
[`docs/SCANNER.md`](docs/SCANNER.md).

## Repository layout

| Path | Contents |
|---|---|
| [`THESIS.md`](THESIS.md) | Why the mispricing exists, the pricing method, and what has been demonstrated so far |
| [`docs/SCANNER.md`](docs/SCANNER.md) | The automated scanner: pipeline, signal tiers, sizing and order rules |
| [`STRATEGY.md`](STRATEGY.md) | Execution framework from the manual phase: structures, order rules, marking |
| [`PNL.md`](PNL.md) | Position-level and cycle-level realised P&L |
| [`TRADE_LOG.md`](TRADE_LOG.md) | Chronological log of every order: filled, partial and cancelled |
| [`docs/LESSONS.md`](docs/LESSONS.md) | Post-mortem of the first cycle: what worked, what cost money, what changed |
| [`docs/API_NOTES.md`](docs/API_NOTES.md) | Kalshi API notes: authentication, the YES-centric order model, order book semantics |
| [`docs/TEST_PLAN.md`](docs/TEST_PLAN.md) | How the strategy will be tested against history: the tests, their order, the data split and the pass marks, committed before any result |
| [`docs/BACKTEST_RESULTS.md`](docs/BACKTEST_RESULTS.md) | Every test run so far and its result, failures included |
| [`docs/HOLDOUT_PROTOCOL.md`](docs/HOLDOUT_PROTOCOL.md), [`docs/HOLDOUT_MANIFEST.json`](docs/HOLDOUT_MANIFEST.json) | How the second half of the history is opened once: what is frozen, the verdict rule, the rehearsal on invented outcomes, the review; and the hashes of every input and output |
| [`docs/DATA.md`](docs/DATA.md) | Data sources, and the historical store: every FX order book since September 2026, its tables and integrity checks |
| `src/fx_pricer.py`, `src/lseg_feed.py` | Pricer (digital off the smile, variance clock, settlement-feed hours, Kelly) and the LSEG feed |
| `scripts/fx_scan.py`, `scripts/fx_trade.py` | Scanner and order handling |
| `scripts/export_history.py`, `scripts/pnl.py` | History export and P&L reconciliation |
| `scripts/arb.py`, `scripts/replay.py`, `scripts/snapshot.py` | Riskless-arbitrage scan, offline replay of recorded order books, position marking at executable bids |
| `src/fair_value.py`, `scripts/scan.py` | The September pricer and manual scanner, kept as the record of what was used then |
| `scripts/kac_download.py`, `scripts/kalshi_outcomes.py`, `scripts/kac_build.py` | Historical store: download every recorded FX order book, fetch how each contract settled, check every file and build the analysis tables |
| `src/bt_feed.py`, `src/bt_fill.py`, `src/bt_stats.py`, `src/bt_books.py`, `scripts/bt_phase0.py`, `scripts/bt_inputs.py`, `scripts/bt_phase1.py`, `scripts/bt_phase2.py`, `scripts/bt_holdout.py` | Backtest: the live scanner's own code run at any past moment from the stores, a fill simulator against recorded order books, and scoring with day-level resampling and overfitting corrections |
| `scripts/lseg_history.py`, `src/lseg_store.py` | LSEG spot and option quotes, minute by minute, and a reader that returns them as the scanner would have seen them at any past moment |
| `src/kac_store.py`, `src/kalshi_book.py` | Reading the store: a ladder or a full book at any past moment, and the fill an order of a given size would have got |
| `src/kalshi_client.py` | RSA-PSS authenticated API client |
| `tests/` | Pricer checks against Bloomberg reference prices; sizing, tier, feed-hours, order-rule, order book replay and store-build checks |
| `data/` | Fills, settlements and recorded order books |

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env                 # Kalshi key IDs and key paths, LSEG app key

python tests/test_fx_pricer.py       # pricer against Bloomberg OVML reference prices
python tests/test_fx_system.py       # sizing, tiers, feed hours, order rules
python tests/test_kalshi_book.py     # order book replay
python tests/test_kac_build.py       # historical store build
python tests/test_lseg_store.py      # LSEG history reader
python tests/test_bt_stats.py        # backtest scoring, bootstrap and fill simulator
python tests/test_bt_books.py        # fast order book lookup against the slow replay
python tests/test_bt_fast.py         # the replay's quicker pricing function, equal bit for bit
python tests/test_bt_phase2.py       # trading replay: scan times, account, settlement
python scripts/fx_scan.py            # one pass: signals and order tickets, sends nothing
python scripts/fx_scan.py --score    # model against Kalshi prices on settled contracts
python scripts/replay.py             # staleness detectors on recorded order books
python scripts/export_history.py     # fills and settlements from the Kalshi API
python scripts/pnl.py                # the results table above
```

The scanner needs LSEG Workspace running on the same machine. No credentials or
licensed market data are committed: `.env`, key files and `data/scans/` are
ignored, and a read-only key is used for everything except order entry.

## Licence

MIT. See [`LICENSE`](LICENSE).
