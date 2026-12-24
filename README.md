# Kalshi FX Binaries — Execution Log & Toolkit

Systematic execution record for discretionary FX binary-option positions on
[Kalshi](https://kalshi.com), an CFTC-regulated US event-contract exchange.

This repository is an **operational log, not a backtest**. Every number in it is
reconciled against the exchange's own fill and settlement records via the API —
nothing is hand-maintained, and the scripts that produce the tables are included
so any figure can be independently regenerated.

```bash
python scripts/export_history.py   # pull fills + settlements from the API
python scripts/pnl.py              # reconcile realised P&L
python scripts/snapshot.py         # mark open positions at executable bids
python scripts/replay.py           # run staleness detectors on recorded books
python tests/test_fair_value.py    # 57 assertions on the pricer
python scripts/scan.py --help      # scan a live ladder against fair value
```

## Current standing

As of 24 December 2026. All positions are settled; the account is flat.

| | |
|---|---|
| **Starting capital** | $85.00 |
| **Realised P&L** | **+$30.08** on 17 settled positions |
| of which FX (13 positions) | +$86.04 |
| of which Treasury yields (4 positions) | -$55.96 |
| Positions settled | 17: **5 win / 12 loss (29% hit rate)** |
| **Cash** | **$115.08** (+35.4% on start) |
| Open positions | none |
| Fees paid | $6.74 (4.4% of $153.18 deployed) |

Read this honestly. One EUR/USD bucket bought at 10c paid $100 and made +$89.37; the
other twelve FX positions lost about $3 between them, and all four Treasury-yield legs
lost (the 10Y printed 5.24% and the 5Y 5.06%, against positions that needed yields flat
or lower). One winning ticket is not evidence of edge. Position-level detail is in
[`PNL.md`](PNL.md); every order, including the ones that never filled, is in
[`TRADE_LOG.md`](TRADE_LOG.md).

## Automated scanner (December 2026)

The manual Bloomberg routine has been replaced by a scanner that prices every open daily
and weekly FX ladder off LSEG option data every 15 minutes, looks for stale orders, sizes
them from their edge, and writes order tickets. Tickets are sent by hand, or automatically inside the caps in `config.json` when `auto_send` is on. It also
logs its fair value for every contract, so the thesis can finally be scored against
settlements. Design, rules and known gaps: [`docs/SCANNER.md`](docs/SCANNER.md).

```bash
python scripts/fx_scan.py            # one pass: signals and order tickets (never trades)
python scripts/fx_scan.py --score    # model vs Kalshi prices on settled contracts
python scripts/fx_trade.py --dry-run # show the orders the tickets would send
python scripts/fx_trade.py status    # cash, positions, resting orders
python tests/test_fx_pricer.py       # pricer against eight Bloomberg OVML digitals
python tests/test_fx_system.py       # sizing, tiers, feed hours, order rules
```

Needs LSEG Workspace running, `LSEG_APP_KEY` in `.env`, and `pip install -r requirements.txt`.
No LSEG data is committed: `data/scans/` is ignored.

## Repository layout

| Path | Contents |
|---|---|
| [`THESIS.md`](THESIS.md) | Why the mispricing exists, the digital pricing method, and what is / is not yet demonstrated |
| [`STRATEGY.md`](STRATEGY.md) | Execution framework, structures, sizing and marking rules |
| [`TRADE_LOG.md`](TRADE_LOG.md) | Chronological log of every order — filled, partial and cancelled |
| [`PNL.md`](PNL.md) | Position-level and cycle-level realised P&L |
| [`docs/API_NOTES.md`](docs/API_NOTES.md) | Kalshi API reference: auth, the YES-centric order model, orderbook semantics |
| [`docs/LESSONS.md`](docs/LESSONS.md) | Post-mortem — what worked, what cost money, what to change |
| `src/fx_pricer.py`, `src/lseg_feed.py` | Current pricer (digital off the smile, variance clock, Pyth feed hours, Kelly) and the LSEG feed |
| `scripts/fx_scan.py`, `scripts/fx_trade.py` | Current scanner and order tool, see [`docs/SCANNER.md`](docs/SCANNER.md) |
| `src/fair_value.py` | September pricer, kept as the record of what was used then. Ignores the slope of the smile; superseded |
| `src/kalshi_client.py` | RSA-PSS authenticated API client |
| `scripts/` | History export, P&L reconciliation, live snapshot, ladder scan, offline replay |
| `tests/` | 57 assertions on the pricer — measure, monotonicity, clock, fees, gate |
| `data/` | CSV exports of fills and settlements, plus recorded order books |

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt

cp .env.example .env            # then fill in your key IDs and key paths
python -c "import sys; sys.path.insert(0,'src'); from kalshi_client import Kalshi; print(Kalshi(trading=True).balance())"
```

Credentials are an API key ID paired with an RSA private key, created in Kalshi
account settings. The key ID and its private key are a matched set — crossing
two pairs returns `401 INCORRECT_API_KEY_SIGNATURE`.

**No credentials are committed to this repository.** `.gitignore` excludes
`*.key`, `*.pem` and `.env`; the client also accepts `KALSHI_*` environment
variables so secrets need never touch disk. A read-only key is used for market
data and a separate trading key for order entry, so research code cannot
accidentally transmit an order.

## Scope and honesty notes

- **The thesis is documented but not yet validated.** Cycle 1 was entered
  manually with no per-trade fair value recorded, so the +21.9% does not
  demonstrate that option-implied pricing predicts Kalshi settlement. The
  book-structure claims (flat blocks, impossible orderings) *are* confirmed on
  recorded data via `scripts/replay.py`. See
  [THESIS.md](THESIS.md#status-what-has-and-has-not-been-demonstrated).
- **One settlement cycle is not a track record.** n=8 positions. The +21.9% is a
  real, realised, verifiable number and it is also statistically meaningless as
  evidence of edge. Treated here as an operational baseline, nothing more.
- Open positions are marked by sweeping the bid ladder, never at mid. On thin
  books mid-marking overstated this portfolio by up to $99 at one point; see
  [`docs/LESSONS.md`](docs/LESSONS.md#marking).

## Licence

MIT — see [`LICENSE`](LICENSE).
