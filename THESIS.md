# Thesis

## The claim

Kalshi's FX contracts are binary options on exchange rates — a contract paying
$1 if, say, USD/SEK is above 9.807 at 5pm ET on Friday. The same probability is
priced, continuously and in enormous size, by the interbank FX options market.
The two markets should agree. They don't, and the disagreement is systematic
enough to trade.

When I was learning about factor rotation models, the factor that caught my eye
was SMB (small minus big, the size factor): the structural mispricing in small
and micro-cap companies. Liquidity constraints and thin analyst coverage mean
they are traded less, which leaves more opportunity to make money at smaller
size. My portfolio isn't large, so I wanted to see how much I could make per week
trading the rather large mispricings in the smaller, less covered finance
contracts on prediction markets.

FX pair contracts are one of the more unglamorous contract types on prediction
markets. They don't give the high of 'BTC Up-Down' or even the S&P dailies. So I
expected the illiquidity to leave some opportunity for practice algorithms and
small trading strategies, for my own training and knowledge, earning some humble
money on the side while I prepare for tougher challenges down the line.

More technically, this is **market segmentation**. The interbank options market
is populated by big dealers with fancy volatility surfaces and good pricing,
which makes it close to informationally efficient, at least at the horizons I
care about. Kalshi's FX ladders are instead populated by a small number of retail
participants who are often misinformed, and whose orders often don't update as
spot moves.

Normally the big boys would arbitrage these gaps away. But event contracts sit
far outside any fund's mandate and compliance, and the capacity is far too small
to be worth their while. The result is a **structurally under-arbitraged** market
that I can take some money from.

I take the option-implied probability, derived from a vol surface, as fair value,
and trade Kalshi contracts where their price deviates from it by more than the
round-trip cost.

The strategy isn't directional. I don't particularly care where these pairs go.
I just care that the interbank surface is a better estimate of the distribution
than a retail limit chucked on with a "whatever" mentality.

## Why the mispricing exists

Three mechanisms, all observed directly in the order books. Each is detectable in
code — `ladder_violations()` and `flat_blocks()` in
[`src/fair_value.py`](src/fair_value.py) — and
[`scripts/replay.py`](scripts/replay.py) runs them over books captured live
during cycle 1.

### 1. No market maker

On pairs where a professional maker is present (USD/NOK, GBP/USD near the
money), quotes are smooth, spreads are uniform, and
prices sit within a cent of the option-implied value.

On pairs with no maker (USD/SEK, USD/CHF, USD/BRL), the "ladder" is one
participant's orders — the same price across twenty strikes, or a 60-point cliff
over 2 pips.

> **Observed.** USD/BRL quoted `0.00 / 1.00` across **all 20 strikes**
> simultaneously — an entirely absent two-sided market. USD/SEK showed an
> identical 89c ask across ~20 consecutive strikes. `replay.py` finds **7 flat
> blocks** across four recorded books, the largest spanning 13 strikes.

### 2. Stale directional orders

Resting orders placed at one spot level persist after spot has moved. A USD/CHF
ladder centred 120 pips (two standard deviations) from the forward was still
resting 20 hours after it had gone wrong.

> **Observed.** GBP/USD quoted `>1.331` at a 41c bid while `>1.329` was bid only
> 12c. Being above a *lower* strike is strictly more likely, so a higher strike
> cannot carry a higher bid — the ordering is impossible and identifies orders
> left behind by spot. `replay.py` finds **13 such impossible orderings**, and
> stays silent on the negative-control book that is genuinely monotonic.

### 3. Zero-vol quoting

Participants quote as if Friday's rate will be today's rate. The USD/BRL ladder
placed essentially all probability mass in a 2-pip window at current spot, making
both the Yes and No sides cheap on either side of it.

> **Observed and traded.** On 22 September the USD/BRL book offered NO above
> 5.091 at 13c *and* YES above 5.101 at 16c. Taken together the market was
> pricing a ~71% chance of settling inside a single 1-pip window three days
> forward. Buying both sides cost 29c for a $1 payout. It settled above 5.101:
> **+$17.32 on $7.25 (+239%)**.

## Method

### Fair value

For a contract with strike `K` and settlement `T`, the probability of finishing
above `K` under the option market's distribution is

```
P(S_T > K) = N(d2)      d2 = [ln(F/K) - 0.5*sigma^2*tau] / (sigma*sqrt(tau))
```

where `F` is the forward to `T`, `sigma` the implied volatility at strike `K`,
`tau` the time to settlement and `N` the standard normal CDF.

The details that matter at these horizons — each implemented in
[`src/fair_value.py`](src/fair_value.py) and covered by
[`tests/test_fair_value.py`](tests/test_fair_value.py):

**Smile.** `sigma` is taken from the smile at `K`, built from ATM vol, 25-delta
risk reversal and 25-delta butterfly — not from ATM vol alone. On USD/JPY
overnight the skew shifts the at-the-money digital by several cents.
→ `smile_vol()`. *Approximation:* a quadratic through the three quoted points in
standardised log-moneyness. A true market-strangle calibration solves for the
strikes whose model deltas are exactly ±25 and iterates; the difference is small
near the money at short tenors and grows in the wings, so wing values are
indicative rather than exact.

**Payout measure.** Kalshi pays USD. For pairs where USD is the *quote* currency
(EUR/USD, GBP/USD) the payout is in the domestic measure and the probability is
`N(d2)`. For pairs where USD is the *base* (USD/JPY, USD/CHF, USD/SEK, USD/BRL)
the payout is in the foreign currency; changing measure shifts the drift by
`sigma^2*tau`, giving `N(d1) = N(d2 + sigma*sqrt(tau))`.
→ `Pair.usd_is_base`, `_digital_prob()`.

