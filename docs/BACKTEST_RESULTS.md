# Backtest results

Results of the tests set out in [`TEST_PLAN.md`](TEST_PLAN.md), in the order they were run.
Every run is listed, including the ones that failed.

## Summary

Development period only (ladders settling 8 September to 29 October 2026). The holdout
(1 November to 25 December) has not been opened.

| Phase | Question | Result |
|---|---|---|
| 0 | Are the inputs and the replay sound? | The fill simulator reproduces 15 of 15 real fills to the cent. The replay against the live scanner's log failed as first written (89.3% against a 95% mark) and was replaced by two checks that pass (amendment 1) |
| 1A | Does the exchange rate move as far as the model says? | **Fail.** 0.576 against a pass mark of 0.8 to 1.25: inside a day the rate moved about three-quarters as far as the model expected |
| 1B | Is the model a better forecaster than Kalshi's price? | **Pass** as pre-registered (-0.0286). Against quotes someone could trade on, a third of that (-0.0116) |
| 1C | Does Kalshi's price move toward the model? | Slowly: 4% of the gap in 15 minutes, 24% in four hours |
| 1D | Placebos: does the model still win when fed the wrong information? | No, as it should not: it loses badly in both |
| 2 | Would the scanner have made money? | Run as a diagnostic because 1A failed. +$9,086 on $37,096 paid at a fixed $20 stake, +$245.56 a settlement day (lower bound +$107.02). All three pass marks met, with the reservations in "How far to trust this" |
| 3 | Does it hold outside the weeks it was built on? | Not run |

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
| 15 | 28 Dec 2026 11:18 | amendment 5 + phase 2 code | Trial of the phase 2 code on 7 ladders: build, trade, score | 7 ladders | Code check only (4 fills at the fixed stake). Not a result |
| 16 | 28 Dec 2026 11:31 | same | Phase 2 build: the scanner's candidates at every scan, nine sets of signals | development: 430 ladders, 12 pairs | 45,068 ladder scans with a book, no pricing errors |
| 17 | 28 Dec 2026 12:33 | same | Phase 2 trade and score | same | **Discarded.** The simulated account held Yes and No of one contract side by side, which Kalshi does not allow, and so paid up to $58.97 for a position at a $20 stake. Found by a check of the fills. Its figures, for the record: +$10,646 on $41,430 (+25.7%), every pass mark met |
| 18 | 28 Dec 2026 13:01 | same, account corrected | Phase 2 trade and score | same | Diagnostic only (amendment 5). Profit per day +$245.56, lower bound +$107.02: **pass**. Realised over expected 0.85: **pass**. Against the favourites +49.5 points: **pass** |
| 19 | 28 Dec 2026 13:25 | same | Phase 2 realism tables, looked at after run 18 | same | See "How far to trust this" |

Before run 10 the phase 1 build was tried on seven ladders to check that the code ran; nothing was scored from it.

Before run 16 the phase 2 code was tried on seven ladders (run 15). Phases 1 and 2 have been run
on the development period only. The holdout has not been opened.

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

## Phase 2 on the development period: would the scanner have made money?

Run as a diagnostic after phase 1 failed (amendment 5 in the plan). A pass here is not a pass
of the strategy, 1A stays failed, and the holdout has not been opened.

```
python scripts/bt_phase2.py build --period development
python scripts/bt_phase2.py trade --period development
python scripts/bt_phase2.py score --period development
python scripts/bt_phase2.py realism --period development
```

The frozen scanner was run at every quarter hour from 8 September to 29 October on all 430
ladders (12 pairs, 37 settlement days): 49,908 ladder scans, 45,068 of them with at least one
bid in the book. Its tickets were sent to a simulated account and filled against the recorded
order book 60 seconds later, displayed size only, held to settlement, fees as charged. As on
Kalshi, buying No while holding Yes of the same contract closes the Yes.

Two parts of the replay were rewritten for speed and each is checked to give the same answer
as the slow original: the order book at any second (`src/bt_books.py`, checked level for level
in `tests/test_bt_books.py`) and the pricing function the scanner calls about 16,000 times per
ladder (same arithmetic written in line, equal bit for bit on 300,000 random inputs in
`tests/test_bt_fast.py`). The scanner's own files are untouched.

