# Post-Mortem — Cycle 1

Honest review of the cycle ending 25 September 2026. Result was **+$18.65
(+21.9%)**, which is not by itself evidence that the process was sound. This
document separates the two.

---

## What worked

### The mutually-exclusive barbell

The USDBRL structure was the only position whose payoff was **structurally**
rather than directionally determined: one leg had to win unless the pair settled
inside a 1-pip band. Cost 29c per pair for a $1 payout.

Result: **+$17.32 on $7.25 (+239%)**, the best risk-adjusted position of the
cycle. Worth investigating whether this is systematisable — see
[`STRATEGY.md`](../STRATEGY.md#open-questions).

### Maker-first execution

Five maker fills cost **$0.00** in fees against $1.72 on seven taker fills. On an
$85 account with ~$55 deployed, fees at 3.1% of capital are a material drag and
the maker/taker distinction is one of the few fully controllable variables.

### Completing the broken barbell leg

When leg B failed to fill and left a naked directional position, paying the 16c
offer to restore 25/25 balance cost 3c per pair. That was correct: carrying
unintended directional risk to save 3c would have been a worse trade than the
one that was actually placed.

### Conservative marking

Marking at swept bids rather than mid prevented a false sense of progress. At the
peak, mid-marking claimed **+$69.74 unrealised** against a bid-sweep of
**+$43.57**; the cycle ultimately realised **+$18.65**. The conservative number
was still too optimistic, but far less wrong.

---

## What cost money

### GBPUSD concentration — −$23.56

Three legs (>1.335, >1.337, >1.339) on one directional view absorbed **43% of
deployed capital** and all three lost. They were not three positions; they were
one position in three tickers, separated by 0.004 in total.

**Fix:** treat same-pair, same-direction, adjacent-strike legs as a single risk
unit for sizing purposes.

### Adding to a losing thesis — GBPUSD >1.335, −$3.76

Placed on 23 September when the existing >1.337 leg was already bid **4c against
a 32c entry** — i.e. the market had repriced the thesis to ~4% and the new strike
sat only 0.002 away. This was an add to a position the market had already
invalidated.

Worse, the entry lifted an isolated stale offer: 1 contract at 20c and 16 at 21c,
against a prevailing bid of **2c**. The position was marked at roughly −90% the
instant it filled.

**Fix:** before adding to a strike, check the adjacent strikes already held. If
the market prices the existing leg below ~10%, adding is averaging into a
rejected thesis, not scaling a position.

### Taker fees on small size

| Position | Deployed | Fee | Fee % |
|---|---|---|---|
| GBPUSD >1.335 | $3.56 | $0.1971 | **5.5%** |
| USDCHF (both legs) | $20.01 | $0.8547 | 4.2% |

Crossing a wide spread for a few dollars of exposure is dominated by cost.
**Fix:** set a minimum position size below which crossing the spread is not
permitted.

### Legging slippage

Two barbell legs sent 0.6 seconds apart: the first filled, and the market maker
immediately repriced the sister strike 13c → 16c. Cost 3c per pair (26c intended
→ 29c actual, an **11.5% increase in cost basis**).

This is not fully avoidable — the API has no atomic multi-leg order — but it is
predictable. **Fix:** assume the second leg will be 2c to 3c worse and price the
structure's viability on that basis, rather than on both legs filling at the
quoted price.

---

## The biggest miss: liquidity, not direction

**USDSEK >9.807 returned +519% on the capital that actually filled — and 88% of
the intended position never filled at all.**

| | |
|---|---|
| Intended | 214 contracts at 14c ≈ $30 |
| Available at or below limit | **25 contracts** |
| Filled | 25 at 16c = $4.00 |
| Settled | $25.00 |
| **Realised** | **+$20.76** |
| **At intended size** | **~$214 payout, ~+$180** |

The same pattern hit GBPUSD >1.335 ($20 intended, $3.56 filled) and the USDBRL
barbell (150 pairs intended, 25 filled).

Across the cycle, **~480 contracts were ordered and 253.71 filled (53%)** — and
the unfilled portion was concentrated in the positions that turned out best.

This reframes the cycle: the constraint was not selection but **book depth**.
Kalshi weekend FX books are quoted by what appears to be a single market maker in
~25-lots per strike, which reprices immediately after being hit.

**Actions carried forward:**

1. **Estimate fillable size from the posted ladder before deciding position
   weight.** Intending $30 into a book holding $4 is not a plan.
2. **Trade during London/NY hours.** Every order in this cycle was placed with FX
   cash markets closed. Two-sided quotes and real depth are a weekday
   phenomenon.
3. **Spread across strikes to build size**, since per-strike depth is the binding
   constraint — but only where the strikes represent genuinely different views
   (contrast with the GBPUSD concentration failure above).

---

## Process failures worth recording

### Dead orders left resting

Four USDCHF bids were left resting as the market moved 35c to 51c away. They
cost nothing (resting orders reserve no collateral) but they were live orders
that would have filled on a crash, at prices reflecting a thesis already broken.
Cancelled 19 hours later.

**Fix:** review resting orders against the current book at every check-in;
cancel anything more than ~10c from the market.

### Interim P&L reporting was noise

The portfolio was reported at +$49.75, +$10.39, +$21.99, +$47.67, −$14.00 and
−$26.79 over roughly 27 hours, on a $54.62 cost basis that settled at +$18.65. A
**±$76 swing**, almost entirely quote noise on one-sided books.

At one point the three available marking conventions disagreed by **$99
simultaneously** (bid-sweep $56.50, Kalshi `portfolio_value` $94.93, mid
$128.47). On the final morning, three of eight positions had **no posted bid at
all**, making the bid-sweep mark meaningless in the other direction.

**Fix:** do not track interim P&L on illiquid binaries at high frequency. It
conveys no information and invites reacting to noise. `snapshot.py` now flags
no-bid positions explicitly and refuses to imply a single confident equity
figure.

---

## Statistical honesty

**n = 8 positions, 1 settlement cycle.** The +21.9% return is real, realised and
verifiable against exchange records. It is also **not evidence of edge.**

- Breakeven hit rate at the 23.7c average winning entry is **23.7%**; achieved
  **37.5%**. On 8 observations that difference is well inside noise.
- 88% of the best position never filled — so even the realised return is
  substantially a function of which orders happened to be hit, not of selection.
- The thesis is now documented ([`../THESIS.md`](../THESIS.md)) and a pricer
  exists, but **no per-trade fair value was logged during this cycle**, so
  predicted probability cannot be compared against realised outcome. Logging it
  is the first change for cycle 2.

What this cycle does establish: the execution mechanics work, the API integration
is correct, settlement reconciles to the cent, and the operational risks (fees,
legging, liquidity, marking) are now measured rather than assumed.
