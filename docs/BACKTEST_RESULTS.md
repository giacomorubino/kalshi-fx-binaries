# Backtest results

Results of the tests set out in [`TEST_PLAN.md`](TEST_PLAN.md), in the order they were run.
Every run is listed, including the ones that failed.

## Run log

| # | Date (UTC) | Code | Check | Data | Result |
|---|---|---|---|---|---|
| 1 | 28 Dec 2026 08:19 | `backtest-v1` + harness | 0.3 fill simulator against real fills | 15 taker fills, 22 Sep to 24 Dec | **Pass**: 15 of 15 |
| 2 | 28 Dec 2026 08:20 | `backtest-v1` + harness | 0.2 replay against the live log | 1,307 logged rows, 24 and 25 Dec | **Fail**: 89.3% within 1c, pass mark 95% |
| 3 | 28 Dec 2026 08:22 | `backtest-v1` + harness | 0.2 diagnostic, spot taken from the live log | same rows | 100% within 1c (not the pass-mark test) |
| 4 | 28 Dec 2026 08:23 | `backtest-v1` + harness | 0.2 repeated unchanged, with more diagnostics | same rows | **Fail**: 89.3%, as run 2 |
| 5 | 28 Dec 2026 09:17 | same | 0.2 with spot from LSEG tick history at the logged second | same rows | **Fail**: 91.3% within 1c |
| 6 | 28 Dec 2026 09:22 | same | Where does the logged spot come from? | 109 ladder-moments | The logged spot is an LSEG tick quote on 75 of the 75 with ticks, typically 7 seconds before the row's time stamp |
| 7 | 28 Dec 2026 09:24 | same | Input checks 0.1, 0.4 to 0.8 | all | Stopped by a code error before any output |
| 8 | 28 Dec 2026 09:25 | same | Input checks 0.1, 0.4 to 0.8 | 8 Sep to 25 Dec | See below. Settlement gap measured against the wrong minute |
| 9 | 28 Dec 2026 09:28 | same | Input checks, settlement gap measured against the last quote before settlement | 8 Sep to 25 Dec | See below |
| 10 | 28 Dec 2026 09:37 | `backtest-v1` + phase 1 code | 1A, 1B, 1C | development: 393 ladders settling 8 Sep to 29 Oct | **1A fail**: 0.576, pass mark 0.8 to 1.25. **1B pass** as pre-registered: -0.0286, interval -0.0407 to -0.0171 |
| 11 | 28 Dec 2026 09:46 | same, with tables added after run 10 (amendment 4) | 1A to 1C repeated; quotes split by width, calibration under each volatility forecast | same | Pre-registered numbers unchanged. 1B with quotes no wider than 20c: -0.0116 (-0.0207 to -0.0019); 10c: -0.0090 (-0.0180 to +0.0004) |
| 12 | 28 Dec 2026 09:47 | same | 1D placebo build, LSEG as it stood 24 hours earlier | same | 385 of 393 ladders priced |
| 13 | 28 Dec 2026 09:53 | same | 1D placebo build, each pair given another pair's moves, six hours before only | same | 389 of 393 ladders priced |
| 14 | 28 Dec 2026 09:54 | same | 1D placebo scores | same | Both lose to Kalshi's price: +0.0677 and +0.1543 |

Before run 10 the phase 1 build was tried on seven ladders to check that the code ran; nothing was scored from it.

Phase 1 has been run on the development period only. No phase 2 or phase 3 test has been run and
the holdout has not been opened.

## Phase 0.3: the fill simulator against real fills

`python scripts/bt_phase0.py fills`

Each of the account's taker fills that falls inside the order book store was replayed at its
real time, as an immediate-or-cancel order at the price paid.

| | |
|---|---|
| Taker fills in the store's period | 15 (14 in September, 1 on 24 December) |
| Filled size and price reproduced | 15 of 15 |
| Fee reproduced to a hundredth of a cent | 15 of 15 |

The plan expected 27 fills. Five September fills were resting orders, which this simulator
does not model, and the fills from 27 December onwards are later than the store's last day
(25 December). They can be checked once the store is topped up.

