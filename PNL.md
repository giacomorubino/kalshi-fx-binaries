# Profit & Loss

Realised P&L on the FX contracts, reconciled against the exchange's own fill and
settlement records and reproducible with:

```bash
python scripts/export_history.py     # fills and settlements from the Kalshi API
python scripts/pnl.py                # positions, results and totals
```

Scope: FX contracts. Other markets traded on the same account are not part of
this record.

**Last updated:** 1 January 2027 · no open positions

---

## Headline

| | |
|---|---|
| **Return on capital deployed** | **+31.9%** |
| **Realised P&L** | **+$73.25** on $229.92 deployed |
| Positions settled | 42 — 19W / 23L (45%) |
| Fees | $7.82 (3.4% of deployed) |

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

**Cycle 2 update — fees rose to 4.8% of deployed** ($2.17 on $45.45), because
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

## Cycle 2 — expiry 28 September 2026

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

**Fees ran at 4.8% of deployed**, up from 3.1% in cycle 1, because every fill was
taker. The USD/JPY 4–5c legs paid **6.7% of premium** in fees. See
[Fee analysis](#fee-analysis).

## Cycle 3 — December 2026, automated scanner

From 24 December orders are chosen, sized and sent by the scanner (see
[`docs/SCANNER.md`](docs/SCANNER.md)), with the model's fair value logged at entry.
Every order is in [`TRADE_LOG.md`](TRADE_LOG.md).

| Position | Side | Qty | Entry | Cost | Fair value at entry | Result | Payout | Fees | Net |
|---|---|---|---|---|---|---|---|---|---|
| USDCAD Above 1.433 (25 Dec weekly) | YES | 5 | 95.0c | $4.75 | 100c | WIN | $5.00 | $0.02 | +$0.23 |
| USDHKD Above 7.8400 (28 Dec daily) | YES | 3 | 32.0c | $0.96 | 57c | LOSS | $0.00 | $0.05 | −$1.01 |
| USDHKD Above 7.8405 (28 Dec daily) | YES | 20 | 19.0c | $3.80 | 46c | LOSS | $0.00 | $0.22 | −$4.02 |
| USDPHP Above 64.2000 (28 Dec daily) | YES | 13 | 36.0c | $4.68 | 59c | WIN | $13.00 | $0.21 | +$8.11 |
| USDPLN Above 4.1400 (28 Dec daily) | NO | 2 | 62.0c | $1.24 | 85c | LOSS | $0.00 | $0.03 | −$1.27 |
| USDPLN Above 4.1500 (28 Dec daily) | NO | 5 | 74.0c | $3.70 | 96c | LOSS | $0.00 | $0.07 | −$3.77 |
| USDPLN Above 4.1600 (28 Dec daily) | NO | 6 | 77.0c | $4.62 | 100c | WIN | $6.00 | $0.07 | +$1.31 |
| USDSGD Above 1.2980 (28 Dec daily) | YES | 3 | 77.0c | $2.31 | 97c | WIN | $3.00 | $0.04 | +$0.65 |
| USDSGD Above 1.3000 (28 Dec daily) | NO | 8 | 58.0c | $4.64 | 89c | LOSS | $0.00 | $0.14 | −$4.78 |
| USDSGD Above 1.3010 (28 Dec daily) | NO | 15 | 73.0c | $10.95 | 98c | LOSS | $0.00 | $0.21 | −$11.16 |
| USDSGD Above 1.3020 (28 Dec daily) | NO | 10 | 86.0c | $8.60 | 100c | WIN | $10.00 | $0.08 | +$1.32 |
| USDHKD Above 7.8355 (29 Dec daily) | NO | 64 | 7.0c | $4.48 | 16c | LOSS | $0.00 | $0.29 | −$4.77 |
| USDIDR Above 18480.00 (29 Dec daily) | NO | 4 | 44.0c | $1.76 | 78c | WIN | $4.00 | $0.07 | +$2.17 |
| USDMYR Above 4.1550 (29 Dec daily) | NO | 40 | 11.0c | $4.40 | 31c | LOSS | $0.00 | $0.27 | −$4.67 |
| USDPHP Above 64.3500 (29 Dec daily) | NO | 17 | 28.0c | $4.76 | 40c | WIN | $17.00 | $0.24 | +$12.00 |
| USDTRY Above 51.6200 (29 Dec daily) | NO | 67 | 7.0c | $4.69 | 18c | LOSS | $0.00 | $0.31 | −$5.00 |
| USDMYR Above 4.1400 (30 Dec daily) | NO | 18 | 8.0c | $1.44 | 24c | LOSS | $0.00 | $0.09 | −$1.53 |
| USDMYR Above 4.1700 (30 Dec daily) | YES | 9 | 21.0c | $1.89 | 40c | WIN | $9.00 | $0.10 | +$7.01 |
| USDMYR Above 4.1750 (30 Dec daily) | YES | 50 | 5.0c | $2.50 | 16c | LOSS | $0.00 | $0.17 | −$2.67 |
| USDMYR Above 4.1800 (30 Dec daily) | YES | 28 | 6.0c | $1.68 | 21c | LOSS | $0.00 | $0.11 | −$1.79 |
| USDPHP Above 64.1000 (30 Dec daily) | NO | 22 | 21.0c | $4.62 | 36c | LOSS | $0.00 | $0.26 | −$4.88 |
| USDTRY Above 51.7200 (30 Dec daily) | NO | 9 | 34.7c | $3.12 | 59c | LOSS | $0.00 | $0.14 | −$3.26 |
| USDTRY Above 51.7800 (30 Dec daily) | NO | 7 | 64.0c | $4.48 | 94c | WIN | $7.00 | $0.11 | +$2.41 |
| AUDUSD Above 0.645 (31 Dec weekly) | YES | 9 | 72.4c | $6.52 | 85c | WIN | $9.00 | $0.13 | +$2.35 |
| AUDUSD Above 0.655 (31 Dec weekly) | NO | 11 | 72.0c | $7.92 | 85c | WIN | $11.00 | $0.16 | +$2.92 |
| AUDUSD Above 0.657 (31 Dec weekly) | NO | 16 | 79.0c | $12.64 | 93c | WIN | $16.00 | $0.19 | +$3.17 |
| EURUSD Above 1.079 (31 Dec weekly) | NO | 4 | 92.0c | $3.68 | 97c | WIN | $4.00 | $0.02 | +$0.30 |
| USDCAD Above 1.427 (31 Dec weekly) | YES | 7 | 81.0c | $5.67 | 92c | WIN | $7.00 | $0.08 | +$1.25 |
| USDCAD Above 1.439 (31 Dec weekly) | NO | 5 | 67.0c | $3.35 | 77c | LOSS | $0.00 | $0.08 | −$3.43 |
| **Total** | | | | **$129.85** | | **14W / 15L** | **$121.00** | **$3.93** | **−$12.78** |

### By settlement day

| Settlement | Positions | W/L | Deployed | Payout | Fees | Net |
|---|---|---|---|---|---|---|
| 25 Dec | 1 | 1/0 | $4.75 | $5.00 | $0.02 | +$0.23 |
| 28 Dec | 10 | 4/6 | $45.50 | $32.00 | $1.11 | −$14.61 |
| 29 Dec | 5 | 2/3 | $20.09 | $21.00 | $1.18 | −$0.27 |
| 30 Dec | 7 | 2/5 | $19.73 | $16.00 | $0.99 | −$4.72 |
| 31 Dec | 6 | 5/1 | $39.78 | $47.00 | $0.64 | +$6.58 |

### By kind of ladder

| | Positions | W/L | Deployed | Net | Pairs |
|---|---|---|---|---|---|
| Weekly ladders | 7 | 6/1 | $44.53 | +$6.81 | AUDUSD, EURUSD, USDCAD |
| Daily ladders | 22 | 8/14 | $85.32 | −$19.60 | USDHKD, USDIDR, USDMYR, USDPHP, USDPLN, USDSGD, USDTRY |

The first position, USDCAD above 1.433, settled Yes at 1.4347. Its observation time fell on
Christmas Day, when the settlement feed is shut, and Kalshi settled on the feed's last price
before the close, as its rules state.

## Cumulative record

| Cycle | Expiry | Deployed | Payout | Fees | Net | Hit rate |
|---|---|---|---|---|---|---|
| 1 | 2026-09-25 | $54.62 | $75.00 | $1.72 | **+$18.65** | 3/8 (38%) |
| 2 | 2026-09-28 | $45.45 | $115.00 | $2.17 | **+$67.38** | 2/5 (40%) |
| 3, automated | 2026-12-25 to 2026-12-31 | $129.85 | $121.00 | $3.93 | **−$12.78** | 14/29 (48%) |
| **Total** | | **$229.92** | **$311.00** | **$7.82** | **+$73.25** | **19/42 (45%)** |
