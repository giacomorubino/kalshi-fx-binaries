# Holdout protocol

How the second half of the history is opened. Written, reviewed by three independent
reviewers and committed before any contract in it has been scored. It adds to
[`TEST_PLAN.md`](TEST_PLAN.md) (section 7, phase 3) and changes none of its pass marks. Where
it departs from the plan it is recorded there as amendment 6.

## 1. The question

Does what the development period showed hold on weeks the test code has never scored?

Development (ladders settling 8 September to 29 October 2026) gave a mixed picture: 1A failed,
1B passed, and the trading replay made 24.5% on the dollars it paid. All of that comes from the
weeks the test code was built and debugged on.

Two things about this run are said plainly at the start.

- **Under the plan as first registered, the model has already failed.** The plan says a phase
  that fails stops the sequence, and 1A failed on development. The holdout therefore tests a
  hypothesis formed after development: *the replay profits although 1A fails*. Both verdicts
  are reported (section 6).
- **The holdout is not earlier than the strategy.** The scanner was written on 24 to 27
  December, after these weeks had happened (section 4). The holdout is unseen by the test code.
  It is not unseen by the people who wrote the scanner.

The holdout can be opened once, so everything that could be decided in advance is decided here.

## 2. What is frozen

- **The scanner.** `scripts/fx_scan.py`, `src/fx_pricer.py` and `config.json` are unchanged
  since the tag `backtest-v1`. `preflight` checks this with `git diff`.
- **The test code.** Everything is run from the tag `holdout-v1`. `scripts/bt_holdout.py open`
  refuses to run unless `scripts/`, `src/`, `tests/` and `config.json` are identical to that
  tag and the working tree is clean. Random seeds are fixed in the code and `PYTHONHASHSEED`
  is set to 0.
- **The data.** `scripts/bt_holdout.py inputs` records the SHA-256 of the contract table, the
  results file, the configuration, the pinned copy of the settlement feed's hours and every
  build file, and a hash of the name and size of every order book, trade and LSEG file, in
  [`HOLDOUT_MANIFEST.json`](HOLDOUT_MANIFEST.json). The tag and the manifest are pushed to
  GitHub before the holdout is opened, and `open` refuses to run if any input has changed.
- **The numbers that count.** Section 6.

## 3. The data

| | |
|---|---|
| Period | ladders settling 1 November to 25 December 2026 |
| Ladders | 698 in 27 pairs |
| **Primary set** | the 12 pairs traded throughout development: 471 ladders (375 daily, 96 weekly), 38 settlement days in 8 weeks, 56,932 scans |
| New pairs | 15 pairs Kalshi first listed on 1 December: 227 ladders, 20,628 scans |
| Settlement times | 10am and 5pm New York (15:00 and 22:00 UTC after the clocks changed; 14:00 and 21:00 in development) |

The scan counts come from the calendar. No holdout build existed when this was written.

Every primary number is computed on the primary set. Phase 1 uses eleven of the twelve pairs,
as it did in development (USD/INR has no quote near settlement). The new pairs are built,
traded and scored separately with the same code (`--set new`) and reported as a secondary
result. From 1 December the hour-of-day profile the scanner uses is averaged over every ladder
open at the time, new pairs included, so primary fair values depend slightly on them. That is
how the live scanner behaves.

**Eight ladders Kalshi has not settled.** The weekly ladders of 25 December for GBP/USD,
USD/BRL, USD/CHF, USD/INR, USD/JPY, USD/MXN, USD/NOK and USD/SEK (160 contracts) had no result
when the store was built. The results were fetched again on 28 December with a script that
compared the contract table before and after, column by column: nothing changed. Kalshi still
lists all 160 as closed, with no result, no settlement rate and no settlement time. The other
three weekly ladders of that day were settled that evening.

- Fills in these 160 contracts are left out of every table: they are neither a profit nor a
  loss and their dollars are not counted. Their number and dollars are printed.
- They leave P2's numerator and denominator, P3 and the fill and dollar counts alike. P1 still
  divides by 38 days.
- The list is fixed by the hashed contract table, so they stay out even if Kalshi settles them
  before the run.
- When Kalshi settles them they are reported once, as an addendum labelled as produced after
  the results. No verdict or gate is recomputed.

This removes eight of the eleven primary weekly ladders of the last Friday. Week 8 is thin.

## 4. What is already known about the holdout period

No forecast or trade in it has been scored. These have touched it:

