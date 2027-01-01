# Trade Log

Complete chronological record of **every FX order placed**, including partial fills
and orders that never filled. Cancelled and unfilled orders are recorded because
the gap between intended and achieved size is the single most important fact in
this cycle (see [`STRATEGY.md`](STRATEGY.md#known-execution-constraint-liquidity-not-direction)).

All times UTC. Fills are reconciled against `data/fills.csv`, exported directly
from the Kalshi API. Prices are in cents of a $1.00 contract.

Scope: FX contracts. Other markets traded on the same account are not part of
this record.

---

## Cycle 1 — expiry Friday 25 September 2026, 21:00 UTC (5:00pm ET)

Starting capital **$85.00**. All contracts settle on the pair's opening
candlestick at 5:00pm ET.

### Orders

| # | Time (UTC) | Market | Side | Ordered | Limit | Filled | Fill px | Fee | Type | Outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 22-09 03:19:17 | USDCHF >0.825 | NO | 52 | 19c | **52** | 14c | $0.4383 | taker | filled better than limit |
| 2 | 22-09 03:19:35 | USDCHF >0.831 | NO | 25 | 40c | **25** | 39c | $0.4164 | taker | filled |
| 3 | 22-09 ~03:24 | USDCHF >0.829 | NO | 33 | 30c | 0 | — | — | maker | cancelled, repriced to 34c |
| 4 | 22-09 ~03:24 | USDCHF >0.825 | NO | 52 | 19c | **15.71** | 19c | $0.00 | maker | partial, 36.29 cancelled |
| 5 | 22-09 ~03:24 | USDCHF >0.833 | NO | 25 | 40c | 0 | — | — | maker | cancelled 22-09 22:19 |
| 6 | 22-09 ~03:34 | USDCHF >0.829 | NO | 33 | 34c | 0 | — | — | maker | cancelled 22-09 22:19 |
| 7 | 22-09 06:57:57 | GBPUSD >1.337 | YES | 31 | 32c | **31** | 32c | $0.00 | maker | filled overnight, free |
| 8 | 22-09 06:57:57 | GBPUSD >1.339 | YES | 38 | 26c | **38** | 26c | $0.00 | maker | filled overnight, free |
| 9 | 22-09 ~03:43 | GBPUSD >1.341 | YES | 71 | 14c | 0 | — | — | maker | cancelled 22-09 23:14 |
| 10 | 22-09 22:54 | USDSEK >9.807 | YES | 214 | 14c | 0 | — | — | maker | cancelled, repriced to 16c |
| 11 | 22-09 22:56:39 | USDSEK >9.807 | YES | 187 | 16c | **25** | 16c | $0.2352 | taker | **only 25 available**; 162 cancelled |
| 12 | 22-09 23:19:46 | USDBRL >5.091 | NO | 150 | 13c | **25** | 13c | $0.1980 | taker | barbell leg A |
| 13 | 22-09 23:21:37 | USDBRL >5.101 | YES | 25 | 16c | **25** | 16c | $0.2352 | taker | barbell leg B — rebalance |
| 14 | 22-09 ~23:21 | USDBRL >5.091 | NO | 124 | 13c | 0 | — | — | maker | cancelled 22-09 23:30 |
| 15 | 22-09 ~23:21 | USDBRL >5.101 | YES | 124 | 13c | 0 | — | — | maker | cancelled 22-09 23:30 |
| 16 | 23-09 02:47:59 | GBPUSD >1.335 | YES | 100 | 20c | **1** | 20c | $0.0112 | taker | **1 contract offered** |
| 17 | 23-09 02:50:19 | GBPUSD >1.335 | YES | 99 | 21c | **16** | 21c | $0.1859 | taker | 83 cancelled |

**Ordered: ~480 contracts. Filled: 253.71 (53%).**

### Order-by-order notes

**#1–2 — USDCHF entries (taker).** Both crossed the spread and filled below the
stated limits. These were the only orders placed before any book analysis; both
paid taker fees totalling $0.85, which is 4.2% of the $20.01 deployed on the
pair. Expensive, and the reason maker-first became the default.

**#3–6 — the abandoned USDCHF ladder.** Four maker bids placed inside the spread
at 19c to 40c. USDCHF then moved sharply away; within 19 hours these bids sat
**35c to 51c below the market** — dead orders that would only fill on a crash.
All cancelled. Order #4 filled 15.71 of 52 as a maker at zero fee before drifting
out of range, bringing the >0.825 position to 67.71 contracts at a 15.16c
average.

**#7–8 — GBPUSD (maker, free).** Placed inside the spread and filled overnight at
the exact limit prices with **$0.00 in fees** — the clearest demonstration of the
maker-first rule working. Both positions subsequently went to near-zero and
expired worthless. Good execution, losing position: the two are independent.

**#10–11 — USDSEK, the cycle's critical trade.** Intended size ~$30 (214
contracts at 14c). At 14c nothing filled. Repriced to 16c to cross; **only 25
contracts existed at or below 16c** and the fill stopped there. The remaining 162
were cancelled. This position settled at $25.00 for **+519% on $4.00 deployed** —
at the intended size it would have paid ~$214. Constraint was liquidity, not
thesis.

**#12–13 — the USDBRL barbell, and a legging failure.** Both legs were priced at
13c to give a 26c pair cost. Leg A (#12) crossed and filled 25; leg B, sent 0.6
seconds later, **did not fill** — the market maker lifted its quote from 13c to
16c immediately after being hit on the sister strike. This left a naked 25-lot
directional position rather than a hedged barbell.

Resolved by paying the 16c offer (#13) to restore 25/25 balance. Cost of the
legging failure: **3c per pair** (29c actual vs 26c intended). The correct trade
— completing the structure rather than carrying unintended directional risk.

**#14–15 — matched remainders.** 124 pairs left resting at 13c/13c, deliberately
equal so any fill would preserve balance. Neither filled; the maker had repriced
both strikes upward (asks 20c and 24c). Cancelled to avoid the risk of an uneven
later fill re-breaking the structure.

**#16–17 — GBPUSD >1.335, a bad entry.** A $20 order at 20c found **exactly one
contract** offered; repricing to 21c took 16 more. Total filled: 17 of 100, for
$3.56. The prevailing YES bid was 2c against a 20.94c average entry — i.e. this
lifted a stale, isolated offer roughly ten times the standing bid. The strike sat
0.002 below an existing position already marked at 4c, so this added to a thesis
the market had already repriced to near-zero. **Recorded as a mistake**: see
[`docs/LESSONS.md`](docs/LESSONS.md).

### Resulting positions and settlement

USDBRL settled **above 5.101**; USDCHF settled **above 0.825 but below 0.831**;
GBPUSD settled **below 1.335**; USDSEK settled **above 9.807**.

| Position | Side | Qty | Avg entry | Cost | Result | Payout | Fees | Net |
|---|---|---|---|---|---|---|---|---|
| USDSEK >9.807 | YES | 25 | 16.0c | $4.00 | **WIN** | $25.00 | $0.24 | **+$20.76** |
| USDBRL >5.101 | YES | 25 | 16.0c | $4.00 | **WIN** | $25.00 | $0.24 | **+$20.76** |
| USDCHF >0.831 | NO | 25 | 39.0c | $9.75 | **WIN** | $25.00 | $0.42 | **+$14.83** |
| USDBRL >5.091 | NO | 25 | 13.0c | $3.25 | LOSS | $0.00 | $0.20 | −$3.45 |
| GBPUSD >1.335 | YES | 17 | 20.9c | $3.56 | LOSS | $0.00 | $0.20 | −$3.76 |
| GBPUSD >1.339 | YES | 38 | 26.0c | $9.88 | LOSS | $0.00 | $0.00 | −$9.88 |
| GBPUSD >1.337 | YES | 31 | 32.0c | $9.92 | LOSS | $0.00 | $0.00 | −$9.92 |
| USDCHF >0.825 | NO | 67.71 | 15.2c | $10.26 | LOSS | $0.00 | $0.44 | −$10.70 |
| **Total** | | **253.71** | | **$54.62** | **3W / 5L** | **$75.00** | **$1.72** | **+$18.65** |

Settlement timestamps: `2026-09-25T21:35:38Z` (USDSEK), `21:40:48Z` (USDCHF,
GBPUSD), `21:40:58Z` (USDBRL).

### Cycle outcome

| | |
|---|---|
| Capital deployed | $54.62 |
| Gross payout | $75.00 |
| Fees | $1.72 |
| **Realised P&L** | **+$18.65** |
| Return on deployed capital | **+34.2%** |
| Account | $85.00 → **$103.66** (**+21.9%**) |
| Hit rate | 3 of 8 (38%) |

Profitable at a sub-40% hit rate because average winning entry was 23.7c against
a $1.00 payout. Full attribution in [`PNL.md`](PNL.md).

---

## Cycle 2 — expiry Monday 28 September 2026

One new instrument type: **daily range buckets** on EUR/USD and USD/JPY, settling
10:00 EDT. These are ranges rather than above/below contracts.

### Orders

| # | Time (UTC) | Market | Side | Ordered | Limit | Filled | Fill px | Fee | Outcome |
|---|---|---|---|---|---|---|---|---|---|
| 18 | 26-09 17:37 | EURUSD 1.13600–1.13799 | YES | 200 | 10c | **100** | 10c | $0.6300 | depth-capped; 100 cancelled |
| 19 | 26-09 17:37 | EURUSD 1.14000–1.14199 | YES | 153 | 13c | **100** | **12c** | $0.7392 | filled 1c better; 53 cancelled |
| 20 | 26-09 17:37 | EURUSD 1.14600–1.14799 | NO | 22 | 90c | 0 | — | — | ask moved 90c→94c; cancelled |
| 21 | 28-09 01:2x | USDJPY 158.500–158.749 | YES | 50 | 4c | **50** | 4c | $0.1344 | took all 4c depth |
| 22 | 28-09 01:2x | USDJPY 158.500–158.749 | YES | 88 | 5c | **88** | 5c | $0.2926 | took all 5c depth |
| 23 | 28-09 01:2x | USDJPY 156.499 or below | NO | 15 | 87c | **15** | 87c | $0.1188 | waterfall remainder |
| — | — | USDJPY 157.250–157.499 | NO | — | 86c | — | — | — | skipped: $0.55 left < 86c |
| 24 | 28-09 01:4x | USDJPY 158.250–158.499 | YES | 40 | 10c | **40** | 10c | $0.2520 | all remaining cash |

**Ordered: 568 contracts. Filled: 393 (69%).** Every fill was taker.

### Order-by-order notes

**#18–20 — EUR/USD range buckets.** First use of range contracts: 15
mutually-exclusive 20-pip buckets, `KXEURUSD-26SEP2810-B<centre>`. All three
limits sat exactly at the ask.

Depth was **100 contracts per bucket**, with the next offers at 78c and 84c — so
#18 and #19 capped at $10.00 and $12.00 against a $20 target, and #19 filled a
cent better than the limit.

**#20 failed the same way the barbell's second leg did in cycle 1:** the book
repriced between the depth check and the order landing (NO ask 90c → 94c). The
risk/reward also deteriorated sharply — at 90c the trade risks 90c to make 10c
(9:1, breakeven 90.2%); at 94c it is 15.7:1 and needs a 94.2% win rate. Not
crossed; cancelled.

*Book observation:* the 15 bucket asks summed to **225c** and the bids to **38c**
for a set of mutually-exclusive, exhaustive outcomes that must total 100c. A
coherence violation of that size across the whole ladder is the clearest
no-maker signature yet recorded.

**#21–23 — USD/JPY range buckets, waterfall allocation.** Event
`KXUSDJPY-26SEP2810`, 15 buckets settling 10:00 EDT, quoted 1–5c wide — a
maker was present. Placed Monday 01:20 UTC with a **$20 budget**,
allocated by an explicit rule: fill trade 1 at 4c then 5c to the limit of
available depth, pass the remainder to trade 2, then trade 3.

Trade 1 (YES 158.500–158.749) had exactly 50 offered at 4c and 88 at 5c, next
offer 6c — all 138 taken for $6.40 (avg 4.64c). The $13.60 remainder bought 15
NO on "156.499 or below" at 87c. Trade 3 was skipped with $0.55 left.
**Deployed $19.45 + $0.55 fees = $20.00 exactly.**

Consequence of the rule worth stating: depth on the #1-ranked trade capped it at
$6.40, so **65% of the budget landed on the #2-ranked contract** — a leg that
risks 87c to make 13c and needs an ~88% win rate after fees. The market prices
it at 87%. The ranking was the operator's, by edge; the fair values behind it
were not supplied and are not logged.

**#24 — the last $4.33.** YES on the adjacent bucket 158.250–158.499 at 10c,
sized to the cash all-in: 40 contracts = $4.00 + $0.25 fee.
(43 contracts would have exceeded cash once the 0.63c/contract fee is included.)
150 were offered at 10c; depth was not the constraint, cash was.

USD/JPY payoff across the three legs at the 10:00 EDT open:

| USD/JPY open | Pays | Net on $23.45 |
|---|---|---|
| 158.500–158.749 | #21/22 $138 + #23 $15 | **+$129.55** |
| 158.250–158.499 | #24 $40 + #23 $15 | **+$31.55** |
| 156.500–158.249, or ≥158.750 | #23 $15 only | −$8.45 |
| ≤ 156.499 | nothing | −$23.45 |

### Resulting positions

| Position | Side | Qty | Avg entry | Cost | Fees | Settles |
|---|---|---|---|---|---|---|
| EURUSD 1.13600–1.13799 | YES | 100 | 10.0c | $10.00 | $0.63 | Mon 10:00 EDT |
| EURUSD 1.14000–1.14199 | YES | 100 | 12.0c | $12.00 | $0.74 | Mon 10:00 EDT |
| USDJPY 158.500–158.749 | YES | 138 | 4.6c | $6.40 | $0.43 | Mon 14:00 UTC |
| USDJPY 156.499 or below | NO | 15 | 87.0c | $13.05 | $0.12 | Mon 14:00 UTC |
| USDJPY 158.250–158.499 | YES | 40 | 10.0c | $4.00 | $0.25 | Mon 14:00 UTC |
| **Total** | | **393** | | **$45.45** | **$2.17** | |

No resting orders.

### Position structure — what this book actually is

**The two EUR/USD legs are mutually exclusive.** One bucket, one outcome; at most
one pays. Combined $22.00 for a $100 payout if either hits. Note they bracket
*around* 1.13800–1.13999, the bucket the market prices highest (13/32c against
1–2c bids elsewhere) — the modal outcome is deliberately not owned.

### Fees

**$2.17 on $45.45 = 4.8% of deployed**, against 3.1% in cycle 1. Every cycle-2
fill was taker. The driver is arithmetic: fee/premium = `0.07 × (1−p)`, so a 10c
contract pays **6.3% of premium** in fees while a 90c contract pays 0.7%. Cheap
out-of-the-money binaries — the ones this strategy targets for their payoff
asymmetry — carry the heaviest proportional fee drag.

### Pricing record

**No fair value was logged at entry for these trades either.** Prices were
specified directly and the pricer was not run — vol inputs were not available.
This is the second cycle without the data needed to validate the thesis; see
[`THESIS.md`](THESIS.md#status-what-has-and-has-not-been-demonstrated).

### Settlement — 14:00 UTC

EUR/USD opened **inside 1.13600–1.13799**. USD/JPY opened **above 156.499 but
below 158.250** — clear of the 87c leg's loss zone, short of both tail buckets.

| Position | Side | Qty | Cost | Result | Payout | Fees | Net |
|---|---|---|---|---|---|---|---|
| EURUSD 1.13600–1.13799 | YES | 100 | $10.00 | **WIN** | $100.00 | $0.63 | **+$89.37** |
| EURUSD 1.14000–1.14199 | YES | 100 | $12.00 | LOSS | $0.00 | $0.74 | −$12.74 |
| USDJPY 156.499 or below | NO | 15 | $13.05 | **WIN** | $15.00 | $0.12 | +$1.83 |
| USDJPY 158.500–158.749 | YES | 138 | $6.40 | LOSS | $0.00 | $0.43 | −$6.83 |
| USDJPY 158.250–158.499 | YES | 40 | $4.00 | LOSS | $0.00 | $0.25 | −$4.25 |
| **Total** | | **393** | **$45.45** | **2W / 3L** | **$115.00** | **$2.17** | **+$67.38** |

Settled `2026-09-28T14:01Z`. Payouts of $115.00 reconcile exactly with the exchange's settlement records.

**What decided it.** One EUR/USD bucket bought at 10c paid $100 — a 10:1 payoff
on the leg that carried the cycle. Its sister bucket, 0.004 higher, expired
worthless; the two were mutually exclusive by construction, so exactly one could
pay, and the modal 1.138–1.140 bucket between them (which paid neither) did not
print. On USD/JPY the two tail buckets ($10.40 combined) lost and the 87c leg
did its job: +$1.83 on $13.05, the low-variance ballast it was always going to
be.

**Against the pre-settlement scenario grid** (12 hours out, market-implied): this
was the second-most-likely of twelve cells, tabulated at **+$69.55 on premium
with 29.4% probability**. The modal cell (43%, −$30.45) did not occur. One
observation; recorded because the grid was drawn before the outcome, not after.

---

## Cycle 3 — December 2026 — automated scanner

From 24 December 2026 orders are chosen, sized and sent by the scanner
(`scripts/fx_scan.py`, `scripts/fx_trade.py`; see
[`docs/SCANNER.md`](docs/SCANNER.md)). Each order is logged with the model's
fair value and worst-case edge at the moment it was sent. Every order is
immediate-or-cancel: it takes what is offered at or below its limit and the rest
is cancelled at once.

33 orders to 1 January 2027, 32 filled. A signal is an edge that held under every
input tried; a probe is a small order on a quote the model could not fully stand behind.
A position built by more than one order has one result. Position-level results are in
[`PNL.md`](PNL.md).

| Time (UTC) | Contract | Side | Order | Filled | Fair value | Worst-case edge | Tier | Result |
|---|---|---|---|---|---|---|---|---|
| 24 Dec 22:33 | USDCAD weekly, above 1.433 (25 Dec) | YES | 5 @ 95c | 5 @ 95.0c | 100c | +2.7c | Probe | **WIN** |
| 27 Dec 22:01 | USDSGD daily, above 1.3000 (28 Dec) | NO | 8 @ 58c | 8 @ 58.0c | 89c | +12.0c | Probe | LOSS |
| 27 Dec 22:01 | USDSGD daily, above 1.3010 (28 Dec) | NO | 15 @ 73c | 15 @ 73.0c | 98c | +10.1c | Signal | LOSS |
| 27 Dec 22:01 | USDSGD daily, above 1.3020 (28 Dec) | NO | 10 @ 86c | 10 @ 86.0c | 100c | +4.2c | Signal | **WIN** |
| 27 Dec 22:15 | USDPLN daily, above 4.1600 (28 Dec) | NO | 6 @ 77c | 6 @ 77.0c | 100c | +9.4c | Probe | **WIN** |
| 27 Dec 22:45 | USDSGD daily, above 1.2980 (28 Dec) | YES | 3 @ 77c | 3 @ 77.0c | 97c | +2.3c | Signal | **WIN** |
| 27 Dec 23:30 | USDPLN daily, above 4.1500 (28 Dec) | NO | 5 @ 74c | 5 @ 74.0c | 96c | +3.2c | Signal | LOSS |
| 28 Dec 01:00 | USDPLN daily, above 4.1400 (28 Dec) | NO | 2 @ 62c | 2 @ 62.0c | 85c | +2.4c | Signal | LOSS |
| 28 Dec 02:45 | USDPHP daily, above 64.2000 (28 Dec) | YES | 13 @ 36c | 13 @ 36.0c | 59c | −9.1c | Probe | **WIN** |
| 28 Dec 06:00 | USDHKD daily, above 7.8400 (28 Dec) | YES | 3 @ 32c | 3 @ 32.0c | 57c | +2.6c | Signal | LOSS |
| 28 Dec 06:15 | USDHKD daily, above 7.8405 (28 Dec) | YES | 20 @ 19c | 20 @ 19.0c | 46c | +0.5c | Probe | LOSS |
| 28 Dec 14:48 | AUDUSD weekly, above 0.657 (31 Dec) | NO | 16 @ 79c | 16 @ 79.0c | 93c | +9.1c | Signal | **WIN** |
| 28 Dec 14:48 | AUDUSD weekly, above 0.655 (31 Dec) | NO | 11 @ 72c | 11 @ 72.0c | 85c | +8.2c | Signal | **WIN** |
| 28 Dec 14:48 | AUDUSD weekly, above 0.645 (31 Dec) | YES | 3 @ 72c | 3 @ 72.0c | 84c | +7.0c | Signal | **WIN** |
| 28 Dec 15:01 | AUDUSD weekly, above 0.645 (31 Dec) | YES | 4 @ 72c | 4 @ 72.0c | 85c | +8.0c | Signal | **WIN** |
| 28 Dec 17:18 | AUDUSD weekly, above 0.645 (31 Dec) | YES | 2 @ 74c | 2 @ 74.0c | 85c | +6.6c | Signal | **WIN** |
| 28 Dec 22:45 | EURUSD weekly, above 1.079 (31 Dec) | NO | 4 @ 92c | 4 @ 92.0c | 97c | +1.2c | Signal | **WIN** |
| 28 Dec 23:30 | USDCAD weekly, above 1.439 (31 Dec) | NO | 5 @ 67c | 5 @ 67.0c | 77c | +4.3c | Signal | LOSS |
| 28 Dec 23:30 | USDCAD weekly, above 1.427 (31 Dec) | YES | 7 @ 81c | 7 @ 81.0c | 92c | +5.6c | Signal | **WIN** |
| 29 Dec 02:00 | USDPHP daily, above 64.3500 (29 Dec) | NO | 17 @ 28c | 17 @ 28.0c | 40c | −6.0c | Probe | **WIN** |
| 29 Dec 02:45 | USDTRY daily, above 51.6200 (29 Dec) | NO | 67 @ 7c | 67 @ 7.0c | 18c | −7.5c | Probe | LOSS |
| 29 Dec 11:12 | USDMYR daily, above 4.1550 (29 Dec) | NO | 40 @ 11c | 40 @ 11.0c | 31c | −6.1c | Probe | LOSS |
| 29 Dec 11:12 | USDHKD daily, above 7.8355 (29 Dec) | NO | 64 @ 7c | 64 @ 7.0c | 16c | −2.3c | Probe | LOSS |
| 29 Dec 12:00 | USDIDR daily, above 18480.00 (29 Dec) | NO | 4 @ 44c | 4 @ 44.0c | 78c | −12.6c | Probe | **WIN** |
| 30 Dec 00:45 | USDTRY daily, above 51.7800 (30 Dec) | NO | 7 @ 64c | 7 @ 64.0c | 94c | +0.5c | Probe | **WIN** |
| 30 Dec 01:00 | USDMYR daily, above 4.1400 (30 Dec) | NO | 18 @ 8c | 18 @ 8.0c | 24c | +5.8c | Signal | LOSS |
| 30 Dec 01:00 | USDMYR daily, above 4.1450 (30 Dec) | NO | 13 @ 16c | none | 38c | +7.7c | Signal | not filled, the offer had gone |
| 30 Dec 01:15 | USDTRY daily, above 51.7200 (30 Dec) | NO | 6 @ 35c | 6 @ 35.0c | 58c | +5.7c | Signal | LOSS |
| 30 Dec 02:46 | USDPHP daily, above 64.1000 (30 Dec) | NO | 22 @ 21c | 22 @ 21.0c | 36c | −11.8c | Probe | LOSS |
| 30 Dec 04:01 | USDTRY daily, above 51.7200 (30 Dec) | NO | 3 @ 34c | 3 @ 34.0c | 60c | +8.6c | Signal | LOSS |
| 30 Dec 07:30 | USDMYR daily, above 4.1750 (30 Dec) | YES | 50 @ 5c | 50 @ 5.0c | 16c | −4.4c | Probe | LOSS |
| 30 Dec 08:15 | USDMYR daily, above 4.1700 (30 Dec) | YES | 9 @ 21c | 9 @ 21.0c | 40c | +7.0c | Signal | **WIN** |
| 30 Dec 08:30 | USDMYR daily, above 4.1800 (30 Dec) | YES | 28 @ 6c | 28 @ 6.0c | 21c | +7.0c | Signal | LOSS |

The first contract's observation time fell on Christmas Day, when the settlement feed
is shut. Kalshi settled on the feed's last price before the close, as its rules
state, which is what the scanner had priced.
