# Strategy & Execution Framework

## Scope of this document

This documents **how positions are executed and managed**, not why particular
strikes are chosen.

The economic rationale — why these pairs, these strikes, these prices — is in
**[`THESIS.md`](THESIS.md)**: Kalshi FX ladders are priced by retail participants
while the same probabilities trade continuously in the interbank options market,
and the gap persists because the institutions that would arbitrage it are absent.
Fair value is the option-implied digital, implemented in
[`src/fx_pricer.py`](src/fx_pricer.py).

This document describes the manual phase (September 2026), when strikes and
prices were chosen by hand. The execution rules below are descriptive of what
was actually done, evidenced by the order record in
[`TRADE_LOG.md`](TRADE_LOG.md). Since December 2026 selection, sizing and order
handling are automated, and several of these rules are now enforced in code:
see [`docs/SCANNER.md`](docs/SCANNER.md).

## Instrument

Kalshi weekly FX binaries. Each contract is a question of the form
*"Will PAIR be above STRIKE at 5:00pm ET on DATE?"*, settling to
**$1.00 if YES, $0.00 if NO**, on the opening candlestick at expiry.

- Series tickers: `KXUSDCHFAW`, `KXGBPUSDAW`, `KXUSDBRLAW`, `KXUSDSEKAW`
- Strike ladders are dense — 20 to 40 strikes, 0.002 apart
- Contracts cost 1c to 99c; **buying at 15c to receive $1 is a ~6.7:1 payoff**

The payoff asymmetry is the core mechanic: at an average entry of 16c, a 38% hit
rate is comfortably profitable. Cheap out-of-the-money binaries do not need to
win often.

## Position structures used

### 1. Directional binary

A single leg expressing a view that a pair finishes above or below a strike.
Buying NO above a strike is a bet the pair finishes *at or below* it.

*Recorded examples:* USDCHF NO >0.825 and >0.831; USDSEK YES >9.807;
GBPUSD YES >1.335 / >1.337 / >1.339.

### 2. Mutually-exclusive barbell

Two legs on **adjacent strikes of the same pair** that cannot both win:

```
Leg A:  NO  above 5.091    pays $1 if USDBRL <= 5.091
Leg B:  YES above 5.101    pays $1 if USDBRL >  5.101
                           both lose only if 5.091 < USDBRL <= 5.101
```

Combined cost 26c to 29c per pair for a $1 payout, losing only if the pair
settles inside a 1-pip window. This is a short-pin / long-realised-volatility
structure: it profits from movement in *either* direction and loses only to a
near-exact pin.

**It requires equal contract counts on both legs.** An imbalanced barbell is
simply a directional bet wearing a hedge's clothing.

*Recorded outcome:* USDBRL settled above 5.101. Leg B paid $25.00, leg A expired
worthless. Net **+$17.31 on $7.25 deployed (+239%)** — the cycle's best position,
and the only one whose payoff was structurally guaranteed rather than
directional.

## Execution rules

These are the operative discipline. Deviations in the recorded cycle are noted
honestly in [`docs/LESSONS.md`](docs/LESSONS.md).

### Maker-first

Rest inside the spread; cross only for a specific reason. Kalshi charges
**taker fees only** — resting fills settled at **$0.00 fee**, takers at roughly
`0.07 * contracts * P * (1-P)`.

In the recorded cycle: 5 maker fills cost $0.00 in fees; 7 taker fills cost
$1.72 in total.

### Cross the spread only to

1. **Complete a structure's second leg.** A half-built barbell is a naked
   directional position — paying 3c to restore balance is cheaper than carrying
   unintended risk.
2. **Take genuinely scarce liquidity**, accepting that size will be capped.

### Size by contracts, not by dollars, for multi-leg structures

Dollar-equal legs at different prices give unequal contract counts and therefore
an unbalanced payoff. Barbells are sized in **pairs**.

### Never leg into a structure without re-reading the book