1. **Input checks (phase 0).** The quality of LSEG quotes, the overnight-volatility rebuild,
   spot coverage and the gap between LSEG's rate and Kalshi's settlement rate were measured on
   holdout dates. The last read settlement rates on 544 holdout ladders, as a gap against LSEG
   only, never against a strike.
2. **Store checks.** Every contract's result was checked for consistency with its settlement
   rate, mechanically, across the whole store. Only counts were printed. Nobody has seen a
   holdout win rate by price, side or pair.
3. **Two days of live operation.** The scanner was written on 24 to 27 December with that
   week's markets on screen. The replay was checked against the live scanner's log for 24 and
   25 December and one real fill of 24 December was used to check the fill simulator.
4. **The quote filter.** The rule that ignores a stale or very wide volatility quote was added
   on 28 December because of one seen live on 27 December, a holiday. It is in the frozen
   scanner and bears on holiday dates in the holdout.
5. **The account's own trading.** One automated trade settled inside the holdout (USD/CAD,
   24 December). The manual trading was all in September.
6. **Development results**, which shaped the secondary questions and the gates below. No
   scanner rule and no pass mark was changed because of them.
7. **The path of exchange rates over these weeks is known** to the account holder, who lived
   through it. Development's profit leaned on the dollar's direction. The analyst running the
   test has not looked at the direction of any holdout rate.
8. **The settlement feed's hours.** The replay uses one copy of Pyth's schedule, taken on 28
   December (all four copies cached since 24 December are identical). It lists closures for 24,
   25 and 31 December and 1 January. What a live scanner would have been served in November
   is not known.

**Where the scanner's settings came from.** None was estimated from data.

| Setting | Set | How |
|---|---|---|
| Minimum edge 4c, pricer allowance 2c, quarter Kelly, the trade, probe and exposure caps | 24 to 27 December | judgement, round numbers, agreed with the account holder |
| Tier rules, maker-curve test, stale-quote rules | 24 to 27 December | judgement, watching that week's books |
| Volatility quote filter (12 market hours, gap no wider than the midpoint) | 28 December | after one bad quote seen on 27 December |
| Pricer: digital off the smile, variance clock | September, revised 24 to 27 December | checked against eight Bloomberg reference prices in September |
| Hour-of-day profile, realised volatility | at each scan | computed from the 90 days before that scan |
| Holiday table | 24 to 27 December | 25 December and 1 January only |

The order-book history was bought on 27 December, after the scanner was written. The tag
`backtest-v1` was made on 28 December after the filter and before the first test of any kind.

## 5. What is run, in order

1. *Done before the tag.* The fetch of missing results (section 3). `preflight` (section 10).
   A development rerun on the final code (section 10).
2. Tag `holdout-v1`. Push.
3. **Builds, which read no outcome.** `bt_phase1.py build --period holdout`, the same with
   `--shift-hours 24` and with `--swap`, and with `--set new`. `bt_phase2.py build --period
   holdout`, and with `--set new`.
4. `bt_holdout.py inputs`. Commit and push the manifest.
5. **Rehearsal** (section 10): `bt_holdout.py rehearse`. Commit and push its record.
6. **Opening**: `bt_holdout.py open`, one unattended sequence. The fills and their outcome-free
   checks come first, for both sets of pairs (`trade`, `starts`, `check`). Nothing is scored
   until every check has passed. Then `bt_phase1.py score` and `placebo`, `bt_phase2.py score`
   and `realism`, and the same for the new pairs (no placebo for them).
7. Commit and push the manifest with the output hashes, and the write-up.

"Opened" means the start of the first step that settles a holdout fill or scores a holdout
forecast on real outcomes. `open` refuses to run a second time (section 11).

## 6. The numbers that count

Unchanged from section 9 of the plan, on the primary set, live rules, fixed $20 stake.

| | Number | Pass |
|---|---|---|
| P1 | Profit per settlement day after fees | positive, and the one-sided 95% lower bound above zero |
| P2 | Profit realised over profit the scanner expected | at least 0.5 |
| P3 | Profit per dollar, scanner less "buy the favourites" as written | positive, 90% interval excludes zero |
| 1A | Variance of standardised moves, 6 hours before settlement | between 0.8 and 1.25, 90% interval includes 1 |
| 1B | Brier score, model less Kalshi midpoint, one contract per ladder, 6 hours before | negative, 90% interval excludes zero |

Exact definitions:

