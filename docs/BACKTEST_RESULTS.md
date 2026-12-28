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

No test that uses an outcome (phases 1 to 3) has been run.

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

## Where this leaves the sequence

Phase 0 is complete. 0.3 passed; 0.2 failed as written and was replaced by amendment 1; 0.4
passed; the others are measurements with no pass mark. Phase 1 has not been run.
