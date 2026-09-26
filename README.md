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
```

## Current standing

| | |
|---|---|
| **Starting capital** | $85.00 |
| **Current balance** | **$103.66** |
| **Realised P&L** | **+$18.65 (+21.9%)** |
| Capital deployed | $54.62 |
| Return on deployed capital | +34.2% |
| Settlement cycles completed | 1 (25 Sep 2026) |
| Positions settled | 8 — **3 win / 5 loss (38% hit rate)** |
| Fees paid | $1.72 (3.1% of deployed) |
| Open positions | 0 |

Profitable at a 38% hit rate because the winners were bought at 13–16c and pay
$1. Position-level detail is in [`PNL.md`](PNL.md); every individual order,
including the ones that never filled, is in [`TRADE_LOG.md`](TRADE_LOG.md).

## Repository layout

| Path | Contents |
|---|---|
| [`STRATEGY.md`](STRATEGY.md) | Execution framework, structures, sizing and marking rules |
| [`TRADE_LOG.md`](TRADE_LOG.md) | Chronological log of every order — filled, partial and cancelled |
| [`PNL.md`](PNL.md) | Position-level and cycle-level realised P&L |
| [`docs/API_NOTES.md`](docs/API_NOTES.md) | Kalshi API reference: auth, the YES-centric order model, orderbook semantics |
| [`docs/LESSONS.md`](docs/LESSONS.md) | Post-mortem — what worked, what cost money, what to change |
| `src/kalshi_client.py` | RSA-PSS authenticated API client |
| `scripts/` | History export, P&L reconciliation, live snapshot |
| `data/` | CSV exports of fills and settlements (source of truth) |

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

- **Directional strike selection is discretionary and operator-supplied.** It is
  not modelled, backtested or signal-driven. `STRATEGY.md` documents the
  *execution* framework only; the thesis section is explicitly marked open.
- **One settlement cycle is not a track record.** n=8 positions. The +21.9% is a
  real, realised, verifiable number and it is also statistically meaningless as
  evidence of edge. Treated here as an operational baseline, nothing more.
- Open positions are marked by sweeping the bid ladder, never at mid. On thin
  books mid-marking overstated this portfolio by up to $99 at one point; see
  [`docs/LESSONS.md`](docs/LESSONS.md#marking).

## Licence

MIT — see [`LICENSE`](LICENSE).