- **P1** is total profit divided by 38. A day with no fill counts as zero. The bound is the 5th
  percentile of 5,000 averages of days drawn with replacement.
- **P2** is one ratio: the sum of realised profit over the sum of expected profit. A fill's
  expected profit is contracts times the model's probability at the scan under its central
  inputs (not the worst case), less the cost actually paid and the fee. If the expected sum is
  zero or below, P2 is not met.
- **P3** resamples the same days for both legs.
- The 1B and P3 marks are kept as first written although development showed each is the easier
  of two versions (they count placeholder quotes). The stricter versions are reported beside
  them.

**Two verdicts are reported.**

1. **As registered**: met only if 1A, 1B, P1, P2 and P3 are all met on the holdout.
2. **Amendment 6**, on P1 to P3:
   - *Not assessable*: under 300 fills or under $3,000 paid.
   - *Pass*: all three met.
   - *Fail*: total profit zero or below, or P2 under 0.25, or P3's point estimate zero or below.
   - *Inconclusive*: anything else.

**Four gates decide what a pass is worth.** A pass that meets all four is a *full pass*. A pass
that misses any is a *qualified pass*.

| | Gate | Why |
|---|---|---|
| G1 | Total profit is positive on fills whose offer a real trader also took later (K1) | half of development's fills, and its better half, took offers nobody is recorded taking |
| G2 | P1-W: a one-sided t-test on the eight weekly totals, 7 degrees of freedom, 5% | one Friday across dollar pairs is closer to one bet than to many |
| G3 | Total profit is positive without the best settlement day | the result should not be one day |
| G4 | Mirror profit is positive, with at least $500 paid on each side of the dollar | the result should not need the book to have leaned the right way |

*Mirror profit* is each side's dollars at the other side's return: (dollars paid on a stronger
dollar x return per dollar of weaker-dollar bets) + (dollars paid on a weaker dollar x return
per dollar of stronger-dollar bets). It is the result had the book leaned the other way.
Development's was about +$5,900 against +$8,047 real on those two books.

**The account panel** is printed under the verdict. K1 and K2, not P1, estimate what the
account can expect.

- **K1**: P1 to P3 on fills whose offer a real trader also took later.
- **K2**: the live sizing on a $100 account started on each of the eight Mondays and run to the
  end of the period: fills, dollars, profit per week (lowest, middle, highest) and the largest
  fall from a peak.
- **Planning figure**: the one-sided 95% lower bound of return per dollar on K1 fills, times
  the dollars paid on such fills per week in the last four weeks. The holdout's own estimate
  and interval are reported whatever the verdict. Development's figure is not the expected
  return, and a pass makes the holdout's own figure too high as well.

**What follows from the verdict.** This is the default. It stands unless the account holder
amends it in writing before the holdout is opened, and any departure after opening is logged as
a decision taken after seeing the results. The scanner and its settings are frozen until the
write-up is done, so each item is applied by the account holder afterwards, not by the test.

| State | Default |
|---|---|
| Full pass | current limits, primary pairs only; no increase in size and no deposit on the strength of the holdout |
| Qualified pass; or inconclusive or not assessable with K1 profit above zero | probe size ($5) only |
| Inconclusive or not assessable with K1 profit zero or below; or fail | automatic sending off |
| New pairs, whatever the primary verdict | probe size only; off if their own replay total (fixed $20, and K1) is zero or below; full size only after eight weekly settlements of their own |
| In every state | automatic sending off at a cumulative live loss of $25 from 28 December; a review after eight weekly settlements of forward record |

"Inconclusive" ends at that review: P1 to P3 on the forward replay alone decide.

## 7. How much the holdout can show

`python scripts/bt_phase2.py power` reads the development fills and the holdout's calendar and
nothing else. Development's daily profits less their average are the noise. A made-up holdout
is 38 of those days drawn with replacement, or eight whole development weeks, plus an edge of
a stated size; P1's test, with its own resampling inside, is applied to each of 1,500 of them.

Development: 37 settlement days, +$245.56 a day, standard deviation $575.17.

| Edge, as a fraction of development's | Per day | Days drawn singly | Whole weeks drawn |
|---|---|---|---|
| none | $0 | 3% | under 1% |
| a quarter | $61 | 11% | 7% |
| half | $123 | 36% | 36% |
| three-quarters | $184 | 80% | 87% |
| the same | $246 | over 99% | over 99% |

With noise and edge from the last three development weeks only (13 days, +$110.64 a day,
standard deviation $281.90): no edge 3% (under 1% by weeks); half of it 34% (30%); all of it
over 99%.