The market maker on these books **reprices immediately after being hit**. In the
recorded cycle, two legs sent 0.6 seconds apart produced a fill on one and a 3c
adverse move on the other. There is no atomic multi-leg order on this API, so
either accept slippage on leg two or accept an unbalanced position — the former
is the correct choice.

### Cancel bids the market has left behind

A resting bid 35c to 51c away from the market is not a working order, it is an
accidental limit order waiting for a crash. Reviewed and cancelled each cycle.
Resting orders reserve **no collateral** on Kalshi, so they cost nothing to hold
— but they fill precisely when the thesis has already broken.

### Mark at executable bids, never at mid

See [Marking](#marking).

## Marking

Open positions are valued by **sweeping the bid ladder** — the proceeds actually
receivable from selling into the book now — with any quantity beyond posted bids
valued at zero.

This is deliberately conservative and it matters enormously here. Weekend FX
books on Kalshi are quoted by a single market maker in ~25-lots and routinely go
one-sided. During the recorded cycle the same portfolio was simultaneously
worth:

| Marking method | Equity |
|---|---|
| Bid-sweep (used here) | $56.50 |
| Kalshi `portfolio_value` | $94.93 |
| Mid-price | $128.47 |

A **$72 spread on an $85 account.** Contracts quoted `0.00 / 1.00` produce a 50c
"mid" that is pure arithmetic, not a price. `snapshot.py` flags any position with
no posted bid, because a $0 bid-mark there is an *absence of quotes*, not a loss.

**Only settlement is fact.** The final realised result (+$18.65) fell between the
bid-sweep and mid estimates and close to neither.

## Risk controls

Figures are from the September cycle. The automated scanner's caps are in `config.json`.

| Control | Rule |
|---|---|
| Per-position size | ~$4 to $10, i.e. 5% to 12% of account |
| Total deployment | $54.62 of $85.00 (64%); cash buffer retained |
| Leverage | None. Binaries are fully prepaid; max loss = premium |
| Stop losses | None. Not meaningful on a binary with a 1-pip resolution band |
| Exit discipline | Hold to settlement by default — exiting a 30c to 90c-wide book guarantees a bad fill |
| Credential separation | Read-only key for research, trading key for order entry |

The structural risk control is that **maximum loss is known and prepaid at
entry**. The realistic risk is not a blow-up but *illiquidity*: being unable to
exit, and being unable to build intended size.

## Known execution constraint: liquidity, not direction

The binding constraint in the recorded cycle was book depth, not accuracy.

**USDSEK >9.807** is the clearest case. The intended position was ~$30 (214
contracts at 14c). Total liquidity available at or below the limit was **25
contracts** — one lot. The position filled at $4.00, settled at $25.00, and
returned **+519% on deployed capital**.

At the intended size that single position would have paid **~$214**. The thesis
was right; the book was one 25-lot deep. Similarly, a $20 order on GBPUSD >1.335
filled $3.56 — of 100 contracts bid, 1 was available at 20c and 16 more at 21c.

**Conclusion carried forward:** on these books, expected size must be estimated
from the posted ladder *before* committing to a position's intended weight.
Scaling up requires trading during London/NY hours when quotes are two-sided, or
accepting that weekend fills are capped at roughly one 25-lot per strike.

## Open questions

Deliberately unresolved rather than papered over:

1. **Validating the thesis.** Fair value has been logged for every contract and
   order since December 2026 (`fx_scan.py --score`), but the logged sample is
   still too small to compare predicted with realised; see
   [`THESIS.md`](THESIS.md#status-what-has-and-has-not-been-demonstrated).
2. **Is the barbell repeatable?** It was the cycle's best risk-adjusted position.
   Does a 1-pip pin band price cheaply enough to systematise, or was 26c
   opportunistic?
3. **Optimal entry aggression.** Maker-first preserved $1.72 in fees but capped
   fill rates; ~480 contracts were ordered and 254 filled. What does the
   unfilled portion cost in foregone P&L?
4. **Timing.** Every order in this cycle was placed while FX cash markets were
   closed. Would weekday execution have delivered the intended size?
