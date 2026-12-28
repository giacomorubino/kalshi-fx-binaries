# Test plan

How the strategy will be tested against history, written and committed **before any test has
been run**. The git history of this file is the proof of that: every rule, split and pass
mark below was fixed without knowing a single result.

Status on 28 December 2026: the data is in place and checked ([`DATA.md`](DATA.md)). No
backtest, calibration test or profit figure exists yet beyond the 14 settled live positions
in [`PNL.md`](../PNL.md).

## 1. What is being tested

The thesis makes three separate claims. Each can be true while the others are false, so each
gets its own test.

| | Claim | It is false if |
|---|---|---|
| A | **The inputs are right.** Spot, volatility and the clock the model runs on describe how far an exchange rate actually moves before settlement. | Moves are systematically larger or smaller than the model says. |
| B | **The model beats the market's own price.** The model's probability is a better forecast of the outcome than the Kalshi price. | Kalshi's price forecasts outcomes as well or better. |
| C | **The scanner makes money.** Its rules, as they run live, earn more than they cost at fills that were really available. | Profit after fees is not distinguishable from zero, or a rule with no model does as well. |

A profitable backtest with A or B false would be luck or a bug. So the tests run in that
order, and each phase has to pass before the next is opened.

## 2. The data, measured

Everything below was counted on the stores described in `DATA.md`.

### Kalshi side

| | |
|---|---|
| Contracts with order books | 25,081 |
| Ladders (one pair, one settlement time) | 1,142, of which 1,134 have settled |
| Distinct settlement moments | 186 |
| **Distinct settlement days** | **76** (September 17, October 21, November 19, December 19) |
| Settlement time | 5pm New York for 975 ladders, 10am or 10:30am for 167 |
| Life of a ladder | daily: 7.5 hours (median). Weekly: 4.3 days |

The last number that matters is 76, not 25,081. Twenty strikes on one ladder are decided by
one exchange rate, and most pairs share the dollar, so ladders settling on the same day move
together. **The unit of evidence in this plan is the settlement day.**

| Pairs | Ladders each | History |
|---|---|---|
| USD/JPY, EUR/USD | 150, 90 | from 8 September, daily and weekly |
| AUD, GBP, NZD, CAD, CHF, NOK, BRL, INR against the dollar | 75 to 78 | from 8 September |
| USD/MXN, USD/SEK | 50, 16 | MXN daily from late October; SEK weekly only |
| 15 pairs added in December (PLN, SGD, CZK, HUF, ZAR, TRY, HKD, CNH, CNY, KRW, THB, TWD, PHP, IDR, MYR) | 14 to 19 | from 1 December only |

Order books are busy in a few pairs and nearly static in most. Median book changes per
contract per day: USD/JPY 1,848, EUR/USD 1,549, USD/MXN 994, down to 86 for USD/BRL and 51
or fewer for every December pair. 9% of contract-days have no change at all.

### LSEG side

| Input | State |
|---|---|
| Spot each minute | Complete for 21 currencies. BRL, CNY, PHP quote in local hours only. INR, IDR, MYR have no quote near 5pm New York |
| One-week and one-month volatility | All 27. On weekdays the latest one-week quote is typically under 30 minutes old (HKD over an hour); 95% are under 2 hours for the main pairs |
| Overnight volatility | 14 of 27. The quote is wide: its bid-to-offer gap is 30% to 100% of its midpoint |
| Two-week volatility | 6 of 27 |
| Skew and curvature of the smile (one week) | 26 of 27 |
| Forward points | 26 of 27 |
| LSEG price against Kalshi's settlement rate | Typically 0.4 to 1.8 basis points apart for the main pairs; 3 to 4 for NZD, NOK and BRL, with 5% of days over 17 |

### Two things the data already says about the thesis

- **Option prices overstate movement.** One-week implied volatility ran above what the pairs
  then actually did: EUR/USD 6.1% against 5.5% realised, USD/JPY 7.2% against 5.1%, NZD/USD
  8.9% against 6.9%. This is normal (option sellers are paid a premium), but it means the
  option-implied probability is not automatically the true one. Claim A tests it directly.
