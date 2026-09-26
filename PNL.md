# Profit & Loss

Running realised P&L. Every figure is reconciled against the exchange's own fill
and settlement records and is reproducible with:

```bash
python scripts/export_history.py && python scripts/pnl.py
```

**Last updated:** 26 September 2026 · **Cycles completed:** 1

---

## Headline

| | |
|---|---|
| Starting capital | $85.00 |
| **Current balance** | **$103.66** |
| **Realised P&L** | **+$18.65** |
| Return on starting capital | **+21.9%** |
| Return on capital deployed | **+34.2%** |
| Open positions | 0 |
| Unrealised P&L | $0.00 |

Balance reconciliation, independent of any position-level arithmetic:

```
$85.00  starting
-$54.62  premium paid
 -$1.72  fees
+$75.00  settlement payouts
--------
$103.66  ✓ matches API balance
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

## Cumulative record

| Cycle | Expiry | Deployed | Payout | Fees | Net | Hit rate | Balance after |
|---|---|---|---|---|---|---|---|
| 1 | 2026-09-25 | $54.62 | $75.00 | $1.72 | **+$18.65** | 3/8 (38%) | **$103.66** |
| **Total** | | **$54.62** | **$75.00** | **$1.72** | **+$18.65** | **3/8 (38%)** | **$103.66** |