*Magnitude, measured:* the bias from getting this backwards is
`phi(0)*sigma*sqrt(tau)` near the money — ~0.2c at one business day, **~0.5c at a
week**, ~1c at a month, ~3.6c at a year (9% vol). At the tenors traded it is
sub-cent: a systematic one-directional error, smaller than the edges targeted,
and **too small for the 1c calibration gate to catch**. It has to be right by
construction. (An earlier draft of this document claimed "several cents at weekly
tenors"; that was wrong and the numbers above are computed.)

**Clock.** `tau` runs to the settlement observation (5pm ET Friday for weeklies,
10am ET for dailies) in **business time, with weekends at zero weight**. FX
variance accrues in business time; a Friday-expiry contract priced on Saturday
has calendar hours but almost no variance time left, so calendar counting badly
overprices weekend optionality. Bloomberg's pricer rolls its trade date at 5pm
New York and counts whole days; both errors are corrected before pricing.
→ `business_tau()`.

**Settlement semantics.** Kalshi rounds the settlement rate (typically 4
decimals) and contracts are **inclusive** — "above K" resolves YES at exactly K —
so the effective barrier is `K + half a tick`. Range contracts are the difference
of two digitals. → `Pair.effective_strike()`, `fair_value_range()`.

**Fees.** Kalshi's taker fee, `0.07 * p * (1-p)` per contract, is deducted before
any edge is reported. Makers pay nothing. → `taker_fee()`, reconciled against
observed fills to the cent.

### Edge

For each strike, `edge = fair value - ask - fee` on whichever side is below fair
value. The YES bid is derived as `100 - NO ask`, so the profitable side of any
ladder is the one whose ask is undercut by fair value — **it can never be both**,
since YES fair is `p`, NO fair is `1-p`, and the two asks sum to at least 1 in
any uncrossed book. → `edge()`.

### Structures

**Strangle / barbell.** Where both sides of a cliff are cheap (BRL), trade NO
below the cliff plus YES above it. This pays unless the rate lands inside a
narrow window and removes directional exposure. Requires **equal contract counts
on both legs** — an imbalanced barbell is a directional bet wearing a hedge's
clothing.

**Outright.** Where one side is uniformly cheap (SEK), trade the strike with the
best odds within each price tier. Flat-priced blocks make every other strike in
the block dominated: if twenty strikes are quoted at one price, only the most
favourable is worth owning. → `flat_blocks()` identifies the blocks.

### Calibration gate

Before scanning a pair, the model's digital must match the reference pricer
(e.g. Bloomberg OVML) **within one cent at the same strike**. Any larger residual
is a convention error — wrong forward, wrong clock, wrong smile — not a trade.
→ `calibration_residual()`, `gate()`; enforced in
[`scripts/scan.py`](scripts/scan.py), which refuses to scan without a reference
unless explicitly overridden with `--skip-gate`.

Two honest limits on the gate, both asserted in the test suite so they stay
visible:

1. It must be evaluated **at a fixed strike**, the same one quoted to the
   reference. An earlier implementation priced "the ATM digital" at the model's
   own forward, which made the forward cancel from both sides and left the check
   structurally blind to forward errors — the most likely convention mistake.
2. It catches gross errors (a 1% forward error gives a ~14c residual; a 9x clock
   error is rejected) but **not** a payout-measure error at weekly tenor, which
   is ~0.5c and passes.

## Status: what has and has not been demonstrated

**Confirmed on recorded data.** The book-structure claims hold: the flat blocks,
the impossible orderings and the probability mass concentrated in a 1-pip window
were all present in live, tradeable books, and are reproducible offline via
`replay.py`.

**The pricing claim is under test.** The September trades were chosen by hand
from fair values worked out manually and not recorded per trade, so their return
is consistent with the thesis without measuring it. Since December 2026 the
scanner logs spot, forward, volatility, fair value and worst-case edge for every
contract on every pass, and for every order it sends, so predicted probability
can now be compared with settlement:

1. **Calibration.** `fx_scan.py --score` compares the model's probabilities and
   Kalshi's mid prices with settled outcomes (Brier score), and the realised
   return of the trades it took with the edge the model expected. The logged
   sample is still small; roughly 50 settled, logged trades are needed before
   the comparison carries weight.
2. **Segmentation.** The scanner detects ladders that a market maker is quoting
   as a coherent curve, and requires an edge to survive on that curve as well.
   Whether edges concentrate in the pairs with no maker, as the thesis predicts,
   can be read from the same logs once enough passes have accumulated.

## Known open issues

| Issue | Status |
|---|---|
| Per-trade fair value not logged in September | fixed: logged for every contract and order since December 2026 |
| Vol surface supplied by hand | fixed: pulled from LSEG on every pass |
| Smile was a three-point approximation | improved: the digital is priced as the slope of call prices on the smile, flattened in the wings |
| Settlement time assumed EDT | fixed: time zones and the settlement feed's opening hours are handled explicitly |
| Settlement feed (Pyth) differs from the pricing feed (LSEG) | open: a basis of a few pips decides contracts near the strike; handled with a level band |
| Segmentation premise unmeasured | in progress: maker-curve detection is logged, the comparison is pending |
| Capacity | small: observed depth is tens of contracts per strike; see [`docs/LESSONS.md`](docs/LESSONS.md) |