One assumption was wrong and is corrected: Kalshi does not round the fee up to a cent. It
charges 7% x price x (1 - price) per contract to a hundredth of a cent (52 contracts at 14c
cost $0.4383).

## Phase 0.2: the replay against the live scanner's log

`python scripts/bt_phase0.py parity`

The live scanner logged 1,307 priced contracts on 24 and 25 December, before the quote filter
existed, so the replay ran with the filter off. Each ladder was re-priced at the logged
second from the stores, through the scanner's own `price_ladder`.

| | |
|---|---|
| Rows reproduced | 1,307 of 1,307 |
| **Fair value within 1c** | **89.3%** (pass mark 95%) |
| Fair value within 2c | 92.7% |
| Largest gap | 47.5c |
| Best bid and offer identical | 99.5% |
| Forecast spread, typical gap | 0.3% of its value |
| Spot, typical gap | 0.00 basis points; 5% of rows over 3.1 |

**It fails the pass mark as written.**

Why: every row that misses does so because the replay's spot differs from the spot the live
scanner saw. The store holds the last quote of each minute; the live scanner read the quote
at the second it ran, up to a minute or so later. Where the two spots agree (577 of the 976
contracts not yet decided) the fair value is within 1c on every row. Run 3 confirms it from
the other side: with the logged spot put in place of the store's, all 1,307 rows are within
1c and the largest gap is 0.5c.

The sample makes this bite harder than usual. These were Christmas Eve ladders a few hours
from settlement, with a forecast spread of 4 to 14 basis points, so a spot gap of one basis
point moves a near-the-money fair value by several cents. USD/NOK, USD/MXN and USD/JPY account
for most of the misses.

What it does and does not show:

- The replay runs the same pricing as the live system. Volatility, the clock, the settlement
  feed's hours, the contract list and the order books are all reproduced.
- The replay cannot reproduce the live scanner's spot to the second, because the history is
  per minute. In the replay proper, scans fall exactly on a minute boundary, so the spot used
  is the last quote before the scan and no later one exists to disagree with it. The cost is
  that the replay's spot is at most a minute stale where the live system's is a few seconds
  stale.
- The pass mark tested both things at once. It should have separated them.

### What the live scanner actually reads (runs 5 and 6)

Run 5 repeated the check with spot taken from LSEG's tick history, the last quote at or before
the logged second. It still fails: 91.3%. Run 6 found out why. The live scanner fetches every
currency's quote once, at the start of a pass, and then prices the ladders one after another,
stamping each row as it goes. So the spot behind a row is older than the row's time stamp by
however long the pass had been running. For all 75 ladder-moments that have tick data, the
logged spot is exactly a quote in LSEG's tick history, typically 7 seconds before the stamp
(half of them 3 to 12 seconds, the longest 204).

So the original check could not have been passed even with perfect data: the time stamp it
keys on is not the time of the quote.

### Outcome

The original pass mark stands as failed (runs 2, 4 and 5). It is replaced by amendment 1 in
`TEST_PLAN.md`, written after these results were known and labelled as such there:

| Check | Result |
|---|---|
| 0.2a Same calculation: given the same spot, fair value within 1c on 99% of rows | 100% of 1,307, largest gap 0.5c (run 3) |
| 0.2b Same data: the logged spot is a quote in LSEG's own tick history shortly before the stamp | 75 of 75 ladder-moments with tick data (run 6) |

What remains is a limit on precision, not a difference in method: a quote taken a few seconds
apart moved the fair value by more than 1c on about one row in ten in this sample. Phase 2
therefore reports its results separately for contracts that are this sensitive to timing, and
adds a run with spot one minute older (amendment 3).

## Phase 0, the input checks

`python scripts/bt_inputs.py`. None of these uses a contract's result. Development period 8
September to 29 October; holdout 1 November to 25 December.

### 0.1 Quote quality

Share of open-market hours on which the quality filter refuses a volatility quote.

| Quote | Refused |
|---|---|
| Overnight | SGD 60%, CNY 42%, PLN 27%, EUR 11%, NOK 9%, CAD 7%, SEK 6%, GBP 5%, JPY 3%, CHF 2%, NZD 2%, MXN 1%, AUD and TRY under 1% |
| One-week | HKD 55%, CNY 4%, TWD 2%, KRW 1%, MXN under 1%, the other 22 never |

