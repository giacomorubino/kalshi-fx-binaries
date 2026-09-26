#!/usr/bin/env python3
"""Live portfolio snapshot with honest marking.

Open binaries are marked by SWEEPING THE BID LADDER — the proceeds you would
actually receive selling into the book right now — not by mid-price. On thin
weekend books mid is an artifact: a market quoted 0.00/1.00 has a 50c "mid"
that means nothing. See docs/LESSONS.md.

Positions with no bid at all are flagged; their bid-mark of $0 is an absence
of quotes, not a valuation.

    python scripts/snapshot.py
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from kalshi_client import Kalshi  # noqa: E402

# Labelling lives in pnl.py so there is ONE implementation. Ticker strike
# conventions differ by product (range tickers name the bucket centre, rates
# tickers sit a tick below the stated strike), so both scripts read the
# exchange's own subtitle from data/markets.csv.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pnl import label, load_market_labels  # noqa: E402

load_market_labels()


def sweep(ladder, qty):
    """Proceeds from selling `qty` into a bid ladder, plus any unsellable rump."""
    rem, proceeds = qty, 0.0
    for px, size in sorted(ladder, reverse=True):
        take = min(rem, size)
        proceeds += take * px
        rem -= take
        if rem <= 0:
            break
    return proceeds, rem


def main():
    k = Kalshi(trading=True)
    bal = k.balance()
    cash = float(bal["balance_dollars"])

    print(f"snapshot {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    print(f"cash ${cash:.2f} | kalshi portfolio_value "
          f"${bal['portfolio_value'] / 100:.2f} | "
          f"resting orders {len(k.resting_orders()['orders'])}")

    positions = k.positions()["market_positions"]
    if not positions:
        print("\nno open positions.")
        return

    print()
    hdr = f"{'position':<26}{'sd':<4}{'qty':>8}{'avg':>7}{'cost':>8}" \
          f"{'bid':>6}{'ask':>6}{'wide':>6}{'exit$':>9}{'unreal':>9}"
    print(hdr)
    print("-" * len(hdr))

    tc = tb = 0.0
    warn = []
    for p in sorted(positions, key=lambda x: x["ticker"]):
        t = p["ticker"]
        q = float(p["position_fp"])
        side = "NO" if q < 0 else "YES"
        n = abs(q)
        cost = float(p["total_traded_dollars"])

        ob = k.orderbook(t)
        yes_bid, yes_ask, no_bid, no_ask = k.quote(t)
        bid, ask = (no_bid, no_ask) if side == "NO" else (yes_bid, yes_ask)
        raw_bid = bid
        bid = bid or 0.0
        ask = ask if ask is not None else 1.0

        key = "no_dollars" if side == "NO" else "yes_dollars"
        ladder = [(float(px), float(sz)) for px, sz in (ob.get(key) or [])]
        proceeds, rump = sweep(ladder, n)

        tc += cost
        tb += proceeds
        flag = ""
        if not raw_bid:
            flag = " *no bid"
            warn.append(label(t))
        elif rump > 0:
            flag = f" *{rump:g} unsellable"

        print(f"{label(t):<26}{side:<4}{n:>8.2f}{cost / n * 100:>6.1f}c"
              f"{cost:>8.2f}{bid:>6.2f}{ask:>6.2f}{(ask - bid) * 100:>5.0f}c"
              f"{proceeds:>9.2f}{proceeds - cost:>+9.2f}{flag}")

    print("-" * len(hdr))
    print(f"{'TOTAL':<26}{'':<4}{'':>8}{'':>7}{tc:>8.2f}{'':>6}{'':>6}{'':>6}"
          f"{tb:>9.2f}{tb - tc:>+9.2f}")
    print()
    print(f"equity (cash + bid-mark) : ${cash + tb:.2f}")
    if warn:
        print(f"\nWARNING: no bid posted for {', '.join(warn)}. Their $0 bid-mark is")
        print("an absence of quotes, not a loss. Do not read equity as fact.")


if __name__ == "__main__":
    main()
