#!/usr/bin/env python3
"""Compute realised P&L per position and per settlement cycle from data/*.csv.

Everything here is reconciled against the exchange's own fill and settlement
records, so the totals can be checked independently of any running commentary.

    python scripts/pnl.py            # summary
    python scripts/pnl.py --md       # GitHub-flavoured markdown tables
    python scripts/pnl.py --fx       # FX contracts only
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
STARTING_CAPITAL = 85.00

# Human labels. Preferred source is the exchange's own subtitle, captured in
# data/markets.csv by export_history.py, because ticker strike conventions are
# NOT uniform across products:
#   FX above/below  KXUSDCHFAW-26SEP25-0.8250  -> "Above 0.825"        (ticker = strike)
#   FX range        KXEURUSD-26SEP2810-B1.137  -> "1.13600 to 1.13799" (ticker = centre)
#   rates threshold KXUST10AD-26SEP28-T5.17    -> "5.18% or above"     (ticker = strike - 1 tick)
# Parsing the ticker instead silently mislabels two of those three.
SERIES_NAME = {"KXUSDCHFAW": "USDCHF", "KXGBPUSDAW": "GBPUSD",
               "KXUSDBRLAW": "USDBRL", "KXUSDSEKAW": "USDSEK",
               "KXUSDMXNAW": "USDMXN", "KXEURUSDAW": "EURUSD",
               "KXEURUSD": "EURUSD", "KXUSDJPY": "USDJPY",
               "KXUST10AD": "UST10Y", "KXUST5AD": "UST5Y"}

_SUBTITLES = {}


def load_market_labels():
    """Populate the ticker -> subtitle map, if markets.csv has been exported."""
    path = DATA / "markets.csv"
    if not path.exists():
        return
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            _SUBTITLES[r["ticker"]] = (r.get("series_ticker", ""),
                                       r.get("yes_sub_title", ""))


def label(ticker):
    series, sub = _SUBTITLES.get(ticker, ("", ""))
    code = series or ticker.split("-")[0]
    name = SERIES_NAME.get(code) or (code[2:8] if code.startswith("KX") and len(code) >= 8 else code)
    if sub:
        sub = sub.replace(" to ", "-").replace(" or above", "+")
        return f"{name} {sub}"
    return f"{name} {ticker.split('-')[-1]}"   # fallback: raw ticker field


def cycle_of(ticker):
    """Settlement cycle = the expiry date embedded in the ticker."""
    return ticker.split("-")[1]


def read(name):
    with open(DATA / name, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def build():
    """Aggregate fills into positions, then join settlement outcomes onto them."""
    load_market_labels()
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
    fx = "--fx" in sys.argv                     # FX contracts only: leave out Treasury-yield markets
    pos = build()
    if fx:
        pos = {t: p for t, p in pos.items() if not t.startswith("KXUST")}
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
    # Cash reconciliation. Realised P&L alone overstates the balance while
    # positions are open, because their premium and fees have already left
    # the account. This line must match the API balance to the cent.
    oc = sum(p["cost"] for p in open_)
    of = sum(p["fees"] for p in open_)
    if not fx:                                  # account-level lines only make sense for the whole account
        print(f"cash              : ${STARTING_CAPITAL:.2f} start {tn:+.2f} realised "
              f"-{oc:.2f} open premium -{of:.2f} open fees "
              f"= ${STARTING_CAPITAL + tn - oc - of:.2f}")
        print(f"return on start   : {tn / STARTING_CAPITAL * 100:+.1f}% realised "
              f"(excludes {len(open_)} open position(s) at ${oc:.2f} cost)")
    if open_:
        print(f"\nopen positions    : {len(open_)} (not yet settled, excluded above)")
        for p in open_:
            print(f"   {p['label']:<26} {p['side']:<3} {p['qty']:>6g} @ {p['avg'] * 100:>5.1f}c "
                  f"cost ${p['cost']:.2f}")

    # Fee efficiency: maker fills are free, taker fills are not. Scoped across
    # ALL fills (open positions included) and broken out, so it is not silently
    # mixed with the settled-only P&L above.
    tk = sum(p["taker_fills"] for p in pos.values())
    mk = sum(p["maker_fills"] for p in pos.values())
    all_cost = sum(p["cost"] for p in pos.values())
    all_fees = sum(p["fees"] for p in pos.values())
    print(f"\nall fills         : {tk} taker / {mk} maker over {len(pos)} positions")
    print(f"total deployed    : ${all_cost:.2f}  fees ${all_fees:.2f} "
          f"({all_fees / all_cost * 100:.1f}%)")
    print(f"  settled         : ${tc:.2f}  fees ${tf:.2f} ({tf / tc * 100:.1f}%)")
    if open_:
        oc = sum(p["cost"] for p in open_)
        of = sum(p["fees"] for p in open_)
        print(f"  open            : ${oc:.2f}  fees ${of:.2f} ({of / oc * 100:.1f}%)")


if __name__ == "__main__":
    main()