Nearly every refusal is for width (the bid-to-offer gap exceeds the midpoint), not age. When
an overnight quote is refused the scanner prices from the one-week quote, which 0.4 measures.
USD/HKD cannot be priced at all on more than half of hours.

### 0.4 Overnight volatility rebuilt

For the 14 currencies with a real overnight quote, the quote was hidden and rebuilt. Errors in
volatility points, median across currencies; the quotes themselves are about 8.

| Method | Development: bias | typical error | 90% within | Holdout: bias | typical error |
|---|---|---|---|---|---|
| Business-time (what the scanner does when it has no overnight quote) | -0.02 | 0.96 | 3.0 | -0.22 | 0.93 |
| Cross-section (the ratio seen in other currencies at that moment) | -0.01 | 0.45 | 1.2 | +0.04 | 0.37 |
| Realised blend | -0.73 | 1.41 | 3.5 | -0.80 | 1.28 |
| One-week quote used flat | -1.14 | 1.56 | 3.4 | -1.52 | 1.81 |

Half the quote's own bid-to-offer gap is about 1.7, so the pass mark (typical error at most
half the gap) is met by the first two on both periods. Overnight volatility runs at a median
1.20 times one-week volatility; the scanner's clock predicts 1.22.

The scanner's built-in treatment is unbiased and off by about 12% of the level on a typical
hour. The cross-section method halves that. Under amendment 2 the replay keeps the built-in
treatment, because that is what trades; the better method is a phase 4 candidate.

### 0.5 Two-week volatility

Not needed. Across every ladder's life, sampled every six hours (6,493 moments), settlement
never falls after the one-week option expiry. Where a quote exists, interpolating between one
week and one month is typically within 0.06 to 0.35 points (BRL 1.0).

### 0.6 Spot at scan times

Share of quarter-hours, while a ladder was open, with an LSEG quote under 10 minutes old.

| Pairs | Overall | In the last two hours before settlement |
|---|---|---|
| 21 pairs | 98% to 100% | 94% to 100% |
| USD/PHP | 82% | 54% |
| USD/CNY | 79% | 38% |
| USD/BRL | 46% | 87% |
| USD/MYR, USD/INR, USD/IDR | 28%, 25%, 19% | 0%, 2%, 0% |

INR, IDR and MYR are excluded from phases 1 to 3, as the plan provides. BRL, CNY and PHP are
priced only when the quote is under 10 minutes old.

### 0.7 Settlement basis

Kalshi settles on the first print of the settlement minute, from a different feed. The gap to
LSEG's last quote before that instant, in basis points (hundredths of a percent):

| | Ladders | Typical gap | 95% within | Outside the scanner's allowance |
|---|---|---|---|---|
| Development | 392 | 0.44 | 2.4 | 7.1% |
| Holdout | 544 | 0.55 | 3.0 | 9.6% |

The allowance (the larger of half the quoted spread and 1.5 basis points) covers about nine
ladders in ten. It is too small most often for USD/BRL (35% of development ladders outside),
USD/SEK (29%), USD/NOK (30% in the holdout) and NZD/USD (11% to 16%).

Run 8 measured this against the last quote of the settlement minute itself, up to 59 seconds
after the instant, and got a typical gap of 1.5 and 39% outside the allowance. That was the
wrong reference: exchange rates move about 1.6 basis points in the minute across 5pm New
York. The same reference is what the scanner uses to price a contract after its settlement
time has passed, which is a phase 4 candidate.

### 0.8 Forward points

Only BRL lacks them. No interest-rate data is in the stores, so this is a bound under a stated
assumption, not a measurement: with a 10 percentage point rate gap the one-week forward sits
0.19% from spot, about 0.09 of the one-week forecast spread, worth at most 3.4c on an
at-the-money weekly contract. Over a daily ladder's 7.5 hours it is 0.009% and negligible.

## Phase 1 on the development period: are the probabilities right?

