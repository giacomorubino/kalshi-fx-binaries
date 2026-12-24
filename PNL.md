# Profit & Loss

Running realised P&L. Every figure is reconciled against the exchange's own fill
and settlement records and is reproducible with:

```bash
python scripts/export_history.py && python scripts/pnl.py
```

**Last updated:** 24 December 2026 · **Cycles completed:** 2 · account flat

> **Final result of cycle 2's rates legs (added 24 December 2026).** All four Treasury-yield
> positions below expired worthless on 28 September: the 10Y par yield printed 5.24% and the
> 5Y 5.06%. Loss $53.11 of premium plus $2.85 of fees = **-$55.96**. Realised P&L across both
> cycles is therefore **+$30.08 on 17 positions (5 wins, 12 losses)**, and cash is **$115.08**,
> the figure this document already gave as the floor. Results were read from each market's
> settled record. Kalshi has since moved older fills and settlements to its historical
> endpoints, so the tables below are as written on 28 September and have not been regenerated.

---

## Headline

| | |
|---|---|
| Starting capital | $85.00 |
| **Realised P&L, all settled positions** | **+$86.04** |
| — of which cycle 1 | +$18.65 |
| — of which cycle 2 (5 of 9 settled) | +$67.38 |
| Positions settled | 13 — 5W / 8L (38%) |
| Return on capital deployed (settled) | +86.0% |
| **Cash** | **$115.08** |
| Open positions | 4 rates legs, cost $53.11 + $2.85 fees, settle 19:30 UTC |
| Account equity at cost | $168.19 |
| Realised return on starting capital | **+101.2%** — but see next line |
| If all four open legs expire worthless | cash stays $115.08 → **+35.4%** on $85 |

