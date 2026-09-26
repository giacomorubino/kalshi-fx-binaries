#!/usr/bin/env python3
"""Scan a Kalshi FX ladder against option-implied fair value.

Joins the live Kalshi order book to the digital pricer in src/fair_value.py and
reports, per strike, the option-implied probability, the two asks, and the edge
net of taker fees on whichever side is cheap.

Vol inputs are NOT bundled and cannot be fetched here -- supply ATM vol, 25d
risk reversal and 25d butterfly from your own source (e.g. Bloomberg), plus the
forward points to the settlement date. The calibration gate in THESIS.md is
enforced before any edge is reported: pass --ref-strike and --ref-digital with a
value your reference pricer produced for the same strike, or pass
--skip-gate to scan without it (edges are then flagged UNGATED).

    python scripts/scan.py --series KXUSDSEKAW \
        --spot 9.7950 --fwd-points -0.0012 \
        --atm 8.25 --rr25 0.40 --bf25 0.15 \
        --ref-strike 9.8070 --ref-digital 0.561

Vol arguments are in vol points (8.25 = 8.25%); prices print in cents.
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fair_value import (  # noqa: E402
    PAIRS, SERIES_PAIR, VolQuote, business_tau, calibration_residual, edge,
    fair_value, flat_blocks, gate, ladder_violations,
)
from kalshi_client import Kalshi  # noqa: E402


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--series", required=True, help="e.g. KXUSDSEKAW")
    ap.add_argument("--spot", type=float, required=True)
    ap.add_argument("--fwd-points", type=float, default=0.0,
                    help="additive points to spot for the forward to settlement")
    ap.add_argument("--atm", type=float, required=True, help="ATM vol in points")
    ap.add_argument("--rr25", type=float, default=0.0, help="25d risk reversal, points")
    ap.add_argument("--bf25", type=float, default=0.0, help="25d butterfly, points")
    ap.add_argument("--ref-strike", type=float,
                    help="strike your reference pricer quoted")
    ap.add_argument("--ref-digital", type=float,
                    help="reference P(above ref-strike), 0..1")
    ap.add_argument("--skip-gate", action="store_true",
                    help="scan without the calibration gate (edges flagged UNGATED)")
    ap.add_argument("--min-edge", type=float, default=2.0,
                    help="report strikes with edge >= this many cents (default 2)")
    return ap.parse_args()


def main():
    a = parse_args()
    pair_name = SERIES_PAIR.get(a.series)
    if not pair_name:
        sys.exit(f"unknown series {a.series}; known: {', '.join(sorted(SERIES_PAIR))}")
    pair = PAIRS[pair_name]
    vol = VolQuote(atm=a.atm / 100.0, rr25=a.rr25 / 100.0, bf25=a.bf25 / 100.0)

    k = Kalshi(trading=False)          # read-only key: this script never trades
    markets = k.markets(a.series)["markets"]
    if not markets:
        sys.exit(f"no open markets for {a.series}")

    settle = datetime.fromisoformat(
        markets[0]["close_time"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    tau = business_tau(now, settle)

    print(f"{pair_name}  series {a.series}")
    print(f"  spot {a.spot}  fwd {a.spot + a.fwd_points:.6g}  "
          f"vol {a.atm:.2f}/{a.rr25:+.2f}/{a.bf25:+.2f}")
    print(f"  settles {settle.isoformat()}  tau {tau:.6f} business-yr "
          f"({tau * 252:.2f} business days)")

    if tau <= 0:
        sys.exit("  contract has already settled")

    # ---- calibration gate ----
    ungated = False
    if a.ref_strike is not None and a.ref_digital is not None:
        res = calibration_residual(pair, a.spot, a.fwd_points, a.ref_strike,
                                   vol, tau, a.ref_digital)
        ok = gate(res)
        print(f"  calibration: model vs reference at {a.ref_strike} "
              f"residual {res * 100:.2f}c -> {'PASS' if ok else 'FAIL'}")
        if not ok:
            sys.exit("  GATE FAILED: residual > 1c is a convention error, "
                     "not an opportunity. Not scanning.")
    elif a.skip_gate:
        ungated = True
        print("  calibration: SKIPPED (--skip-gate); edges below are UNGATED")
    else:
        sys.exit("  no calibration reference given. Pass --ref-strike/--ref-digital, "
                 "or --skip-gate to override.")

    # ---- build the ladder ----
    rows, rungs = [], []
    for m in sorted(markets, key=lambda x: x.get("floor_strike") or 0):
        strike = m.get("floor_strike")
        if strike is None:
            continue
        yes_bid, yes_ask, no_bid, no_ask = k.quote(m["ticker"])
        fv = fair_value(pair, a.spot, a.fwd_points, strike, vol, tau)
        e = edge(fv, yes_ask, no_ask)
        rows.append((m["ticker"], strike, fv, yes_bid, yes_ask, no_bid, no_ask, e))
        if yes_bid is not None:
            rungs.append((strike, yes_bid))

    print()
    print(f"{'strike':>10}{'fair':>7}{'yes_bid':>9}{'yes_ask':>9}"
          f"{'no_ask':>8}{'side':>6}{'edge':>8}")
    print("-" * 57)
    tradeable = []
    for tkr, strike, fv, yb, ya, nb, na, e in rows:
        mark = ""
        if e and e.edge * 100 >= a.min_edge:
            mark = "  <=="
            tradeable.append((tkr, strike, e))
        print(f"{strike:>10.4f}{fv * 100:>6.1f}c"
              f"{'--' if yb is None else f'{yb * 100:.0f}c':>9}"
              f"{'--' if ya is None else f'{ya * 100:.0f}c':>9}"
              f"{'--' if na is None else f'{na * 100:.0f}c':>8}"
              f"{(e.side if e else '--'):>6}"
              f"{(f'{e.edge * 100:+.1f}c' if e else '--'):>8}{mark}")

    # ---- book hygiene: the staleness signals from THESIS.md ----
    print()
    viol = ladder_violations(rungs)
    blocks = flat_blocks(rungs)
    if viol:
        print(f"NON-MONOTONIC ladder: {len(viol)} violation(s) -- stale/one-sided quotes")
        for k1, p1, k2, p2 in viol[:5]:
            print(f"   >{k1:.4f} bid {p1 * 100:.0f}c but >{k2:.4f} bid {p2 * 100:.0f}c "
                  f"(higher strike cannot be more likely)")
    if blocks:
        print(f"FLAT BLOCKS: {len(blocks)} run(s) of >=3 equal quotes -- zero-vol quoting")
        for b in blocks[:5]:
            print(f"   {len(b)} strikes {b[0]:.4f}..{b[-1]:.4f} at one price")
    if not viol and not blocks:
        print("book hygiene: ladder monotonic, no flat blocks")

    print()
    if tradeable:
        print(f"{len(tradeable)} strike(s) with edge >= {a.min_edge:.1f}c"
              + ("  [UNGATED]" if ungated else ""))
        for tkr, strike, e in sorted(tradeable, key=lambda x: -x[2].edge):
            print(f"   {tkr}  {e.side} @ {e.ask * 100:.0f}c  "
                  f"fair {e.fair_side * 100:.1f}c  edge {e.edge * 100:+.1f}c")
    else:
        print(f"no strike clears {a.min_edge:.1f}c of edge net of fees")

    print("\nThis script does not place orders. It uses the read-only key.")


if __name__ == "__main__":
    main()