```
python scripts/bt_phase1.py build --period development
python scripts/bt_phase1.py score --period development
python scripts/bt_phase1.py build --period development --shift-hours 24
python scripts/bt_phase1.py build --period development --swap
python scripts/bt_phase1.py placebo --period development
```

Development period only: ladders settling 8 September to 29 October 2026. 393 ladders, 37
settlement days, 11 currency pairs, priced every quarter hour from listing to settlement
(44,500 ladder-moments, 1,043,634 contract prices). No trading is simulated in this phase. The
holdout (1 November onwards) has not been opened.

| Test | Pass mark | Result | |
|---|---|---|---|
| 1A Does the rate move as far as the model says? | 0.8 to 1.25, interval includes 1 | 0.576, interval 0.403 to 0.772 | **Fail** |
| 1B Is the model a better forecaster than Kalshi's price? | negative, interval excludes zero | -0.0286, interval -0.0407 to -0.0171 | **Pass**, but most of the margin comes from placeholder quotes (below) |
| 1C Does Kalshi's price move toward the model? | none | 4% of the gap in 15 minutes, 24% in 4 hours | measurement |
| 1D Placebos | the model should lose its advantage | it does, in both | as expected |

"Interval" is a 90% interval from resampling whole settlement days, as everywhere in the plan.

### 1A: the model expects bigger moves than happened

At each time, the model has a forecast spread for where the rate will be at settlement (its
standard deviation). A *standardised move* is the move that then happened divided by that
spread. If the spread is right, standardised moves have variance 1. Below 1 means the rate
moved less than the model said.

| Hours before settlement | Moves | Days | Variance | 90% interval | Share beyond 2 spreads (4.6% expected) |
|---|---|---|---|---|---|
| 0.5 | 356 | 37 | 0.495 | 0.394 to 0.609 | 2.5% |
| 2 | 393 | 37 | 0.474 | 0.356 to 0.609 | 1.5% |
| **6 (headline)** | 393 | 37 | **0.576** | 0.403 to 0.772 | 2.3% |
| 24 | 137 | 30 | 0.460 | 0.333 to 0.648 | 2.2% |
| 72 | 89 | 13 | 1.122 | 0.727 to 1.651 | 4.5% |

A variance of 0.576 means the rate moved about three-quarters as far as the model expected
(the square root of 0.576 is 0.76). The plan called a variance above 1 the dangerous
direction; this failure is in the other direction, but it is a failure of the pass mark and
is recorded as one.

It is not one pair. Every pair is below 1 at the headline horizon: USD/MXN 0.18, USD/SEK 0.40,
NZD/USD 0.42, AUD/USD 0.43, USD/NOK 0.46, USD/JPY 0.48, GBP/USD 0.54, USD/BRL 0.62, EUR/USD
0.78, USD/CAD 0.82, USD/CHF 0.86. The pass mark says "main pairs" without listing them; the
headline uses all eleven, and the seven majors alone give 0.60.

The same calculation under other volatility forecasts (added after run 10, see amendment 4):

| Hours before | Model (overnight and one-week quotes on its clock) | One-week quote only | Recent realised movement | Half and half |
|---|---|---|---|---|
| 0.5 | 0.49 (0.40 to 0.61) | 0.57 (0.46 to 0.69) | 0.87 (0.69 to 1.08) | 0.59 (0.48 to 0.73) |
| 2 | 0.47 (0.36 to 0.61) | 0.55 (0.41 to 0.72) | 0.93 (0.72 to 1.17) | 0.57 (0.44 to 0.73) |
| 6 | 0.58 (0.40 to 0.78) | 0.75 (0.45 to 1.13) | 1.13 (0.75 to 1.65) | 0.72 (0.49 to 1.00) |
| 24 | 0.46 (0.34 to 0.65) | 0.64 (0.48 to 0.86) | 0.88 (0.70 to 1.14) | 0.55 (0.41 to 0.76) |
| 72 | 1.12 (0.73 to 1.64) | 1.00 (0.67 to 1.43) | 1.29 (0.86 to 1.84) | 1.14 (0.75 to 1.65) |

Three things follow.

- A forecast built from how much the rate had recently been moving was about right in this
  period (0.87 to 1.13 out to 24 hours). The measurement itself is therefore not the problem.