| Pass mark (section 9) | Result | |
|---|---|---|
| Profit per settlement day at a fixed stake: positive, one-sided 95% lower bound above zero | +$245.56 a day, lower bound +$107.02 | **Pass** |
| Edge realised over edge the scanner expected: at least 0.5 | 0.85 (90% interval 0.57 to 1.13) | **Pass** |
| Profit per dollar against "buy the favourites": higher, 90% interval excludes zero | +49.5 points (41.0 to 58.3) | **Pass** |

Read the section "How far to trust this" before the numbers.

### The live rules at a fixed $20 per contract and side

| | |
|---|---|
| Tickets sent | 7,651 |
| Tickets filled, at least in part | 3,995 |
| Contracts wanted and filled | 167,268 and 102,959 (62%) |
| Paid out, cost and fees | $37,096.45 (fees $1,110.01) |
| Profit | +$9,085.55, 24.5% of dollars paid |
| Settlement days | 37: 26 up, 11 down |
| Profit per settlement day | +$245.56; lower bound +$107.02 resampling days, +$140.60 resampling weeks |
| The scanner's own forecast of that profit | +$10,707.97 |

By what the scanner called each trade:

| Tier | Fills | Paid | Profit | Won | Model said | Price paid |
|---|---|---|---|---|---|---|
| Signal | 3,882 | $36,443.84 | +$9,147.16 | 46.2% | 47.1% | 35.8c |
| Probe | 113 | $652.61 | -$61.61 | 13.9% | 30.1% | 14.7c |

By ladder and by time to settlement:

| | Fills | Paid | Profit | Per dollar |
|---|---|---|---|---|
| Daily ladders | 542 | $6,898.89 | +$1,351.11 | +19.6% |
| Weekly ladders | 3,453 | $30,197.56 | +$7,734.44 | +25.6% |
| Under 2 hours to settlement | 155 | $1,834.38 | +$376.62 | +20.5% |
| 2 to 8 hours | 413 | $3,948.36 | +$796.64 | +20.2% |
| 8 to 24 hours | 724 | $5,613.19 | +$929.81 | +16.6% |
| Over 24 hours | 2,703 | $25,700.51 | +$6,982.49 | +27.2% |

Every one of the twelve pairs made money (from +10% of dollars paid for NZD/USD to +36% for
USD/CAD). Tested pair by pair with a correction for making twelve comparisons, only EUR/USD is
distinguishable from zero on its own.

*Markout.* The Kalshi midpoint five minutes after a fill stood 2.5c below the price paid on
average (2,849 fills with a quote no wider than 20c; above the price paid on 14%), 1.9c below
after half an hour and 1.6c below after an hour. The price does not come to the trade. The
profit is collected at settlement or not at all.

*Other stakes.* $5 a contract: $10,097.95 paid, +$3,054.05 (+30.2%). $50: $77,006.74 paid,
+$17,069.26 (+22.2%). Return per dollar falls as the stake rises because the deeper offers
are worse.

*Live sizing (secondary).* With the settings in `config.json` on an account starting at $100:
532 fills, $2,999.96 paid, +$670.04 (+22.3% of dollars paid), ending at $770.04, with a
largest fall from a peak of $63.20.

### The ten runs

The live rules are the test. The others show which parts carry the result and none of them can
be promoted on the strength of this.

