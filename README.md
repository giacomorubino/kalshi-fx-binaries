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

| | |
|---|---|
| **Starting capital** | $85.00 |
| **Realised P&L** | **+$86.04** on 13 settled positions |
| Return on deployed capital (settled) | +86.0% |
| Positions settled | 13 — **5 win / 8 loss (38% hit rate)** |
| **Cash** | **$115.08** (+35.4% on start, and the floor) |
| Open positions | 4 rates legs, cost $53.11, settle 28 Sep 19:30 UTC |
| Equity at cost basis | $168.19 |
| Fees paid to date | $6.74 (4.4% of $153.18 deployed) |

Profitable at a 38% hit rate because the winners are bought at 4–16c and pay
$1: in cycle 2 a single EUR/USD bucket bought at 10c returned $100. The four open
rates legs are **carried at cost, not marked**, though at last read the market
priced each at a 3–10% chance of paying — so treat $115.08 cash as the realistic
account value, not $168.19 (see [Marking](PNL.md#marking-history-why-interim-valuations-were-unreliable)).
Position-level detail is in [`PNL.md`](PNL.md); every individual order, including
the ones that never filled, is in [`TRADE_LOG.md`](TRADE_LOG.md).

## Repository layout

| Path | Contents |
|---|---|
| [`THESIS.md`](THESIS.md) | Why the mispricing exists, the digital pricing method, and what is / is not yet demonstrated |
| [`STRATEGY.md`](STRATEGY.md) | Execution framework, structures, sizing and marking rules |
| [`TRADE_LOG.md`](TRADE_LOG.md) | Chronological log of every order — filled, partial and cancelled |
| [`PNL.md`](PNL.md) | Position-level and cycle-level realised P&L |
| [`docs/API_NOTES.md`](docs/API_NOTES.md) | Kalshi API reference: auth, the YES-centric order model, orderbook semantics |
| [`docs/LESSONS.md`](docs/LESSONS.md) | Post-mortem — what worked, what cost money, what to change |
| `src/fair_value.py` | Option-implied digital pricer: smile, payout measure, business-time clock, fees, edge |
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