- Option-implied volatility was high relative to what happened. Over these weeks the model's
  forecast variance was typically 1.7 to 2.1 times the variance realised, more than the usual
  gap between implied and realised volatility.
- The model's own curve is further out than the one-week quote alone. Where an overnight quote
  was available the variance of standardised moves was 0.49; where it was not, 0.65.

What it does to contract prices: a spread that is too wide puts too much probability on far
strikes and too little on near ones. The model undervalues favourites and overvalues
longshots. The 1B tables show it: contracts Kalshi priced at 85c to 95c paid 91.7% of the
time and the model said 86.2%; those priced above 95c paid every time and the model said 95.4%.

What is not known: whether this is the period or the method. Thirty-seven days in a calm
stretch can produce it. The holdout would say, and stays sealed.

### 1B: the model beats Kalshi's midpoint, by less than the headline says

The *Brier score* is the average squared gap between a forecast probability and what happened
(0 is perfect; always saying 50% scores 0.25). The headline takes one contract per ladder, six
hours before settlement, and compares the model with the midpoint of Kalshi's bid and offer.

| | Ladders | Model | Kalshi mid | Difference | 90% interval |
|---|---|---|---|---|---|
| **As pre-registered**: any quote with a bid and an offer | 264 | 0.2090 | 0.2376 | **-0.0286** | -0.0407 to -0.0171 |
| Quotes no wider than 20c | 143 | 0.1690 | 0.1805 | -0.0116 | -0.0207 to -0.0019 |
| Quotes no wider than 10c | 118 | 0.1420 | 0.1510 | -0.0090 | -0.0180 to +0.0004 |

The pre-registered test passes. The two rows under it were added after seeing run 10, because
run 10 showed what "a bid and an offer" lets in. Only 28% of contract observations have both,
and of those 40% are wider than 50c: a quote of 1c bid, 99c offered has a midpoint of 50c,
which nobody is forecasting. Scoring the model against that midpoint flatters the model.
Against quotes someone could trade on, the model is still ahead, by about a third of the
headline margin, and at 10c the interval reaches zero.

By horizon with quotes no wider than 20c, one contract per ladder:

| Hours before | Ladders | Model | Kalshi mid | Difference | 90% interval |
|---|---|---|---|---|---|
| 0.5 | 101 | 0.1724 | 0.1798 | -0.0074 | -0.0183 to +0.0050 |
| 2 | 126 | 0.1876 | 0.1910 | -0.0033 | -0.0172 to +0.0109 |
| 6 | 143 | 0.1690 | 0.1805 | -0.0116 | -0.0207 to -0.0019 |
| 24 | 57 | 0.1499 | 0.1564 | -0.0065 | -0.0221 to +0.0087 |
| 72 | 73 | 0.2342 | 0.2520 | -0.0178 | -0.0356 to +0.0007 |

The model is ahead at every horizon, and only at six hours is the gap clear of zero. Taking
every contract with a quote no wider than 20c at six hours (1,200 contracts, 36 days) gives
0.0646 against 0.0727, difference -0.0081, interval -0.0119 to -0.0033.

Where the gap comes from (quotes no wider than 20c, six hours before). *Reliability* asks
whether things called 80% happen 80% of the time (0 is perfect). *Resolution* asks whether
the forecast separates winners from losers (higher is better).

| | Reliability | Resolution |
|---|---|---|
| Model | 0.0010 | 0.1200 |
| Kalshi mid | 0.0038 | 0.1151 |

Kalshi's price by band against how often the contract paid (quotes no wider than 20c, all
horizons):

| Kalshi mid | Observations | Average mid | Paid | Model said |
|---|---|---|---|---|
| up to 5c | 846 | 2.5% | 0.6% | 2.4% |
| 5c to 15c | 896 | 9.9% | 7.3% | 10.5% |
| 15c to 30c | 592 | 22.0% | 23.6% | 21.6% |
| 30c to 50c | 642 | 40.1% | 53.7% | 41.5% |
| 50c to 70c | 463 | 58.8% | 69.5% | 59.5% |
| 70c to 85c | 233 | 78.5% | 74.2% | 67.4% |
| 85c to 95c | 301 | 90.9% | 91.7% | 86.2% |
| above 95c | 337 | 96.8% | 100.0% | 95.4% |

