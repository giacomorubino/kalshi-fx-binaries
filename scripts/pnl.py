#!/usr/bin/env python3
"""Compute realised P&L per position and per settlement cycle from data/*.csv.

Everything here is reconciled against the exchange's own fill and settlement
records, so the totals can be checked independently of any running commentary.

    python scripts/pnl.py            # summary
    python scripts/pnl.py --md       # GitHub-flavoured markdown tables
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
STARTING_CAPITAL = 85.00

# Human labels for tickers. KX<PAIR>AW-<YYMMMDD>-<strike>
PAIRS = {"KXUSDCHFAW": "USDCHF", "KXGBPUSDAW": "GBPUSD",
         "KXUSDBRLAW": "USDBRL", "KXUSDSEKAW": "USDSEK"}


def label(ticker):
    series, _, strike = ticker.split("-")
    return f"{PAIRS.get(series, series)} >{float(strike):g}"


def cycle_of(ticker):
    """Settlement cycle = the expiry date embedded in the ticker."""
    return ticker.split("-")[1]


def read(name):
    with open(DATA / name, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def build():
    """Aggregate fills into positions, then join settlement outcomes onto them."""
    pos = defaultdict(lambda: {"qty": 0.0, "cost": 0.0, "fees": 0.0,
                               "side": None, "taker_fills": 0, "maker_fills": 0})
    for f in read("fills.csv"):
        p = pos[f["ticker"]]
        n = float(f["count_fp"])
        px = float(f["no_price_dollars"] if f["outcome_side"] == "no"
                   else f["yes_price_dollars"])
        p["qty"] += n
        p["cost"] += n * px
        p["fees"] += float(f["fee_cost"])
        p["side"] = f["outcome_side"].upper()
        p["taker_fills" if f["is_taker"] == "True" else "maker_fills"] += 1

    for s in read("settlements.csv"):
        t = s["ticker"]
        if t not in pos:
            continue
        pos[t]["revenue"] = float(s["revenue"]) / 100.0
        pos[t]["result"] = s["market_result"]
        pos[t]["settled"] = s["settled_time"][:10]

    for t, p in pos.items():
        p["ticker"] = t
        p["label"] = label(t)
        p["cycle"] = cycle_of(t)
        p["avg"] = p["cost"] / p["qty"] if p["qty"] else 0.0
        if "revenue" in p:                      # settled
            p["net"] = p["revenue"] - p["cost"] - p["fees"]
            p["won"] = p["revenue"] > 0
        else:                                   # still open
            p["net"] = None
    return pos


def main():
    md = "--md" in sys.argv
    pos = build()
    settled = [p for p in pos.values() if p["net"] is not None]
    open_ = [p for p in pos.values() if p["net"] is None]
    settled.sort(key=lambda p: -p["net"])

    hdr = ["Position", "Side", "Qty", "Avg", "Cost", "Result", "Payout", "Fees", "Net"]
    rows = [[p["label"], p["side"], f"{p['qty']:g}", f"{p['avg'] * 100:.1f}c",
             f"${p['cost']:.2f}", ("WIN" if p["won"] else "LOSS"),
             f"${p['revenue']:.2f}", f"${p['fees']:.2f}", f"${p['net']:+.2f}"]
            for p in settled]

    tc = sum(p["cost"] for p in settled)
    tr = sum(p["revenue"] for p in settled)
    tf = sum(p["fees"] for p in settled)
    tn = tr - tc - tf

    if md:
        print("| " + " | ".join(hdr) + " |")
        print("|" + "|".join(["---"] * len(hdr)) + "|")
        for r in rows:
            print("| " + " | ".join(r) + " |")
        print(f"| **Total** | | | | **${tc:.2f}** | "
              f"**{sum(p['won'] for p in settled)}W/{sum(not p['won'] for p in settled)}L** | "
              f"**${tr:.2f}** | **${tf:.2f}** | **${tn:+.2f}** |")
    else:
        w = [max(len(hdr[i]), max((len(r[i]) for r in rows), default=0))
             for i in range(len(hdr))]
        print("  ".join(h.ljust(w[i]) for i, h in enumerate(hdr)))
        print("  ".join("-" * w[i] for i in range(len(hdr))))
        for r in rows:
            print("  ".join(c.ljust(w[i]) for i, c in enumerate(r)))

    print()
    print(f"settled positions : {len(settled)}  "
          f"({sum(p['won'] for p in settled)}W / {sum(not p['won'] for p in settled)}L, "
          f"hit rate {sum(p['won'] for p in settled) / len(settled) * 100:.0f}%)")
    print(f"capital deployed  : ${tc:.2f}")
    print(f"gross payout      : ${tr:.2f}")
    print(f"fees              : ${tf:.2f}")
    print(f"REALISED P&L      : ${tn:+.2f}  ({tn / tc * 100:+.1f}% on deployed)")
    print(f"account           : ${STARTING_CAPITAL:.2f} -> ${STARTING_CAPITAL + tn:.2f}  "
          f"({tn / STARTING_CAPITAL * 100:+.1f}% on starting capital)")
    if open_:
        print(f"\nopen positions    : {len(open_)} (not yet settled, excluded above)")
        for p in open_:
            print(f"   {p['label']:<15} {p['side']:<3} {p['qty']:g} @ {p['avg'] * 100:.1f}c "
                  f"cost ${p['cost']:.2f}")

    # fee efficiency: maker fills are free, taker fills are not
    tk = sum(p["taker_fills"] for p in pos.values())
    mk = sum(p["maker_fills"] for p in pos.values())
    print(f"\nfill mix          : {tk} taker / {mk} maker  "
          f"(fees ${tf:.2f} = {tf / tc * 100:.1f}% of deployed)")


if __name__ == "__main__":
    main()
