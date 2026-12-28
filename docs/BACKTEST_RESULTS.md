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

The sequence stops here, as the plan requires, until the account holder decides whether the
evidence above is enough to proceed.
