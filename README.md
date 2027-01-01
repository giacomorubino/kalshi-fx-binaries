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

FX contracts, as of 1 January 2027.

| | |
|---|---|
| **Return on capital deployed** | **+31.9%** |
| **Realised P&L** | **+$73.25** on $229.92 deployed |
| Positions settled | 42: 19 win / 23 loss (45% hit rate) |
| Fees paid | $7.82 (3.4% of capital deployed) |
| Open positions | none |

Regenerate with `python scripts/pnl.py`. Position-level detail is in
[`PNL.md`](PNL.md); every order, including the ones that never filled, is in
[`TRADE_LOG.md`](TRADE_LOG.md).

## Performance

Forty-two settled positions cannot show an edge, so the scanner was replayed against history: every Kalshi
FX order book from September to December 2026, bought from a data vendor, with LSEG spot and option quotes
minute by minute. The replay runs the live scanner's own code every quarter of an hour and fills its orders
against the recorded order book a minute later, at the size shown and with fees as charged.

| The test in numbers | |
|---|---:|
| Settlement days | 75 (37 backtest, 38 out-of-sample) |
| Weeks | 16 |
| Currency pairs | 12 |
| Ladders (one pair at one settlement time) | 901 |
| Scans priced (one ladder at one quarter-hour) | 98,695 |
| Contract prices evaluated | 2,218,136 |
| Order book changes in the recorded history | 150 million |
| Orders sent, and filled | 9,203 and 4,614 |

After fees, at a fixed $20 per contract and side.

| | Backtest | Out-of-sample (OOS) |
|---|---:|---:|
| Period | 8 Sep - 29 Oct 2026 | 1 Nov - 25 Dec 2026 |
| Settlement days | 37 | 38 |
| Ladders | 430 | 471 |
| Contract prices evaluated | 1,039,059 | 1,179,077 |
| Orders sent | 7,651 | 1,552 |
| Fills | 3,995 | 619 |
| Contracts bought | 102,959 | 19,441 |
| Dollars paid, fees included | $37,096 | $8,388 |
| Fees | $1,110 | $223 |
| **Profit** | **+$9,086** | **+$1,555** |
| **Return on dollars paid** | **+24.5%** | **+18.5%** |
| Profit per settlement day | +$245.56 | +$40.93 |
| Profit per day, 95% lower bound | +$107.02 | -$0.78 |
| **Sharpe ratio** | **6.78** | **3.33** |
| Sharpe, 95% range | 4.79 to 9.49 | -1.34 to 6.78 |
| Deflated Sharpe: chance the true Sharpe is above zero | 100% | 88% |
| **Maximum drawdown** | **-$148** | **-$262** |
| Profit factor | 1.71 | 1.63 |
| Win rate, fills | 58.9% | 71.9% |
| Settlement days up and down | 26 and 11 | 20 and 15 |
| Weeks up | 8 of 8 | 4 of 8 |
| Best day's share of profit | 25% | 73% |
| Edge realised over edge expected | 0.85 | 0.79 |
| Profit on offers a real trader also took | +$2,878 on $18,480 | -$29 on $3,127 |
| $100 account at live sizing ends at | $770 | $227 |
| t-statistic | 2.60 | 1.29 |
| **p-value** | **< 0.001** | **0.055** |

The p-value tests whether average profit per settlement day is above zero (one-sided bootstrap of whole days). The level set in advance was 0.05. The scanner was built on the backtest weeks, so those figures are flattering. The OOS data was opened once, with the rules locked. The Sharpe ratio is on profit per settlement day, annualised over 252 days; the deflated version allows for the ten versions of the scanner that were run. The profit factor is dollars won over dollars lost, by fill.

![Cumulative profit of the replay by settlement day over the backtest and out-of-sample periods, with drawdowns below](docs/img/pnl_curve.png)

### Compared with a coin flip

Each of 10,000 coin-flip traders makes the scanner's trades at the same moments, in the same contracts and sizes, but picks Yes or No by the toss of a coin and pays whatever that side was offered at. That leaves the timing and the choice of contract and takes away the model's choice of side. A second benchmark needs no model at all: buy every favourite, a contract offered at 60c to 95c.

| Profit per dollar paid, after fees | Backtest | Out-of-sample |
|---|---:|---:|
| Scanner | +24.5% | +18.5% |
| Average coin flip | -8.2% | -8.5% |
| Best of 10,000 coin flips | -1.6% | +7.7% |
| **Coin flips beaten** | **100.00%** | **100.00%** |
| p-value | < 0.0001 | < 0.0001 |
| Buying the favourites | -25.0% | -17.0% |
| Scanner ahead of the favourites, points | 49.5 (41.0 to 58.3) | 35.6 (16.5 to 53.0) |

![Distribution of 10,000 coin-flip traders with the scanner and the favourites marked, for the backtest and out-of-sample periods](docs/img/coin_flip.png)

### Monte Carlo

Each of 10,000 runs per period redraws that period's settlement days at random, with replacement, and adds them up. A run can miss the best day or draw it twice, so the spread shows how much of the result rests on a few days.

| One period, simulated | Backtest edge | OOS edge |
|---|---:|---:|
| **Runs ending in profit** | **100.0%** | **94.2%** |
| Median run | +$8,836 | +$1,420 |
| Average run | +$9,121 | +$1,550 |
| 5th to 95th percentile | +$3,876 to +$15,228 | -$46 to +$3,782 |
| Runs behind at some point | 37% | 70% |

![Monte Carlo of replay profit over one period, for the backtest edge and the out-of-sample edge](docs/img/monte_carlo.png)

### Week by week

![Profit and dollars paid by settlement week over the backtest and out-of-sample periods](docs/img/weekly.png)

### How it was tested

- The tests, their order and their pass marks were written down and committed before any result existed ([`docs/TEST_PLAN.md`](docs/TEST_PLAN.md)). Later changes are dated amendments that say what was known when they were made.
- The scanner was frozen first (git tag `backtest-v1`). The replay runs that code, not a copy of it, and at each moment sees only what was known then.
- The fill simulator reproduces 15 of 15 real fills to the cent.
- The history is split in two. The scanner was built on the backtest weeks. The OOS weeks stayed sealed until every test for them was fixed in writing ([`docs/HOLDOUT_PROTOCOL.md`](docs/HOLDOUT_PROTOCOL.md)) and were then opened once.
- Every run is logged, including the tests that failed and a run that was thrown away ([`docs/BACKTEST_RESULTS.md`](docs/BACKTEST_RESULTS.md)).
- `scripts/readme_stats.py` and `scripts/readme_plots.py` rebuild every number and chart in this section.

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
| `scripts/readme_stats.py`, `scripts/readme_plots.py`, `results/`, `docs/img/` | The numbers and charts of the Performance section above, and the derived daily results they are drawn from |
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
