# Kalshi FX Binaries

Trading FX binary options on [Kalshi](https://kalshi.com), a CFTC-regulated US
event-contract exchange, against the fair value implied by the interbank FX
options market.

A Kalshi FX contract pays $1 if, for example, USD/SEK is above 9.807 at 5pm New
York on Friday. The same probability is priced continuously, and in far greater
size, by the FX options market. Where a Kalshi quote sits further from that
option-implied value than the cost of trading it, this system buys it. The
reasoning is set out in [`THESIS.md`](THESIS.md).

The repository holds the live system and its record: the pricer, a scanner that
runs every 15 minutes, the order handling, and every fill and settlement,
reconciled against the exchange's own records through its API.

## Results

FX contracts, as of 27 December 2026.

| | |
|---|---|
| **Return on capital deployed** | **+82.3%** |
| **Realised P&L** | **+$86.27** on $104.82 deployed |
| Positions settled | 14: 6 win / 8 loss (43% hit rate) |
| Fees paid | $3.90 (3.7% of capital deployed) |
| Open positions | none |

Regenerate with `python scripts/pnl.py`. Position-level detail is in
[`PNL.md`](PNL.md); every order, including the ones that never filled, is in
[`TRADE_LOG.md`](TRADE_LOG.md).

## How it works

1. **Fair value.** Each contract is priced as a digital option off the LSEG
   volatility surface (overnight, 1-week and 2-week at-the-money volatility,
   risk reversal and butterfly). The digital is taken as the slope of call
   prices across strikes, so the skew is included. The pricer averages 1.4c
   from eight Bloomberg OVML reference prices.
2. **Settlement.** Contracts settle on the Pyth price feed. The scanner reads
   that feed's opening hours, so a contract observed while the feed is shut is
   priced to the feed's last print.
3. **Worst case.** An edge has to survive alternative volatility inputs, no
   skew, both ends of a spot-level band and, where a market maker is quoting
   the ladder, the maker's own curve, after fees and a 2c allowance for pricer
   error.
4. **Stale orders.** Quotes left behind when spot moves are also found without
   the model: a quote unchanged while spot ran through it, a quote out of line
   with a tightly quoted neighbouring strike, or two legs that together cost
   less than the $1 they must pay.
5. **Sizing.** Quarter Kelly on the worst-case edge, capped per trade, per pair
   and settlement, per settlement time, and by what the order book holds.
6. **Execution.** Orders are immediate-or-cancel, so nothing is left resting.
   Automatic sending fails closed: it stops if cash or positions cannot be
   read, or if a fill does not show up as the expected position.

The full design, its rules and its known gaps are in
[`docs/SCANNER.md`](docs/SCANNER.md).

## Repository layout

| Path | Contents |
|---|---|
| [`THESIS.md`](THESIS.md) | Why the mispricing exists, the pricing method, and what has been demonstrated so far |
| [`docs/SCANNER.md`](docs/SCANNER.md) | The automated scanner: pipeline, signal tiers, sizing and order rules |
| [`STRATEGY.md`](STRATEGY.md) | Execution framework from the manual phase: structures, order rules, marking |
| [`PNL.md`](PNL.md) | Position-level and cycle-level realised P&L |
| [`TRADE_LOG.md`](TRADE_LOG.md) | Chronological log of every order: filled, partial and cancelled |
| [`docs/LESSONS.md`](docs/LESSONS.md) | Post-mortem of the first cycle: what worked, what cost money, what changed |
| [`docs/API_NOTES.md`](docs/API_NOTES.md) | Kalshi API notes: authentication, the YES-centric order model, order book semantics |
| [`docs/DATA.md`](docs/DATA.md) | Data sources, and the historical store: every FX order book since September 2026, its tables and integrity checks |
| `src/fx_pricer.py`, `src/lseg_feed.py` | Pricer (digital off the smile, variance clock, settlement-feed hours, Kelly) and the LSEG feed |
| `scripts/fx_scan.py`, `scripts/fx_trade.py` | Scanner and order handling |
| `scripts/export_history.py`, `scripts/pnl.py` | History export and P&L reconciliation |
| `scripts/arb.py`, `scripts/replay.py`, `scripts/snapshot.py` | Riskless-arbitrage scan, offline replay of recorded order books, position marking at executable bids |
| `src/fair_value.py`, `scripts/scan.py` | The September pricer and manual scanner, kept as the record of what was used then |
| `scripts/kac_download.py`, `scripts/kalshi_outcomes.py`, `scripts/kac_build.py` | Historical store: download every recorded FX order book, fetch how each contract settled, check every file and build the analysis tables |
| `src/kac_store.py`, `src/kalshi_book.py` | Reading the store: a ladder or a full book at any past moment, and the fill an order of a given size would have got |
| `src/kalshi_client.py` | RSA-PSS authenticated API client |
| `tests/` | Pricer checks against Bloomberg reference prices; sizing, tier, feed-hours, order-rule, order book replay and store-build checks |
| `data/` | Fills, settlements and recorded order books |

## Running it

```bash
pip install -r requirements.txt
cp .env.example .env                 # Kalshi key IDs and key paths, LSEG app key

python tests/test_fx_pricer.py       # pricer against Bloomberg OVML reference prices
python tests/test_fx_system.py       # sizing, tiers, feed hours, order rules
python tests/test_kalshi_book.py     # order book replay
python tests/test_kac_build.py       # historical store build
python scripts/fx_scan.py            # one pass: signals and order tickets, sends nothing
python scripts/fx_scan.py --score    # model against Kalshi prices on settled contracts
python scripts/replay.py             # staleness detectors on recorded order books
python scripts/export_history.py     # fills and settlements from the Kalshi API
python scripts/pnl.py                # the results table above
```

The scanner needs LSEG Workspace running on the same machine. No credentials or
licensed market data are committed: `.env`, key files and `data/scans/` are
ignored, and a read-only key is used for everything except order entry.

## Licence

MIT. See [`LICENSE`](LICENSE).