- **Kalshi prices are known to be biased in a particular direction.** A study of 300,000
  Kalshi contracts (Bürgi, Deng and Whelan, 2025) found that cheap contracts win less often
  than their price implies and expensive ones more often. Most of this scanner's trades buy
  expensive contracts. A rule that simply buys expensive contracts is therefore the benchmark
  the model has to beat in claim C, not zero.

## 3. Rules that keep it honest

1. **The scanner is frozen first.** The code and settings under test are tagged in git
   (`backtest-v1`) before any result exists. Any fix made before tagging is listed in
   section 10. Nothing in `scripts/fx_scan.py`, `src/fx_pricer.py` or `config.json` changes
   between the tag and the end of phase 3.
2. **The history is split once, by date.**
   - *Development*: 8 September to 31 October, 38 settlement days. Used for building the test
     code, choosing reconstruction methods and anything else that needs a choice.
   - *Holdout*: 1 November to 25 December, 38 settlement days. Opened once, after everything
     is frozen. Its numbers are reported whatever they are.
   - *Forward*: live trading from 28 December, logged signal by signal.
3. **A two-day gap separates development from holdout** (30 and 31 October are left out of
   both), so nothing computed over a window can straddle the line. This is the "purge and
   embargo" of López de Prado (2018).
4. **No seeing ahead.** At a replay time t the code may read only: order book minutes that
   had ended by t, LSEG bars that had ended by t, and statistics built from data before t. The
   store readers enforce this (`kac_store.ladder`, `lseg_store.quotes_at`) and a test checks
   it by feeding the replay a store truncated at t and requiring identical output.
5. **Inference is by settlement day.** Every confidence interval and test resamples whole
   settlement days (a block bootstrap), never individual contracts. A second version
   resamples whole weeks as a check on day-to-day dependence.
6. **One primary number per claim**, named in section 9. Everything else is secondary and is
   labelled as such. Secondary results across many pairs or time buckets are corrected for the
   number of comparisons (Benjamini and Hochberg, 1995).
7. **Every run is logged.** A file in the repository records each test run: date, code
   version, data range, what was computed. The count of variants ever tried is the input to
   the overfitting corrections in phase 2.
8. **Everything is reported.** All pairs, losing ones included; distributions, not only
   averages; failed checks alongside passed ones.
9. **Improvement comes last.** No rule is changed because of a backtest result until phases
   0 to 3 are complete and written up. A change then becomes a new hypothesis with its own
   test on data it has not seen.

## 4. Phase 0: are the inputs sound? (no outcomes used)

Nothing in this phase looks at how a contract or an exchange rate turned out later, so it can
use the whole history.

**0.1 Quote quality.** A volatility quote is usable only if it is recent and tight. The need
for this is not hypothetical: on 27 December the live scanner priced USD/SGD from an
overnight volatility of 1.69%, which was the midpoint of a two-day-old holiday quote of 0.17%
bid, 3.2% offered. The replay applies one filter, fixed here: ignore a volatility quote older
than 12 hours on a business day, or whose bid-to-offer gap exceeds its midpoint. Report how
often each currency fails it.

**0.2 Does the replay reproduce the live scanner?** *(Failed as written and replaced: see
amendment 1.)* The scanner has logged the fair values it computed since 24 December. The replay harness, fed from the stores, must reproduce those
logged values for the same contracts at the same times. Pass mark: within 1 cent for 95% of
rows. Until this passes, nothing else is run, because a replay that is not the live system
tests the wrong thing.

**0.3 Does the fill simulator reproduce real fills?** Replaying the account's 27 real fills at
their real times must give the prices and sizes that actually happened. (For the 14 September orders
that took a resting quote, the rebuilt book already matches exactly.)

**0.4 Overnight volatility, where LSEG has none (13 currencies).** Daily ladders live 7.5
hours, so this is the input that matters most. Three candidate reconstructions, all from data
available at the time:

- *Business-time*: spread the one-week variance over the week by the model's own clock, which
  gives weekends almost no weight. On the 14 currencies that do have a quote, overnight
  volatility is typically about 1.2 times one-week volatility (1.09 to 1.29 by currency),
  which is what this predicts: the square root of 7 calendar days over 5 business days is
  1.18.
- *Cross-section*: that ratio swings between 0.8 and 1.5 from day to day, mostly because of
  scheduled events that move every dollar pair at once. Take the median ratio across the
  currencies that have a quote at that moment and apply it to the currency that does not.