The rates legs are carried at cost pending settlement. At 14:20 UTC they were
marked at 2.5–9.5c mid against 11–33c entries; the market prices each at a
3–10% chance of paying, so **+35.4% is the realistic floor for the account** and
the +101.2% figure should not be read as a return. Only settlement is fact. See
[Marking history](#marking-history-why-interim-valuations-were-unreliable).

Balance reconciliation, independent of any position-level arithmetic:

```
 $85.00  starting
-$54.62  cycle 1 premium
 -$1.72  cycle 1 fees
+$75.00  cycle 1 settlement payouts
--------
$103.66  end of cycle 1  ✓ matched API balance
-$98.56  cycle 2 premium
 -$5.02  cycle 2 fees
--------
  $0.08  fully deployed (28 Sep 01:45 UTC)  ✓ matched API balance
+$115.00 cycle 2 settlements, 14:00 UTC legs
--------
$115.08  ✓ matches API balance now
```

---

## Cycle 1 — expiry 25 September 2026

### By position

| Position | Side | Qty | Avg entry | Cost | Result | Payout | Fees | Net | ROI |
|---|---|---|---|---|---|---|---|---|---|
| USDSEK >9.807 | YES | 25 | 16.0c | $4.00 | WIN | $25.00 | $0.24 | **+$20.76** | +519% |
| USDBRL >5.101 | YES | 25 | 16.0c | $4.00 | WIN | $25.00 | $0.24 | **+$20.76** | +519% |
| USDCHF >0.831 | NO | 25 | 39.0c | $9.75 | WIN | $25.00 | $0.42 | **+$14.83** | +152% |
| USDBRL >5.091 | NO | 25 | 13.0c | $3.25 | LOSS | $0.00 | $0.20 | −$3.45 | −100% |
| GBPUSD >1.335 | YES | 17 | 20.9c | $3.56 | LOSS | $0.00 | $0.20 | −$3.76 | −100% |
| GBPUSD >1.339 | YES | 38 | 26.0c | $9.88 | LOSS | $0.00 | $0.00 | −$9.88 | −100% |
| GBPUSD >1.337 | YES | 31 | 32.0c | $9.92 | LOSS | $0.00 | $0.00 | −$9.92 | −100% |
| USDCHF >0.825 | NO | 67.71 | 15.2c | $10.26 | LOSS | $0.00 | $0.44 | −$10.70 | −100% |
| **Total** | | **253.71** | | **$54.62** | **3W / 5L** | **$75.00** | **$1.72** | **+$18.65** | **+34.2%** |

### By currency pair

| Pair | Legs | W/L | Cost | Payout | Fees | Net | ROI |
|---|---|---|---|---|---|---|---|
| USDSEK | 1 | 1/0 | $4.00 | $25.00 | $0.24 | **+$20.76** | **+519%** |
| USDBRL | 2 | 1/1 | $7.25 | $25.00 | $0.43 | **+$17.32** | **+239%** |
| USDCHF | 2 | 1/1 | $20.01 | $25.00 | $0.85 | **+$4.13** | +21% |
| GBPUSD | 3 | 0/3 | $23.36 | $0.00 | $0.20 | **−$23.56** | −101% |

**GBPUSD was the entire drag.** Excluding it, the cycle returned **+$42.21 on
$31.26 (+135%)**. It also absorbed 43% of deployed capital across three legs on a
single directional view — a concentration failure, since all three shared one
thesis and therefore one outcome.

### Why a 38% hit rate was profitable

| | |
|---|---|
| Winners | 3 positions, 75 contracts, avg entry **23.7c** → paid $75.00 |
| Losers | 5 positions, 178.71 contracts, avg entry 20.6c → paid $0.00 |
| **Breakeven hit rate at a 23.7c average entry** | **23.7%** |
| Actual hit rate (by position) | **37.5%** |

The edge — if it exists — is structural, not predictive: buying $1 payouts at
~24c means being wrong three times in five is still profitable. **At n=8 this is
not statistically distinguishable from luck**, and is recorded as a baseline
rather than as evidence.

### Fee analysis

| | |
|---|---|
| Taker fills | 7 → **$1.72** in fees |
| Maker fills | 5 → **$0.00** in fees |
| Total fees | $1.72 = **3.1%** of capital deployed |

Kalshi charges takers only, at roughly `0.07 * contracts * P * (1-P)`. Two taker
fills were badly inefficient on small size: GBPUSD >1.335 paid $0.1971 of fees on
$3.56 deployed (**5.5%**), and the USDCHF entries paid $0.85 on $20.01 (**4.2%**).

Maker-first execution is worth real money at this account size. The two GBPUSD
maker fills each cost **$0.00** on ~$10 of premium.

**Cycle 2 update — fees rose to 5.6% of deployed** ($4.22 on $75.11), because
every fill was taker. The relationship is arithmetic:

```
fee / premium = 0.07 * (1 - p)
```

| Entry price | Fee as % of premium |
|---|---|
| 10c | **6.3%** |
| 15c | 6.0% |
| 33c | 4.7% |
| 90c | 0.7% |

So the cheap out-of-the-money binaries this strategy targets *for* their payoff
asymmetry are exactly the ones carrying the heaviest proportional fee drag. At a
10c entry, fees consume 6.3% of premium before any view is expressed — which
raises the breakeven hit rate by roughly the same proportion.

---

## Position-size vs outcome

Capital allocation was close to inverted relative to results:

| Position | Cost | Share of deployed | Net |
|---|---|---|---|
| USDCHF >0.825 | $10.26 | 19% | −$10.70 |
| GBPUSD >1.337 | $9.92 | 18% | −$9.92 |
| GBPUSD >1.339 | $9.88 | 18% | −$9.88 |
| USDCHF >0.831 | $9.75 | 18% | +$14.83 |
| USDBRL >5.101 | $4.00 | 7% | +$20.76 |
| USDSEK >9.807 | $4.00 | 7% | +$20.76 |

**The two largest positions lost; the two best performers were the smallest.**
That is not a sizing error in the sense of poor judgment — the small size on
USDSEK and USDBRL was *imposed by the order book*, not chosen. Intended USDSEK
size was ~$30; only $4.00 was available. See
[`STRATEGY.md`](STRATEGY.md#known-execution-constraint-liquidity-not-direction).

Had USDSEK filled at intended size (214 contracts, ~$34), it would have paid
**~$214**. The cycle's largest source of foregone profit was liquidity, not
selection.

---

## Marking history (why interim valuations were unreliable)

Interim portfolio valuations during the cycle, all of the same positions:

| Timestamp (UTC) | Bid-sweep mark | Note |
|---|---|---|
| 22-09 22:53 | +$49.75 | USDCHF NO legs deep in profit |
| 23-09 23:44 | +$10.39 | USDCHF rallied into the strike band |
| 23-09 00:07 | +$21.99 | recovered |
| 23-09 02:35 | +$47.67 | USDSEK repriced 19c → 56c |
| 24-09 14:41 | −$14.00 | USDBRL bid vanished entirely |
| 25-09 02:19 | −$26.79 | three positions with no posted bid |
| **25-09 21:40** | **+$18.65** | **settled — actual** |

A **±$76 swing on a $54.62 cost basis**, driven mostly by quote noise on
one-sided weekend books rather than by economics. At one point the three marking
conventions disagreed by $99 simultaneously (bid $56.50 / Kalshi $94.93 /
mid $128.47).

**Conclusion:** on illiquid binaries, interim marks are close to uninformative.
Only settlement is fact. This is why `snapshot.py` sweeps the bid ladder and
flags no-bid positions explicitly rather than reporting a single confident
number.

---

## Cycle 2 — expiry 28 September 2026 (PARTIALLY SETTLED)

### Settled at 14:00 UTC — EUR/USD and USD/JPY

| Position | Side | Qty | Entry | Cost | Result | Payout | Fees | Net | ROI |
|---|---|---|---|---|---|---|---|---|---|
| EURUSD 1.13600–1.13799 | YES | 100 | 10.0c | $10.00 | WIN | $100.00 | $0.63 | **+$89.37** | +894% |
| USDJPY 156.499 or below | NO | 15 | 87.0c | $13.05 | WIN | $15.00 | $0.12 | +$1.83 | +14% |
| USDJPY 158.250–158.499 | YES | 40 | 10.0c | $4.00 | LOSS | $0.00 | $0.25 | −$4.25 | −100% |
| USDJPY 158.500–158.749 | YES | 138 | 4.6c | $6.40 | LOSS | $0.00 | $0.43 | −$6.83 | −100% |
| EURUSD 1.14000–1.14199 | YES | 100 | 12.0c | $12.00 | LOSS | $0.00 | $0.74 | −$12.74 | −100% |
| **Total** | | **393** | | **$45.45** | **2W / 3L** | **$115.00** | **$2.17** | **+$67.38** | **+148%** |

A single 10c bucket paid $100 and carried the cycle. Hit rate 40%; breakeven at
the 25.9c average winning entry was 26%. Same shape as cycle 1: cheap $1
payouts do not need to win often.

### Open — rates, settle 19:30 UTC

| Position | Side | Qty | Entry | Cost | Fees | Max payout | Mid @14:20Z |
|---|---|---|---|---|---|---|---|
| UST10Y ≥5.18% | NO | 76 | 26.0c | $19.76 | $1.02 | $76 | 9.5c |
| UST10Y ≥5.16% | NO | 50 | 15.0c | $7.50 | $0.45 | $50 | 3.5c |
| UST5Y ≥4.99% | NO | 45 | 33.0c | $14.85 | $0.70 | $45 | 8.5c |
| UST5Y ≥4.95% | NO | 100 | 11.0c | $11.00 | $0.69 | $100 | 2.5c |
| **Total** | | **271** | | **$53.11** | **$2.85** | **$271** | |

**Risk concentration:** these four legs were **54% of cycle-2 deployed capital on
one directional view** (yields fall by Monday), and at 14:20 UTC they were
losing together — as the GBPUSD block did in cycle 1. They are nested within each tenor and
the two tenors are strongly correlated, so they do not diversify each other. The
two EUR/USD legs are mutually exclusive — at most one can pay.

**Fees ran at 5.1% of deployed**, up from 3.1% in cycle 1, because every fill was
taker. The USD/JPY 4–5c legs paid **6.7% of premium** in fees. See
[Fee analysis](#fee-analysis).

## Cumulative record

| Cycle | Expiry | Deployed | Payout | Fees | Net | Hit rate | Balance after |
|---|---|---|---|---|---|---|---|
| 1 | 2026-09-25 | $54.62 | $75.00 | $1.72 | **+$18.65** | 3/8 (38%) | **$103.66** |
| 2 (14:00Z legs) | 2026-09-28 | $45.45 | $115.00 | $2.17 | **+$67.38** | 2/5 (40%) | $115.08 |
| 2 (rates, open) | 2026-09-28 | $53.11 | *open* | $2.85 | *open* | *open* | — |
| **Realised total** | | **$100.07** | **$190.00** | **$3.89** | **+$86.04** | **5/13 (38%)** | — |

Cash $115.08 + $53.11 of open positions at cost = **$168.19 equity at cost
basis**. Floor if all open legs lose: **$115.08**.