- An edge three-quarters the size of development's or more will very probably meet P1.
- **An edge half that size will be missed about two times in three.** An inconclusive verdict
  is a likely outcome even if a real, smaller edge exists and is not evidence of no edge.
- The table is P1 alone. The verdict needs P2 and P3 too, and a full pass needs four gates, so
  a full pass is less likely than these figures. **A qualified pass is a likely outcome even
  with a real edge and is not evidence against one.**
- The false-pass figure is about 3% if days are independent and no edge means development's
  noise re-centred. Under a persistent move in the dollar with a book that leans, it is
  understated by an unknown amount. Gates G2 and G4 exist for that reason.
- If the edge and the noise shrink together (fewer dollars to deploy), the figures are
  unchanged. If the holdout is noisier, the test is weaker than shown.

## 8. Secondary questions, stated with their direction

Development suggested these. Each is written with the result that counts as "repeated". None
has a pass mark and none enters the verdict. They are not counted up: some repeating is bad
news. A comparison in which either group has under $500 paid is "not assessable".

**An interval test**

| | Development found | Repeated if |
|---|---|---|
| R1 | Inside a day the rate moved less than the model said (0.58 at 6 hours) | the 6-hour variance is below 1 and its 90% interval excludes 1 |

**Sign tests** (each would hold half the time by chance)

| | Development found | Repeated if |
|---|---|---|
| R3 | The model beat Kalshi's midpoint on quotes no wider than 20c (-0.0116) | that difference is negative |
| R5 | Weekly ladders returned more per dollar than daily | the same ordering |
| R6 | Offers changed since the last scan beat offers unchanged for over an hour | the same ordering of return per dollar |
| R7 | Cheap contracts carried the profit | return per dollar on fills under 30c exceeds that on fills over 70c |
| R8 | Real traders who bought at 10c to 50c made money; at 70c to 90c they lost | the same two signs |
| R11a | Bets on a stronger dollar won more often than the model said | the same side wins more often than the model said |
| R11b | (not found: the weaker-dollar book lost) | return per dollar is positive on both sides |
| R13 | The scanner beat every coin that chose its side | it beats at least 95% of 1,000 coins |
| R14 | (new) | the scanner's return per dollar exceeds real takers' in the same ladder and 10c price band, weighted to the scanner's dollars |

**Non-rejections** (small samples satisfy these easily)

| | Development found | Repeated if |
|---|---|---|
| R2 | Three days out the model's spread was about right (1.12) | the 72-hour 90% interval includes 1 |
| R4 | Both placebos lost to Kalshi's price | neither placebo difference is negative |
| R9 | An order five minutes late kept 91% of the profit | it keeps at least 80% (asked only if P1 is met) |
| R10 | Profit did not depend on a trade meeting its own day's move | the real profit is matched or beaten by at least 10% of day-shuffles |

**Reported, no prediction**

- R12: per week, dollars paid, fills, ladders with a fill, profit and return per dollar; the
  first half of the weeks against the second; settlement days with no fill. The opportunity is
  called *thin* if the second half averages under 10 fills or under $200 a week, and the
  forward expectation quoted is then the second half alone.
- First touch: P1 to P3 keeping, per ladder, only the fills from the first scan that filled
  anything there. A quoting firm that reprices after being hit leaves only these.
- Markout from midpoint to midpoint at 5, 30 and 60 minutes, beside the markout against the
  price paid (which is mostly half the spread).
- The lean of the book, (stronger - weaker) / (stronger + weaker) in dollars, per week.

## 9. Parts of the record, fixed in advance

P1 to P3 are also shown on these. None replaces the headline.

- without USD/SEK and USD/NOK, where the development replay bought over 40% of real volume;
- without the weeks of US Thanksgiving and Christmas (settlements 23 to 27 November and 21 to
  25 December);
- without 24 and 25 December (section 4, point 3);
- weekly ladders only, and daily ladders only;
- $5 and $50 stakes; the other nine runs of the fixed ten;
- the new pairs, with their own verdict line.

## 10. Checks and the rehearsal, before the real run

**Outcome-free checks.** `bt_phase2.py preflight`: the scanner's files unchanged since
`backtest-v1`; the pairs with development ladders are exactly the primary list and every other
pair first lists on or after 1 December; every primary settlement at 10am or 5pm New York; 38
settlement days; every order-book file readable, starting from a snapshot, never crossed or
negative; no contract without a strike definition; no clock call in the scanner functions the
replay uses or in the pricer; the pinned copy of the feed's hours on file. The builds count
every input the stores could not supply (a missing LSEG file, missing history statistics, a
scan with a book but nothing priced) by pair.