| Run | Fills | Paid | Profit | Per dollar | Per day | Lower bound | Realised over expected | Live-sizing profit |
|---|---|---|---|---|---|---|---|---|
| The live rules | 3,995 | $37,096 | +$9,086 | +24.5% | +$245.56 | +$107.02 | 0.85 | +$670 |
| Implied volatility only | 4,349 | $39,425 | +$7,147 | +18.1% | +$193.16 | +$72.01 | 0.63 | +$292 |
| Realised volatility only | 4,413 | $43,505 | +$8,341 | +19.2% | +$225.44 | +$90.63 | 0.76 | +$541 |
| No skew | 4,093 | $36,977 | +$9,338 | +25.3% | +$252.37 | +$99.05 | 0.85 | +$627 |
| No worst-case filter | 6,389 | $54,846 | +$6,628 | +12.1% | +$179.15 | +$31.06 | 0.47 | +$763 |
| Minimum edge 2c | 4,185 | $39,275 | +$9,250 | +23.6% | +$249.99 | +$105.86 | 0.87 | +$531 |
| Minimum edge 8c | 3,269 | $29,636 | +$9,157 | +30.9% | +$247.49 | +$108.86 | 0.84 | +$626 |
| Order arrives after 5 seconds | 4,065 | $38,072 | +$9,557 | +25.1% | +$258.29 | +$113.86 | 0.87 | +$692 |
| Order arrives after 5 minutes | 3,771 | $33,200 | +$8,295 | +25.0% | +$224.19 | +$90.73 | 0.81 | +$857 |
| Spot one minute older | 4,018 | $37,639 | +$8,995 | +23.9% | +$243.12 | +$101.76 | 0.83 | +$659 |

- Speed does not carry it: an order five minutes late keeps nine-tenths of the profit, and
  spot a minute stale changes nothing. This is not a race.
- The worst-case filter earns its place: without it the scanner takes 60% more trades and
  makes less money on them.
- Skew adds nothing measurable.

### Benchmarks: would anyone have made this?

A profit proves little by itself. If Kalshi's contracts had simply been cheap across the board
in these weeks, any buyer would have made money and the model would deserve none of the
credit. A benchmark is a simpler strategy run under exactly the same conditions (same scan
times, same fill simulator, same fees, same $20 stake) that the scanner has to beat.

| | Fills | Paid | Profit | Per dollar |
|---|---|---|---|---|
| The scanner | 3,995 | $37,096.45 | +$9,085.55 | +24.5% |
| Buy the favourites, as written | 11,799 | $120,043.30 | -$30,030.30 | -25.0% |
| Buy the favourites, quotes no wider than 20c | 7,609 | $86,332.05 | -$10,828.05 | -12.5% |
| Same trades, side chosen by a coin (1,000 coins) | | | | -8.1% on average, -11.1% to -5.1% |

**Buy the favourites.** At every scan, buy each contract and side offered between 60c and
95c, with no model at all. This tests the most obvious rival explanation: that the profit is
the well-known habit of prediction markets to underprice likely outcomes, which anyone could
collect. It is not. Favourites lost 25%. Many of those offers are placeholder quotes far from
any real price, so a second version uses only quotes no wider than 20c from bid to offer; it
still lost 12.5%. The scanner beat the first by 49.5 points per dollar (90% interval 41.0 to
58.3) and the second by 37.0 points (27.3 to 45.8). The intervals come from resampling
settlement days and neither comes near zero. This is the comparison the plan set a pass mark
on.

**Same trades, random side.** Keep everything the scanner did (which contracts, at what
times, how many) and let a coin choose Yes or No. This isolates one question: does the model
pick the right side? If the scanner's only skill were finding contracts with loose quotes,
a coin would do as well. A thousand coins lost 8.1% on average (middle 90% between 11.1% and
5.1%), which is roughly the cost of crossing the spread and paying the fee. The scanner's
+24.5% beat every one of them. The other side of the contract had an offer on 89% of fills;
on the rest the coin, landing that way, could not trade.

**Placebos (phase 1D)** ask the same question of the forecasts instead of the trades. The
model was fed LSEG data a day old, and then another currency pair's moves. With the wrong
information it lost to Kalshi's price by a wide margin both times, so its advantage comes from
the information and not from some quirk of how the test is built.

**A benchmark that was dropped before any run** (amendment 5): the scanner's rules with
Kalshi's own midpoint as fair value. An offer is never below its own midpoint, so those rules
cannot trade. It was badly specified in the plan.

### Guarding against a fluke: is it luck?

Thirty-seven settlement days is a short record, and a strategy can look good over a short
record by chance alone. Each check below attacks that from a different direction.