- *Realised blend*: average the business-time figure with the pair's own recent realised
  volatility.

Test: for each of the 14 currencies with a real quote, hide it, reconstruct it from the other
13, and measure the error. The method with the smallest typical error on the development
period is used; its error on the holdout period is reported. Pass mark: typical error no
larger than half the quote's own bid-to-offer gap.

**0.5 Two-week volatility (21 currencies).** Reconstruct by interpolating total variance
between one week and one month. Checked on the six currencies that have a quote: typical
error 0.15 to 0.35 volatility points on levels of 4.5 to 7.2 for EUR, JPY, CAD and TRY, with
no bias. For BRL it is 1.0 on a level of 16.7, and there the one-week figure used flat is
closer. Count how often a contract's horizon runs past one week; ladders live 4.3 days at
most, so this is expected to be rare, and if it is under 1% of priced contracts the
reconstruction is not needed.

**0.6 Spot gaps.** INR, IDR and MYR cannot be priced near settlement from LSEG and are
excluded from phases 1 to 3 unless another price source is found and passes the settlement
check in 0.7. BRL, CNY and PHP are priced only when their last quote is under 10 minutes old.

**0.7 Settlement basis.** Kalshi settles on a different feed (Pyth). The gap between the LSEG
mid and the settlement rate, per pair, is measured on the development period and compared
with the allowance the scanner already makes (the larger of half the quoted spread and 1.5
basis points, wider when the quote is old). Report where the allowance is too small: NZD, NOK and BRL are the candidates.

**0.8 Forward points.** BRL has none. Price it at spot and bound the error using the
BRL/USD interest-rate gap over a one-week horizon.

## 5. Phase 1: are the probabilities right? (no trading)

Development period first. The holdout is opened for phase 1 only when the development run and
its write-up are committed.

**1A. Does the exchange rate move as far as the model says? (claim A)**
For every pair and every replay time, the model gives a forecast distribution for the rate at
settlement. Compare the move that happened with the forecast spread:

- *Standardised moves*: the actual log move divided by the forecast standard deviation. If
  the model's volatility is right these have variance 1. Above 1 means the model understates
  movement, which is the dangerous direction for a strategy that mostly sells unlikely
  outcomes.
- *Probability transform*: the forecast probability of a move at least as low as the one that
  happened. If the whole distribution is right, these are evenly spread between 0 and 1.
- *Volatility forecast race*: implied volatility, realised volatility, and a blend, each
  scored against realised variance over the window (the QLIKE loss of Patton, 2011).

This uses one observation per pair per settlement, not per strike, and a continuous outcome
rather than a yes or no, so it is the most statistically powerful test in the plan. It is run
by time to settlement (under 2 hours, 2 to 8, 8 to 24, over 24) because the clock matters
most close in.

**1B. Is the model a better forecaster than the Kalshi price? (claim B)**
At fixed times before settlement (24 hours, 6 hours, 2 hours, 30 minutes), take the model
probability and the Kalshi mid for each two-sided contract and score both against the result.

- *Brier score* (mean squared error of a probability) and *log score*, both "proper" scores:
  they cannot be gamed by shading forecasts (Gneiting and Raftery, 2007).
- *Decomposition* of the Brier score into reliability (do things called 80% happen 80% of the
  time?) and resolution (does the forecast separate winners from losers?) (Murphy, 1973).
- *Reliability diagram* with consistency bands (Bröcker and Smith, 2007), for the model and
  for Kalshi, on the same axes.
- *Head to head*: the difference in score, contract by contract, averaged by settlement day,
  with a day-block bootstrap interval (the logic of Diebold and Mariano, 1995).
- *Does either add to the other?* A regression of the outcome on both forecasts. If Kalshi's
  price carries information the model lacks, the scanner should not treat the model as truth.
- *Favourite and longshot check*: Kalshi's win rate by price band, to see whether the known
  bias is present in FX contracts.

To keep strikes on one ladder from being counted twenty times, the headline uses one contract
per ladder (the one nearest 50%), and the all-strikes version is clustered by day.