**Development reproduced on the final code.** Phase 1 development rebuilt in full and compared
for exact equality with the build on file, then scored (0.576 and -0.0286). Phase 2: one
ladder in five rebuilt and every candidate of all nine signal sets, and every priced contract
row, compared for exact equality; then `trade`, `starts`, `check`, `score` and `realism` rerun
in full (3,995 fills, $37,096.45, +$9,085.55). A full phase 2 rebuild was not done: it takes
an hour, and the one-in-five rebuild is the test that the build is deterministic.

**The rehearsal.** A fault found after seeing real results is a temptation: afterwards nobody
can know whether it would have been looked for had the results been different. So every
scoring step is first run with `--blind`, which gives each ladder an invented settlement rate
(a seeded random draw near the middle of its strikes), derives results from it, and keeps a
blank wherever the real result is blank.

- The rehearsal runs unattended into a log that is not read. `bt_holdout.py rehearse` shows
  only each step's exit code and the pass or fail lines of the outcome-free checks.
- Its fixed-stake fills, dollars and expected profit are real holdout facts, since a fill does
  not depend on how a contract settles. They are not looked at.
- Tables built from real prices after a real fill or forecast (markout, the price-drift test,
  the volatility race) are not computed in a rehearsal.
- Rehearsal files have their own names and carry a flag; a scoring step refuses a file whose
  flag does not match the run. Both scripts refuse to start if the rehearsal switch is set in
  the environment without the flag.
- Any code change after the first rehearsal needs a new tag, a logged diff, a failing
  outcome-free check to justify it, and a full repeat of the rehearsal. The list of fixes closes
  before the holdout is opened.

`open` refuses to run without a clean rehearsal on the same tag and the same inputs.

**During the real run**, `check` runs before anything is scored: every fill after its scan and
before its contract closes; every scan on a quarter hour and none while FX is shut; no fill
above its limit; fees exact; the fixed stake never exceeded; pairs and dates belong to the set
being run; every fill settles on one of the period's days; every fill's profit recomputed from
side, contracts, cost, fee and result; 40 sampled fills confirmed by a separate slow replay of
the raw file; and **fixed-stake fills and benchmark fills identical to the rehearsal's** on
every column that does not depend on an outcome. A missing rehearsal file fails the check.

## 11. If something goes wrong after the holdout is opened

- A step is run again only for a fault shown by a check that does not depend on outcomes, or a
  crash. "The result looks odd" is not a fault.
- A fix is a minimal diff under a new tag, proven on the rehearsal files first.
- `open` runs again only with `--rerun "<reason>"`. It refuses otherwise if a sentinel file,
  a run in the manifest, a real output or the run log exists.
- Both results are reported and logged, and **the less favourable verdict stands**.
- No pass mark, gate, pair set, stake, period or exclusion is changed after opening.
- Any table not listed here that is added afterwards is labelled as looked at after the results.

## 12. How the statistics are done

- **The unit is the settlement day**, as the plan fixed: intervals come from resampling whole
  days (5,000 draws, fixed seed), never single trades. Because days inside a week share one
  path and one Friday carries most of a week, the calendar-week versions are printed beside
  them: weeks drawn with replacement, and the t-test of G2 (also without the last week; the
  version with every week counts).
- **Every mark is a one-sided 5% test in effect**: the lower end of a 90% interval is the 95%
  bound.
- **Three marks, all required.** P2 and P3 are close to implied by P1, so the chance of a false
  pass is P1's and no better.
- A studentised bootstrap bound is printed beside the percentile bound for P1.
- **Secondary tables** are descriptive. Where a table tests many groups, the false-discovery
  correction of Benjamini and Hochberg is applied at 10%.
- **Development and holdout are reported side by side**, every number. They are not pooled.
- **The ten runs.** Only the live rules are the test. The other nine are reported, with the
  deflated Sharpe ratio and the probability of backtest overfitting as before.

## 13. What the holdout cannot show

- It shares the replay's assumptions: an order gets what the recorded book showed a minute
  later, and the quoting firm never reacts. Only live trading tests those.
- **The fill simulator has only ever been checked on offers a real trader took** (the account's
  own 15 fills). It has never been checked on offers nobody took, which were half of
  development's fills and the more profitable half. That is why K1 is a gate.