**Resampling settlement days (the bootstrap).** Draw 37 days at random from the 37, allowing
repeats, and recompute the average daily profit. Do it 5,000 times. The spread of the answers
shows how much the result depends on which days happened to be in the sample. Whole days are
drawn, never single trades, because trades that settle on the same day share one market move
and are not independent results. 95% of the resampled averages were above +$107.02 a day,
which is the "lower bound" quoted throughout. Drawing whole weeks instead, which allows for
one day resembling the next, gives +$140.60.

**Sign-flip test.** If the scanner had no edge, a day's profit would have been as likely to be
a loss of the same size. Flip the sign of each day's result at random and recompute the
average, 5,000 times. At most 2 of the 5,000 made-up histories did as well as the real one
(p under 0.001).

**Days shuffled.** Each settlement day's exchange-rate moves, measured in units of the
model's forecast spread, were given to another day's trades and the trades settled on them,
2,000 times. This asks whether the profit needed each trade to meet its own day's move, as it
would if the scanner were catching particular events. It did not: the shuffled histories made
+$10,500 on average (middle 90% +$7,667 to +$13,436) and matched or beat the real +$9,072 in
80% of cases. Two things follow. Luck in which days moved explains none of the profit. And
the profit comes from the average shape of Kalshi's prices against the model's, a standing
difference, not from timing. (3,990 fills; outcomes rebuilt this way agree with Kalshi's
recorded result on every one, which checks the method.)

**Ten runs, fixed in advance.** The classic way to fool yourself with a backtest is to try
many versions and report the best. The ten runs were listed in the plan before any of them
was run, the live rules were named as the test, and all ten are reported in the table above.
All ten made money, between +$6,628 and +$9,557.

**Deflated Sharpe ratio.** The Sharpe ratio is the average daily profit divided by how much
it varies from day to day. The deflated version marks it down for the number of versions
tried, for how short the record is, and for lopsided returns (Bailey and Lopez de Prado,
2014). The daily Sharpe ratio here is 0.427. The best of ten worthless strategies would be
expected to show 0.061. Daily profits are lopsided to the upside (skew +2.8): a few large
winning days, no large losing ones.

**Probability of backtest overfitting.** Split the days in half every possible way (70 ways
with eight blocks), find the run that looks best on one half, and see where it ranks on the
other half (Bailey, Borwein, Lopez de Prado and Zhu, 2017). Here the first-half winner was
below the middle on the second half 59% of the time. The ten runs are so alike (daily Sharpe
0.30 to 0.43) that their ranking is noise. This is a warning about choosing among the
variants, which this backtest does not do: the live rules were fixed as the test beforehand.

**What none of these can do.** They all measure luck inside these 37 days. They cannot say
whether the 37 days were themselves unusual, and they inherit the replay's assumptions about
fills. That is what the holdout and the forward record are for, and what the next section is
about.

### How far to trust this

Tables in this section were looked at after the results were known. None was planned and none
has a pass mark.

**1. It is one kind of trade.** Weekly ladders are 81% of the dollars and 85% of the profit,
trades made more than a day before settlement are 69% and 77%, and 86% of all profit was
booked on seven Fridays. The day count of 37 overstates how many independent results there
are.

**2. The opportunity shrank during the period.** Dollars the scanner found to deploy on the
weekly settlement fell from $6,191, $6,668 and $6,776 on the three September Fridays to
$5,837 and $3,849 in early October and $1,078 and $618 on the last two.

**3. Each trade's probability was wrong; the book of trades was roughly balanced.**

| The fill was a bet that | Fills | Paid | Profit | Won | Model said | Price paid |
|---|---|---|---|---|---|---|
| the dollar ends stronger | 2,007 | $17,351.71 | +$11,538.29 | 67.1% | 51.1% | 39.2c |
| the dollar ends weaker | 1,603 | $15,007.75 | -$3,491.75 | 31.4% | 52.7% | 39.7c |
| the rate ends in a range | 385 | $4,736.99 | +$1,039.01 | 24.9% | 28.0% | 19.7c |

The dollar strengthened over these weeks. Bets with it won far more often than the model
said and bets against it far less. The two errors nearly cancel, which is why realised profit
sits close to expected, but the scanner did not choose to be balanced: it held about a sixth
more with the dollar than against it. A period in which its book leaned the wrong way would
look very different.