**1C. Does Kalshi's price move toward the model?**
If the model knows something, Kalshi's quote should drift toward the model's value over the
following minutes and hours. Regress the change in the Kalshi mid over the next 15, 60 and
240 minutes on the gap between model and mid now. This has thousands of observations per day
and does not wait for settlement, so it can detect an edge that 76 settlement days cannot. It
also separates the two stories in the thesis: a stale quote that snaps back, against a
standing disagreement that only settlement resolves.

**1D. Placebos.** Re-run 1B with the LSEG data shifted 24 hours earlier, and with each pair's
moves replaced by another pair's. Both should destroy the model's advantage. If they do not,
the advantage is an artefact.

## 6. Phase 2: would the scanner have made money? (claim C)

**The replay.** Every 15 minutes through the period, the frozen scanner code runs on the
stores exactly as it runs live: same pricing, same tiers, same sizing, same caps, with a
simulated account in place of the real one.

**Fills, conservatively.**

- The order reaches the market 60 seconds after the scan time and is matched against the
  recorded book at that second, every price level, up to the ticket's limit.
- Only displayed size can be bought. Once the replay takes size at a price, that size is gone
  for the rest of the ladder's life unless the recording later shows it being added back
  above where it stood. In September the remainder of a quote was sometimes pulled within
  seconds of a real fill.
- Fees as charged, positions held to settlement, payout from Kalshi's recorded result.
- Sensitivity runs at 5 seconds and 5 minutes of delay show how much depends on speed.

**What is measured.**

- Profit per settlement day and per dollar deployed, at a fixed stake per signal. This is the
  headline, because it does not depend on the order in which lucky days fell.
- The same with the live sizing and caps on a compounding account, as a secondary view.
- *Edge realised against edge expected*: the scanner predicts its own profit on every ticket.
  The ratio of what the replay earned to what the scanner expected is the single best summary
  of whether its probabilities can be trusted with money.
- Win rate against the model's own probability, by tier (signal, probe).
- *Markout*: where the Kalshi mid stood 5, 30 and 60 minutes after each fill, against the
  price paid. Negative means the replay was buying from someone who knew more.
- Capacity: the whole replay at $5, $20 and $50 a trade.
- By pair, by daily against weekly, by hours to settlement, by busy against static books.

**Benchmarks the scanner must beat.**

1. *Buy the favourites*: at the same scan times, buy every contract offered between 60c and
   95c, same stake, no model.
2. *Same trades, random side*: the scanner's own times and contracts, side chosen by a coin.
3. *Kalshi as its own fair value*: the scanner's rules with the Kalshi mid in place of the
   model, which can only profit from the spread.

**Guarding against a fluke.**

- Day-block bootstrap interval on profit per settlement day.
- *Permutation test*: reassign each day's set of outcomes to another day's trades many times;
  the real result should sit in the tail.
- *Deflated Sharpe ratio* (Bailey and López de Prado, 2014): the risk-adjusted return,
  marked down for the number of variants tried (from the run log), for how short the sample
  is, and for lopsided returns. Binary contracts bought at 80c lose rarely but heavily, which
  is exactly the shape an ordinary Sharpe ratio flatters.
- *Probability of backtest overfitting* (Bailey, Borwein, López de Prado and Zhu, 2017):
  across the fixed list of variants below, how often the variant that looks best on half the
  days is below the median on the other half.

**The fixed list of variants.** Exactly these, decided now, so that the count is known:
the live rules; implied volatility only; realised volatility only; no skew; no worst-case
filter; minimum edge 2c and 8c; delay 5 seconds and 5 minutes. Nine runs (ten with amendment 3). The live rules are
the test. The other eight show which parts carry the result; none of them can be promoted to
"the strategy" on the strength of this backtest.

## 7. Phase 3: out of sample, and live

1. Before opening the holdout, use the development period's day-to-day variation to compute
   the smallest effect 38 days can detect. If the holdout could not detect an edge half the
   size of the one seen in development, say so in advance; the forward test then carries more
   of the weight.
2. Open the holdout once. Run phases 1 and 2 on it unchanged. Report development and holdout
   side by side.
3. The 15 December-only pairs exist only in the holdout. They are reported separately from
   the 12 pairs with a full history and do not enter the primary numbers.
4. Forward test from 28 December: the live scanner already logs the contracts it prices,
   traded or not. Each week, compare live fills with what the replay says they should have
   been (price, size, timing), and add the settled days to the out-of-sample record.