- **The headline book cannot be had in aggregate.** In development it bought 8% of everything
  that traded and 93% in one pair.
- **One Friday across dollar pairs is one bet.** The sample is nearer eight than 38, two of the
  eight are holiday weeks, and most of the last one is unsettled.
- P2's "expected" comes from a model that failed 1A.
- It follows development directly in time. A condition that lasted from September to December
  and then ended would pass here and fail next year.
- It says nothing reliable about pairs with a few weeks of history. The live account's open
  positions on 28 December are all in such pairs, several with poor inputs (spot fresh near
  settlement between 19% and 82% of the time).
- Without the stopping rule in section 6 the forward record would be judged by eye each week.

## 14. Review

Three reviewers with different briefs read the draft before the tag: a statistician (the
verdict rule, power, the unit of resampling, open choices), an auditor who read the test code
(look-ahead, the rehearsal, procedure), and a trader (whether a pass would mean what it will be
taken to mean). Each returned objections; each was answered; each signed off on conditions,
all of which are in this text. The record:

**Changed because of the review**

| Objection | From | Change |
|---|---|---|
| Dropping 1A from the verdict changes the decision rule after seeing which mark failed | statistician | amendment 6; two verdicts reported (sections 1 and 6) |
| "Fail" needed only a loss while "pass" needed a 95% bound; small or odd results were undefined | statistician | fail widened, "not assessable" added, P1 to P3 defined exactly |
| The holdout is unseen by the test code but not earlier than the strategy; the path of rates is known | statistician | sections 1 and 4 reworded; table of where each setting came from |
| Days in a week are not independent; eight Fridays carry the mean | statistician, trader | gate G2; calendar weeks everywhere |
| The rehearsal shows the real fills, and so lets the result be guessed | statistician | rehearsal log not read; only exit codes and checks shown |
| The rehearsal printed tables built from real prices | auditor | not computed in a rehearsal |
| The rehearsal switch and the file names were controlled separately | auditor | start-up guard; flag written into every file |
| Nothing enforced or recorded "once" | auditor | `bt_holdout.py`: tag, clean tree, manifest of hashes, sentinel, one unattended sequence |
| The fetch of missing results was not proven harmless | auditor | before-and-after comparison; result in section 3 |
| No proof the changed test code still reproduces development | auditor | section 10; a full phase 2 rebuild declined, one ladder in five rebuilt |
| The feed-hours file could change between steps | auditor | one pinned copy, hashed |
| A void counted as a win; the void path was never rehearsed | auditor | win means result equals side; blanks kept in the rehearsal |
| Missing inputs fell back silently | auditor | counted by pair in the build |
| "Weeks" in the code were five consecutive days | auditor | calendar weeks |
| The equality check passed when the rehearsal file was missing; `open` did not need a rehearsal; one lock on "once"; scores came before checks | auditor, second round | all four fixed |
| A pass on a book the account cannot hold would license full-size trading | trader | account panel K1, K2; gates; the default actions |
| A pass driven by a one-way dollar trend would not be recognised | trader | mirror profit, gate G4, lean by week |
| A verdict on 12 pairs would govern 15 untested ones | trader | new pairs have their own default |
| A fine return on almost nothing to deploy | trader | R12 and the "thin" rule |
| R11 was nearly certain to be true; the count of twelve had no meaning | statistician, trader | R11a and R11b; grouped by kind; no count |
| The estimate after a pass is itself too high | statistician | planning figure |
| Excluding unsettled ladders leaves a second look when they settle | all three, second round | section 3: addendum only, nothing recomputed |

**Declined, with the reason**

| Proposal | From | Reason |
|---|---|---|
| Require profit on both sides of the dollar | statistician | it tests for the absence of a trend, not for an edge, and development fails it. Replaced by mirror profit, which the statistician accepted |
| Do not tag until all 160 contracts have results | statistician | Kalshi has not settled them; section 3 |
| A full phase 2 rebuild of development | auditor | an hour; one ladder in five rebuilt exactly, accepted |
| Share of tickets the small account skipped for cash or caps | trader | not readable from the frozen ticket code; K2's fills and dollars show the same constraint, accepted |
| Markout beside the change in model fair value | trader | needs the model re-priced at every later instant, which the build does not store; accepted |
| A stratified check of scan-time books | auditor | the fast book lookup is tested against the slow replay on 882 books across random files of the whole store |