**4. These were not stale orders.** 78% of fills (and 90% of the profit) took an offer that
had changed since the previous scan a quarter of an hour earlier. Offers that had stood
unchanged for over an hour lost money (307 fills, -6.3%). The profit comes from a standing
disagreement with whoever quotes the weekly ladders, not from orders left behind.

**5. Cheap contracts carry it.** Fills under 30c are 20% of the dollars and 52% of the
profit; the best 1% of fills (39) made $3,536 of the $9,086.

| Price paid | Fills | Paid | Profit | Per dollar | Won |
|---|---|---|---|---|---|
| up to 5c | 156 | $397.56 | +$645.44 | +162% | 10.3% |
| 5c to 10c | 293 | $1,265.98 | +$793.02 | +63% | 13.6% |
| 10c to 30c | 800 | $5,719.38 | +$3,247.62 | +57% | 30.9% |
| 30c to 50c | 906 | $8,120.65 | +$2,564.35 | +32% | 56.6% |
| 50c to 70c | 856 | $9,115.18 | +$1,042.82 | +11% | 67.7% |
| 70c to 90c | 805 | $9,623.11 | +$604.89 | +6% | 86.8% |
| over 90c | 179 | $2,854.59 | +$187.41 | +7% | 99.5% |

**6. People who really traded saw the same pattern, much more weakly.** Every recorded trade
in these ladders (38,079 trades, 1.24 million contracts, $877,762 paid with fees), from the
side of the trader who took the offer: +0.5% of dollars paid overall. Takers lost 1.7% on daily
ladders and made 6.0% on weekly ones; made 8.9% more than a day from settlement and lost 4.1%
between 2 and 8 hours out; made 14% to 15% on contracts bought between 10c and 50c and lost
6.9% on contracts bought between 70c and 90c. In this period the cheap side of a weekly ladder
was underpriced: Kalshi's ladders were too narrow at horizons of several days. That is the
opposite of the option market's usual error and is consistent with 1A, where the model's
spread was about right three days out (1.12) and too wide inside a day.

**7. The replay is large against the real market.** It buys 102,959 contracts where 1.27
million traded for real: 8% overall, but 44% in USD/NOK and 93% in USD/SEK. Nobody could have
taken that share unnoticed.

| | Fills | Paid | Profit | Per dollar |
|---|---|---|---|---|
| A real trader later bought that offer, at that price or better | 1,986 | $18,480.37 | +$2,877.63 | +15.6% |
| No real trader ever did | 2,009 | $18,616.08 | +$6,207.92 | +33.4% |

Half the fills took an offer that somebody else also took later, so that offer was certainly
there to be hit. Those fills made 15.6%. The other half, which nobody is recorded taking, made
twice as much. They were in the recorded book (25 of 25 sampled fills were confirmed in the
raw file by a separate, slower replay), but the only proof an offer can be taken is someone
taking it, and for that half there is none.

**8. What the replay assumes.** An order sent a minute after the scan gets exactly what the
recorded book shows; the quoting firm never reacts to being hit; and positions are never
closed early. The first was checked against 15 real fills. The second cannot be tested from
history.

**9. It is the development period.** These are the weeks the code was built on, and a failed
phase came before this one.

### What it says about the 1A failure

1A found the model's spread too wide inside a day. That did not cost money here because the
scanner did most of its trading where the spread was about right (several days out) and where
Kalshi's own ladder was narrower still. The under-a-day trades still made 17% to 20% per
dollar, on three-tenths of the money.

## Where this leaves the sequence

Phase 0 is complete. Phase 1 on development: 1A failed, 1B passed. Phase 2 on development, run
as a diagnostic at the account holder's request: all three pass marks met, with the
reservations above. The holdout (1 November to 25 December) is sealed. Opening it is the only
way to learn whether any of this holds outside the weeks it was built on, and it can be opened
once.

Added to the phase 4 list, not acted on: the scanner's lean in dollar direction; probes (113
fills, no profit); whether to trade daily ladders at all inside 24 hours.