## 8. Phase 4: improvement (later, and separately)

Only after phases 0 to 3 are written up. Each proposed change (an exit rule, a different
volatility blend, dropping a pair) is stated with the result that would count against it,
fitted on development data only, and judged on days it has not seen: the forward record, or a
fresh holdout once enough new days exist.

## 9. Pass marks

Fixed now. "Interval" means a day-block bootstrap interval.

| Phase | Primary number | Pass |
|---|---|---|
| 0.2 | Replay against live log | within 1c on 95% of rows |
| 0.3 | Simulated against real fills | all taker fills reproduced |
| 0.4 | Overnight volatility reconstruction error | at most half the quote's bid-to-offer gap |
| 1A | Variance of standardised moves, main pairs | between 0.8 and 1.25, and the 90% interval includes 1 |
| 1B | Brier score, model minus Kalshi mid, one contract per ladder, 6 hours out | negative, 90% interval excludes zero |
| 2 | Profit per settlement day, fixed stake, after fees | positive, lower end of the one-sided 95% interval above zero |
| 2 | Edge realised over edge expected | at least 0.5 |
| 2 | Against "buy the favourites" | scanner's profit per dollar higher, 90% interval on the difference excludes zero |

A phase that fails stops the sequence. The failure is written up and committed like any
other result.

What a failure means for live trading is a decision for the account holder, proposed here as:
pass on the holdout, continue at current limits; pass on development but inconclusive on the
holdout, probe size only ($5) while the forward record builds; fail, automatic sending off
until phase 4 produces something that passes.

## 10. Before the freeze

Changes to the live system that are justified by something other than a backtest result, made
before `backtest-v1` was tagged:

- The quote-quality filter in 0.1, applied to the live scanner as well as the replay
  (approved and added on 28 December 2026).

Nothing else. Anything proposed after the tag is a phase 4 item.

## 11. Order of work

1. Approve this plan and its pass marks. Decide section 10. Tag `backtest-v1`. (Done 28
   December 2026.)