Cheap contracts paid less often than their price (the favourite and longshot pattern known
from other Kalshi markets), and the model shares the error at the cheap end. These bands hold
many strikes from the same ladders and days, so they are far fewer independent observations
than the counts suggest.

A regression of the outcome on both forecasts put a weight of 1.28 on the model (0.88 to
1.95) and -0.02 on Kalshi's price (-0.50 to 0.37). It was run on every quote with a bid and
an offer, placeholders included, so it overstates the model's case in the same way as the
headline and should not be leaned on.

By pair with quotes no wider than 20c, the difference favours the model in each: EUR/USD
-0.0037 and USD/JPY -0.0034, which hold most of the tradable quotes, GBP/USD -0.0095, USD/SEK
-0.0116, USD/MXN -0.0177, USD/BRL -0.1828 on two ladders.

### 1C: Kalshi's price drifts toward the model, slowly

For quotes no wider than 20c with a midpoint between 5c and 95c, sampled on the hour: of the
gap between the model and Kalshi's midpoint now, how much has the midpoint closed later?

| Later by | Observations | Days | Share of gap closed | 90% interval | Typical gap |
|---|---|---|---|---|---|
| 15 minutes | 76,437 | 36 | 4.2% | 2.5% to 6.3% | 4.7c |
| 60 minutes | 73,516 | 36 | 7.2% | 4.9% to 9.5% | 4.6c |
| 240 minutes | 65,441 | 36 | 23.8% | 15.0% to 33.2% | 4.4c |

The drift is in the model's direction and clear of zero at every horizon. It is slow: most of
a gap is still there four hours later. Quotes that had not changed for half an hour close the
gap at about the same rate as fresh ones (3.4%, 4.6% and 20.5%), so in this period the gap was
mostly a standing disagreement and not a stale order waiting to be hit. Both prices are pulled
toward the result as settlement nears, which accounts for some of the drift at four hours.

### 1D: placebos

The model was fed the wrong information and scored the same way (six hours before, quotes no
wider than 20c). A negative difference would mean the advantage in 1B is an artefact.

| Model fed | Sample | n | Model | Kalshi mid | Difference | 90% interval |
|---|---|---|---|---|---|---|
| The real data | one contract per ladder | 143 | 0.1690 | 0.1805 | -0.0116 | -0.0207 to -0.0019 |
| The real data | all contracts | 1,200 | 0.0646 | 0.0727 | -0.0081 | -0.0119 to -0.0033 |
| LSEG as it stood 24 hours earlier | one contract per ladder | 143 | 0.2110 | 0.1432 | +0.0677 | +0.0416 to +0.0945 |
| LSEG as it stood 24 hours earlier | all contracts | 1,200 | 0.1034 | 0.0727 | +0.0307 | +0.0205 to +0.0412 |
| Each pair given another pair's moves | one contract per ladder | 141 | 0.2648 | 0.1105 | +0.1543 | +0.0884 to +0.2162 |
| Each pair given another pair's moves | all contracts | 1,108 | 0.2153 | 0.0731 | +0.1423 | +0.0325 to +0.2468 |

Both placebos lose to Kalshi's price by a wide margin. The "one contract per ladder" rows pick
a different contract in each run, because the choice uses the model's probability, which is
why Kalshi's score differs between them; the "all contracts" rows compare like with like.

## Where this leaves the sequence

Phase 0 is complete. Phase 1 has been run on the development period: 1A failed its pass mark
and 1B passed. By the plan's rule a failed phase stops the sequence, so phase 2 (the trading
replay) has not been run and the holdout has not been opened.

What the two results say together: the model ranks contracts slightly better than Kalshi's
tradable quotes do, and its probabilities are too spread out, valuing favourites too low and
longshots too high. What happens next is the account holder's decision.

Two candidates are added to the phase 4 list and are not acted on here: the level of
volatility the model uses (implied volatility alone was too high in this period), and the
overnight quote's place in the curve (it made the spread wider, not more accurate).
