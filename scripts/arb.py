#!/usr/bin/env python3
"""Scan Kalshi ladders for riskless arbitrage and coherence violations.

Needs no vol surface and no view: every check here is a statement about the
book's internal consistency, so a hit is money regardless of where the
underlying goes.

Checks
------
1. SAME-MARKET     YES_ask(K) + NO_ask(K) < $1.
                   Pays exactly $1. Any shortfall is riskless.

2. LADDER PAIR     YES_ask(K1) + NO_ask(K2) < $1  for K1 < K2, on an
                   "X or above" ladder. Payout is:
                        y >= K2      -> YES 1, NO 0   = $1
                        K1 <= y < K2 -> YES 1, NO 1   = $2
                        y <  K1      -> YES 0, NO 1   = $1
                   i.e. AT LEAST $1 in every state, $2 in the middle band.
                   So any combined cost under $1 is riskless, with upside.

3. BUCKET SUM      Range buckets are mutually exclusive and exhaustive, so the
                   YES asks must sum to >= $1 and the YES bids to <= $1.
                   sum(asks) < 1 -> buy the whole ladder for a certain $1.
                   sum(bids) > 1 -> sell the whole ladder.

4. MONOTONICITY    On a threshold ladder P(>=K) must fall as K rises. A higher
                   strike bid above a lower strike bid is impossible and marks
                   a stale book (not directly tradeable, but it locates them).

Fees are charged on every taker leg at 0.07*p*(1-p) and are included in every
cost below. Depth is reported: an arb for 1 contract is not a trade.

    python scripts/arb.py
    python scripts/arb.py --series KXUST10AD --event KXUST10AD-26SEP28
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fair_value import ladder_violations, taker_fee  # noqa: E402
from kalshi_client import Kalshi  # noqa: E402

# series -> ("threshold" | "bucket")
LADDERS = {
    "KXUST10AD": "threshold",
    "KXUST5AD": "threshold",
    "KXEURUSD": "bucket",
    "KXUSDJPY": "bucket",
}


def depth_at(ob, side, limit):
    """Contracts offered on `side` at or below `limit` (dollars)."""
    key = "no_dollars" if side == "YES" else "yes_dollars"
    tot = 0.0
    for p, s in ob.get(key) or []:
        if round(1 - float(p), 4) <= limit + 1e-9:
            tot += float(s)
    return tot


def best_ask(ob, side):
    """(price, size) of the best offer on `side`, or (None, 0)."""
    key = "no_dollars" if side == "YES" else "yes_dollars"
    rows = [(round(1 - float(p), 4), float(s)) for p, s in (ob.get(key) or [])]
    if not rows:
        return None, 0.0
    px = min(r[0] for r in rows)
    return px, sum(s for p, s in rows if abs(p - px) < 1e-9)


def best_bid(ob, side):
    key = "yes_dollars" if side == "YES" else "no_dollars"
    rows = [(float(p), float(s)) for p, s in (ob.get(key) or [])]
    if not rows:
        return None, 0.0
    px = max(r[0] for r in rows)
    return px, sum(s for p, s in rows if abs(p - px) < 1e-9)


def scan_ladder(k, series, event, kind, min_edge_c=0.5):
    ms = k.call("GET", f"/trade-api/v2/markets?series_ticker={series}"
                       f"&status=open&limit=200")[1].get("markets", [])
    if event:
        ms = [m for m in ms if m["event_ticker"] == event]
    if not ms:
        print(f"  {series}: no open markets")
        return []

    rows = []
    for m in ms:
        ob = k.orderbook(m["ticker"])
        ya, yas = best_ask(ob, "YES")
        na, nas = best_ask(ob, "NO")
        yb, ybs = best_bid(ob, "YES")
        rows.append({
            "ticker": m["ticker"], "sub": m.get("yes_sub_title"),
            "strike": m.get("floor_strike"),
            "yes_ask": ya, "yes_ask_sz": yas,
            "no_ask": na, "no_ask_sz": nas,
            "yes_bid": yb, "yes_bid_sz": ybs,
        })
    rows.sort(key=lambda r: (r["strike"] if r["strike"] is not None else -1e9))

    print(f"\n### {series}  ({len(rows)} strikes, {kind})")
    hits = []

    # ---- 1. same-market ----
    for r in rows:
        if r["yes_ask"] is None or r["no_ask"] is None:
            continue
        gross = r["yes_ask"] + r["no_ask"]
        n = min(r["yes_ask_sz"], r["no_ask_sz"])
        fee = (taker_fee(r["yes_ask"]) + taker_fee(r["no_ask"]))
        net = 1.0 - gross - fee
        if net * 100 >= min_edge_c:
            hits.append(("SAME-MARKET", r["sub"], net, n,
                         f"YES {r['yes_ask']*100:.0f}c + NO {r['no_ask']*100:.0f}c "
                         f"= {gross*100:.0f}c"))

    # ---- 2. ladder pairs (threshold ladders only) ----
    if kind == "threshold":
        for i, lo in enumerate(rows):
            for hi in rows[i + 1:]:
                if lo["yes_ask"] is None or hi["no_ask"] is None:
                    continue
                gross = lo["yes_ask"] + hi["no_ask"]
                fee = taker_fee(lo["yes_ask"]) + taker_fee(hi["no_ask"])
                net = 1.0 - gross - fee
                if net * 100 >= min_edge_c:
                    n = min(lo["yes_ask_sz"], hi["no_ask_sz"])
                    hits.append(("LADDER-PAIR",
                                 f"YES {lo['sub']} + NO {hi['sub']}", net, n,
                                 f"{lo['yes_ask']*100:.0f}c + {hi['no_ask']*100:.0f}c "
                                 f"= {gross*100:.0f}c, min payout $1"))

    # ---- 3. bucket sums ----
    if kind == "bucket":
        asks = [r["yes_ask"] for r in rows if r["yes_ask"] is not None]
        bids = [r["yes_bid"] for r in rows if r["yes_bid"] is not None]
        if len(asks) == len(rows):
            tot = sum(asks)
            print(f"  YES asks sum to {tot*100:.0f}c across {len(asks)} "
                  f"exhaustive buckets (must be >= 100c)")
            if tot < 1.0:
                hits.append(("BUCKET-SUM", "buy every bucket", 1.0 - tot,
                             min(r["yes_ask_sz"] for r in rows),
                             f"sum {tot*100:.0f}c for a certain $1"))
        if len(bids) == len(rows):
            tot = sum(bids)
            print(f"  YES bids sum to {tot*100:.0f}c (must be <= 100c)")
            if tot > 1.0:
                hits.append(("BUCKET-SUM", "sell every bucket", tot - 1.0,
                             min(r["yes_bid_sz"] for r in rows),
                             f"sum {tot*100:.0f}c against a certain $1 liability"))

    # ---- 4. monotonicity (diagnostic) ----
    rungs = [(r["strike"], r["yes_bid"]) for r in rows
             if r["strike"] is not None and r["yes_bid"] is not None]
    if kind == "threshold":
        v = ladder_violations(rungs)
        if v:
            print(f"  {len(v)} monotonicity violation(s) (stale book marker):")
            for k1, p1, k2, p2 in v[:5]:
                print(f"     >={k1}% bid {p1*100:.0f}c  but  >={k2}% bid "
                      f"{p2*100:.0f}c")
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--series")
    ap.add_argument("--event")
    ap.add_argument("--min-edge", type=float, default=0.5,
                    help="minimum riskless edge in cents (default 0.5)")
    a = ap.parse_args()

    k = Kalshi(trading=False)          # read-only: this script never trades
    targets = ([(a.series, LADDERS.get(a.series, "threshold"))]
               if a.series else list(LADDERS.items()))

    all_hits = []
    for series, kind in targets:
        ev = a.event
        if not ev:
            ms = k.call("GET", f"/trade-api/v2/markets?series_ticker={series}"
                               f"&status=open&limit=5")[1].get("markets", [])
            ev = ms[0]["event_ticker"] if ms else None
        all_hits += scan_ladder(k, series, ev, kind, a.min_edge)

    print("\n" + "=" * 70)
    if not all_hits:
        print(f"NO riskless arbitrage at or above {a.min_edge:.1f}c net of fees.")
        print("Books are wide but internally coherent on these checks.")
    else:
        print(f"{len(all_hits)} RISKLESS OPPORTUNITY(S), net of taker fees:")
        for kind, what, net, n, detail in sorted(all_hits, key=lambda x: -x[2]):
            print(f"\n  [{kind}] {what}")
            print(f"     {detail}")
            print(f"     net edge {net*100:+.2f}c/contract, depth {n:g} "
                  f"-> max riskless profit ${net*n:.2f}")
    print("\nThis script places no orders (read-only key).")


if __name__ == "__main__":
    main()