2. Build: the replay harness (the scanner's own functions fed from the stores), the fill
   simulator, the scoring and bootstrap library, the run log. Each with tests on hand-built
   data, as for the stores.
3. Phase 0 on all data. Stop if 0.2 or 0.3 fails.
4. Phase 1 on development. Write up, commit.
5. Phase 2 on development. Write up, commit.
6. Power calculation. Open the holdout. Phases 1 and 2 again. Write up, commit.
7. Forward comparison weekly.
8. Phase 4.

## 12. What this cannot show

- **One regime.** 76 settlement days in one autumn. Nothing here says how the strategy
  behaves in a currency crisis or through a central-bank surprise it has not seen.
- **Market impact.** The replay cannot know how other traders would have reacted to its
  orders. The no-refill rule and the delay runs bound this; they do not measure it.
- **Thin December pairs.** 14 to 19 ladders each is enough to describe, not to conclude.
- **Volatility between quotes.** Quotes are minutes to hours apart; the replay uses the last
  one, as the live system does.

## Amendments

Changes made after the plan was first committed. Each says what was known when it was made.

**Amendment 1, 28 December 2026: check 0.2 replaced.** Made after runs 2 to 6 in
[`BACKTEST_RESULTS.md`](BACKTEST_RESULTS.md), so it is not a pre-registered test. The original
check (replayed fair value within 1c of the logged one on 95% of rows) failed at 89.3%, and at
91.3% with tick-level spot. It could not have passed: the live scanner fetches quotes once at
the start of a pass and stamps each row later, so the time on a row is not the time of its
quote. The check mixed two questions and is replaced by one for each:

- *0.2a Same calculation.* Given the spot the live scanner logged, the replayed fair value is
  within 1c on at least 99% of rows.
- *0.2b Same data.* The spot the live scanner logged is a quote present in LSEG's tick history
  in the four minutes before the row's stamp, for at least 95% of ladder-moments with tick data.

Both were met when written (100% and 75 of 75). The original failure stays on the record.

**Amendment 2, 28 December 2026: what 0.4 and 0.5 are for.** Made before the checks were
run, though the rough figures quoted in section 4 were already known. LSEG gives the live scanner no overnight or two-week volatility for exactly the
currencies whose history lacks them, so there is nothing for the replay to rebuild: it prices
those currencies as the live system does, from the one-week quote on the model's clock. Checks
0.4 and 0.5 measure how good that treatment is. A better method found there does not change
the replay; it becomes a phase 4 candidate.

**Amendment 3, 28 December 2026: timing sensitivity.** Made after runs 2 to 6. Phase 2 reports
its results separately for contracts whose fair value moves by more than 1c when spot moves by
one basis point, and adds one run to the fixed list: the live rules with spot one minute
older. The list is now ten runs, and ten is the count used in the overfitting corrections.

**Amendment 4, 28 December 2026: phase 1 choices, and tables added after the first run.**
Two parts, made at different times.

*Fixed in the code before run 10, where the plan left a choice open.* Horizons scored are 30
minutes, 2, 6, 24 and 72 hours before settlement (the plan listed the first four; 72 hours was
added for the weekly ladders). 1A is reported at those horizons, not in the four bands the
plan described. "Main pairs" in the 1A pass mark was never listed; the headline uses every
pair with ladders in the period except USD/INR, USD/IDR and USD/MYR (no quote near
settlement), with USD/BRL, USD/CNY and USD/PHP counted only when spot is under ten minutes
old. The 1B headline contract is the two-sided one whose average of model probability and
Kalshi mid is nearest 50%. A quote counted as two-sided when it had a bid and an offer.

*Added after run 10, knowing its results* (1A failed at 0.576, 1B passed at -0.0286). Run 10
showed that 40% of quotes with a bid and an offer are wider than 50c, placeholders whose
midpoint is not a forecast. Every 1B and 1C table is therefore repeated for quotes no
wider than 20c and no wider than 10c, the 1D placebos are scored on quotes no wider than 20c, and 1A also reports the variance of standardised moves
under each volatility forecast. These are not pre-registered. The pass marks and the numbers
they are judged on are unchanged; the added tables cut the model's measured advantage, they do
not add to it.

**Amendment 5, 28 December 2026: phase 2 run on the development period after phase 1 failed.**
Made after runs 10 to 14, knowing their results and the live trading record, and before any
phase 2 run.

Section 9 says a failed phase stops the sequence, and 1A failed. The account holder asked for
phase 2 to be run all the same. It is run on the development period only, as a diagnostic: its
purpose is to see whether a forecast spread that is too wide costs money after fees. Whatever
it shows, 1A stays failed, the pass marks in section 9 are reported as written, a pass here is
not a pass of the strategy, and the holdout stays sealed.

Choices section 6 left open, fixed here before the first run:

- *Scan times.* Every quarter hour on the clock, skipped while the FX market is shut, as the
  scheduled scanner does. Each scan covers the ladders the live scanner would have listed
  (open, more than 10 minutes and less than 8 days from settlement). All twelve pairs with
  ladders in the period are included, USD/INR among them: the live scanner does not leave it out.
- *Second look.* The live scanner re-prices its candidates a few seconds after the first pass.
  The replay does so against the books as they stood 30 seconds after the scan time (2.5
  seconds in the 5-second delay run).
- *What the scanner sees.* The books as recorded. Only the fill simulator knows what the
  replay has already bought; a ticket aimed at size already taken fills nothing.
- *Fixed stake (the headline).* The scanner's own ticket code with Kelly sizing and the
  account caps taken out: each contract and side it signals is built up to $20 at cost, once.
  Probes keep the scanner's rule of one per ladder and direction, at $20. Capacity runs use $5
  and $50.
- *Live sizing (secondary).* The settings in `config.json`, starting from $100. The bankroll
  is cash plus open positions at cost. A payout is credited at Kalshi's recorded settlement
  time.
- *Booking.* Profit is booked on the contract's settlement day. All settlement days in the
  period count; a day with no trade counts as zero.
- *Edge expected.* For each fill: contracts bought times the model's probability at the scan,
  less cost and fee. For a locked pair, the locked gain.
- *The variants.* Implied only: the realised-movement alternative is removed from the
  worst case and the typical daily move is taken from the one-week quote. Realised only: the
  forecast variance comes from the last 90 days of movement wherever 30 days of it exist. No
  skew: risk reversal and butterfly set to zero. No worst-case filter: the edge under the
  central inputs less the 2c allowance stands in for the worst-case edge. Spot one minute
  older: the spot quote is the one a minute before the scan.
- *Benchmark 1, buy the favourites*, in two versions: as written, and limited to quotes no
  wider than 20c (the wider ones are placeholders, see amendment 4). Each contract and side is
  built up to $20 once, at up to the offer seen at the scan, arriving 60 seconds later.
- *Benchmark 2, random side.* The scanner's own contracts, times and contract counts, the side
  chosen by a coin, bought at the best offer on arrival, displayed size only. 1,000 coins.
- *Benchmark 3 is dropped.* With Kalshi's own midpoint as fair value an offer is never below
  fair, so the rules cannot trade. It was badly specified.
- *Permutation test.* Each settlement day's moves, in units of the forecast spread, are given
  to another day's trades and the trades are settled on them, 2,000 times. This asks whether
  the profit depends on trades being matched to their own day. A profit that survives the
  shuffle comes from the average shape of Kalshi's prices, not from timing. The sign-flip test
  of daily profits is reported beside it.
- *Markout* uses Kalshi quotes no wider than 20c.
- *Overfitting corrections.* Probability of backtest overfitting on the ten runs' daily
  profits at fixed stake, eight blocks. Deflated Sharpe ratio with ten trials.

**Amendment 6, 28 December 2026: the holdout is opened although phase 1 failed, and how.**
Made after runs 10 to 19, knowing every development result, and before any holdout forecast or
trade has been scored.

Under the plan as registered the model failed at 1A, and section 9 says a failed phase stops
the sequence. The account holder decided to open the holdout all the same. What it tests is a
hypothesis formed after development: the replay profits although 1A fails.
[`HOLDOUT_PROTOCOL.md`](HOLDOUT_PROTOCOL.md) sets out the whole procedure and was reviewed by
three independent reviewers before the code was tagged `holdout-v1`. What it changes or adds:

- *Two verdicts.* "As registered": 1A, 1B and the three phase 2 marks all met on the holdout.
  "Amendment 6": the three phase 2 marks alone. No pass mark in section 9 is altered.
- *Phase 2 is run on the holdout whatever 1A and 1B show there.*
- *The verdict on the three marks is given four outcomes* (pass, inconclusive, fail, not
  assessable) with exact definitions, and a pass must clear four gates to count in full: profit
  on offers real traders also took, a test on whole weeks, profit without the best day, and
  profit had the book leaned the other way on the dollar.
- *The pairs Kalshi first listed in December* are run and reported apart, as section 7.3
  already required.
- *Eight weekly ladders of 25 December that Kalshi has not settled* are left out and reported
  later as an addendum, with nothing recomputed.
- *Secondary questions* suggested by development are written down with the result that counts
  as repeated, before the holdout is opened.
- *The holdout is not earlier than the scanner*, which was written on 24 to 27 December. This
  was always true and the plan did not say it.

## References

- Bailey, Borwein, López de Prado and Zhu (2017), "The probability of backtest overfitting", *Journal of Computational Finance*.
- Bailey and López de Prado (2014), "The deflated Sharpe ratio", *Journal of Portfolio Management*.
- Benjamini and Hochberg (1995), "Controlling the false discovery rate", *Journal of the Royal Statistical Society B*.
- Brier (1950), "Verification of forecasts expressed in terms of probability", *Monthly Weather Review*.
- Bröcker and Smith (2007), "Increasing the reliability of reliability diagrams", *Weather and Forecasting*.
- Bürgi, Deng and Whelan (2025), "Makers and takers: the economics of the Kalshi prediction market", working paper.
- Diebold and Mariano (1995), "Comparing predictive accuracy", *Journal of Business and Economic Statistics*.
- Gneiting and Raftery (2007), "Strictly proper scoring rules, prediction, and estimation", *Journal of the American Statistical Association*.
- López de Prado (2018), *Advances in Financial Machine Learning*, chapter 7 (purged cross-validation).
- Murphy (1973), "A new vector partition of the probability score", *Journal of Applied Meteorology*.
- Patton (2011), "Volatility forecast comparison using imperfect volatility proxies", *Journal of Econometrics*.
- Politis and Romano (1994), "The stationary bootstrap", *Journal of the American Statistical Association*.
