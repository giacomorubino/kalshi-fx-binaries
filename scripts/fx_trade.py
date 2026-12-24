#!/usr/bin/env python3
"""Order side of the Kalshi FX system.

With "auto_send": true in config.json the scheduled scan calls auto_send() below and its tickets go
out without a prompt, inside the caps in config.json. With it false, nothing is bought unless you run this.

    python scripts/fx_trade.py              review the scanner's tickets, confirm each one, send it
    python scripts/fx_trade.py --dry-run    the same, but only print the orders
    python scripts/fx_trade.py status       cash, positions, resting orders
    python scripts/fx_trade.py manage       test resting orders against the cancel rules (--live cancels)
    python scripts/fx_trade.py rest TICKER YES|NO CENTS COUNT [--minutes 30]
                                            a resting bid that the EXCHANGE expires by itself

Tickets go out immediate-or-cancel: they take what is offered at or below the limit and the
rest is cancelled at once, so a ticket can never be left resting.
"""
import argparse, csv, json, sys, time, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import fx_scan as S
from kalshi_client import Kalshi

CFG = S.CFG
ORDERS = "/trade-api/v2/portfolio/events/orders"
LOG = S.OUT / "trades.csv"
CONFIG = ROOT / "config.json"
AUTO = S.OUT / "auto_state.json"
LOGF = ["ts", "ticker", "side", "limit", "count", "filled", "avg_price", "fair", "worst", "edge", "tier", "why", "order_id", "http"]


def body(ticker, outcome, price, count, tif, expiry=None, post_only=False):
    """Kalshi's order API only knows YES: buying NO at p is selling YES at 1 - p."""
    yes = price if outcome == "YES" else 1 - price
    b = {"ticker": ticker, "client_order_id": str(uuid.uuid4()),
         "side": "bid" if outcome == "YES" else "ask", "count": f"{count:.2f}", "price": f"{round(yes, 4):.4f}",
         "time_in_force": tif, "self_trade_prevention_type": "taker_at_cross", "post_only": post_only,
         "cancel_order_on_pause": False, "reduce_only": False, "subaccount": 0, "exchange_index": 0}
    if expiry:
        b["expiration_time"] = int(expiry.timestamp())           # the exchange cancels it at this time
    return b


def send(b):
    sc, r = Kalshi(trading=True).call("POST", ORDERS, b)
    o = r.get("order", r) if isinstance(r, dict) else {}
    return sc, r, float(o.get("fill_count") or 0), o.get("average_fill_price"), o.get("order_id", "")


def log(t, filled, avg, oid, sc):
    new = not LOG.exists()
    with LOG.open("a", newline="", encoding="utf-8") as h:
        w = csv.DictWriter(h, fieldnames=LOGF, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(dict(t, ts=S.utc().isoformat(timespec="seconds"), filled=filled, avg_price=avg, order_id=oid, http=sc))


def ask_user(q):
    try:
        return input(q).strip().lower()
    except EOFError:
        return "n"


def review(dry):
    p = S.OUT / "tickets.json"
    tks = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    now = S.utc()
    live = [t for t in tks if datetime.fromisoformat(t["valid_until"]) > now]
    if not live:
        print("No current tickets" + (": the last ones have expired, run fx_scan.py again." if tks else "."))
        return
    print(f"{len(live)} ticket(s). Re-checking each against live LSEG and Kalshi prices...\n")
    _, rows, _, _, _ = S.run(only={t["ticker"] for t in live})
    by = {r["ticker"]: r for r in rows}
    held = {}                                         # LOCK: second leg is sized to what the first leg filled
    for t in live:
        r = by.get(t["ticker"])
        cur = (r["yes_ask"] if t["side"] == "YES" else r["no_ask"]) if r else ""
        head = f"{t['tier']} buy {t['count']} {t['side']} {t['ticker']} up to {t['limit'] * 100:.0f}c (about ${t['cost']:.2f})"
        if cur == "" or cur > t["limit"] + 1e-9:
            print(f"SKIP  {head}\n      the offer is gone (best is now {'none' if cur == '' else f'{cur * 100:.0f}c'})\n")
            continue
        n = t["count"]
        if t["tier"] == "LOCK":
            if t["event"] in held:
                n = int(held[t["event"]])
                if n < 1:
                    print(f"SKIP  {head}\n      first leg did not fill, so this leg is not sent\n")
                    continue
        else:
            ok = r["side"] == t["side"] and (r["status"] == t["tier"] or (r["status"] == "SIGNAL" and t["tier"] == "PROBE"))
            if not ok:
                print(f"SKIP  {head}\n      no longer passes ({r['status'] or 'edge below minimum'}): "
                      f"edge {r['edge'] * 100:+.0f}c, worst {r['worst'] * 100:+.0f}c\n")
                continue
            n = int(min(n, sum(s for q, s in r["_levels"] if q <= t["limit"] + 1e-9)))
            if n < 1:
                print(f"SKIP  {head}\n      nothing left at that price\n")
                continue
            print(f"      now: fair {r['_fair_side'] * 100:.0f}c, edge {r['edge'] * 100:+.0f}c, worst {r['worst'] * 100:+.0f}c")
        b = body(t["ticker"], t["side"], t["limit"], n, "immediate_or_cancel")
        print(f"      {head.replace(str(t['count']), str(n), 1)}\n      why: {t['why']}")
        if dry:
            print(f"      DRY RUN, would send: {json.dumps(b)}\n")
            if t["tier"] == "LOCK":
                held.setdefault(t["event"], n)
            continue
        a = ask_user("      Send this order? [y/n/q] ")
        if a == "q":
            break
        if a != "y":
            print("      not sent\n")
            if t["tier"] == "LOCK":
                held.setdefault(t["event"], 0)
            continue
        sc, resp, filled, avg, oid = send(b)
        log(t, filled, avg, oid, sc)
        if sc not in (200, 201):
            print(f"      REJECTED ({sc}): {str(resp)[:300]}\n")
            filled = 0
        else:
            print(f"      filled {filled:g} of {n}" + (f" at an average {float(avg) * 100:.1f}c YES-price" if avg else "")
                  + ". Unfilled remainder cancelled by the exchange.\n")
        if t["tier"] == "LOCK":
            if t["event"] in held and filled < held[t["event"]]:
                print(f"      WARNING: legs unbalanced, first leg {held[t['event']]:g} vs this leg {filled:g}.\n")
            held.setdefault(t["event"], filled)


def breaker(reason):
    """Fail closed: switch automatic sending off in config.json and say why."""
    c = json.loads(CONFIG.read_text(encoding="utf-8"))
    c["auto_send"] = False
    CONFIG.write_text(json.dumps(c, indent=2), encoding="utf-8")
    CFG["auto_send"] = False
    with (S.OUT / "errors.log").open("a", encoding="utf-8") as h:
        h.write(f"{S.utc():%d %b %H:%M} automatic sending switched off: {reason}\n")
    S.notify("Kalshi FX: automatic sending switched OFF", reason[:150])
    return f'AUTOMATIC SENDING SWITCHED OFF: {reason}. Set "auto_send": true in config.json to turn it back on.'


def position(ticker):
    """Contracts held in one market, + for YES and - for NO. None if Kalshi cannot be read."""
    sc, r = S.kread(f"/trade-api/v2/portfolio/positions?ticker={ticker}&limit=100")
    if sc != 200 or not isinstance(r, dict):
        return None
    return sum(float(p.get("position_fp") or p.get("position") or 0)
               for p in r.get("market_positions") or [] if p.get("ticker") == ticker)


def auto_send(tks, known):
    """Scheduled sending with no prompt: the same immediate-or-cancel orders review() sends.

    Fails closed. Nothing goes out if cash or positions could not be read. A rejection stops the
    pass. Sending switches itself off if a reported fill does not show up as the expected position,
    or if three passes in a row fail."""
    now = S.utc()
    live = [t for t in tks if datetime.fromisoformat(t["valid_until"]) > now]
    if not live:
        return "Automatic sending: on, nothing to send."
    if not known:
        return "Automatic sending: nothing sent, cash or positions could not be read from Kalshi."
    st = json.loads(AUTO.read_text()) if AUTO.exists() else {}
    out, held, bought, bad, tripped = ["Automatic sending:"], {}, [], None, False
    for t in live:
        n = t["count"]
        if t["tier"] == "LOCK" and t["event"] in held:
            n = int(held[t["event"]])                 # second leg matches what the first leg filled
            if n < 1:
                continue
        name = f"{n} {t['side']} {t['ticker']} up to {t['limit'] * 100:.0f}c"
        before = position(t["ticker"])
        if before is None:
            bad = f"could not read the position in {t['ticker']} before ordering"
            break
        try:
            sc, resp, filled, avg, oid = send(body(t["ticker"], t["side"], t["limit"], n, "immediate_or_cancel"))
        except Exception as e:
            bad = f"no answer from Kalshi for {name} ({type(e).__name__}); it may or may not have traded"
            break
        log(t, filled, avg, oid, sc)
        if sc not in (200, 201):
            bad = f"Kalshi rejected {name} (HTTP {sc}): {str(resp)[:160]}"
            break
        if t["tier"] == "LOCK":
            if t["event"] in held and filled < held[t["event"]]:
                out.append(f"  WARNING: locked pair on {t['event']} is unbalanced, {held[t['event']]:g} vs {filled:g}")
            held.setdefault(t["event"], filled)
        if filled <= 0:
            out.append(f"  nothing filled: {name} (the offer had gone)")
            continue
        want, after = (filled if t["side"] == "YES" else -filled), None
        for _ in range(4):                            # the fill must show up as a position on the right side
            after = position(t["ticker"])
            if after is not None and abs(after - before - want) < 0.011:
                break
            time.sleep(1.5)
        else:
            out.append(f"  sent {name}: Kalshi reported {filled:g} filled")
            out.append("  " + breaker(f"after {name} Kalshi reported {filled:g} filled but the position went "
                                      f"from {before:g} to {after}, expected a change of {want:+g}"))
            tripped = True
            break
        paid = (float(avg) if t["side"] == "YES" else 1 - float(avg)) if avg else t["limit"]
        line = (f"BOUGHT {filled:g} {t['side']} {t['ticker']} at {paid * 100:.1f}c, ${filled * paid:.2f} "
                f"[{t['tier']}, fair {t['fair'] * 100:.0f}c, worst-case edge {t['worst'] * 100:+.0f}c]")
        out.append("  " + line)
        bought.append(line)
    if bad:
        st["fails"] = st.get("fails", 0) + 1
        out.append(f"  STOPPED for this pass: {bad}")
        if st["fails"] >= 3:
            out.append("  " + breaker(f"three passes in a row failed, the last one: {bad}"))
            st["fails"] = 0
    elif not tripped:
        st["fails"] = 0
    AUTO.write_text(json.dumps(st))
    if bought:
        S.notify(f"Kalshi FX: bought {len(bought)} position{'s' * (len(bought) > 1)}", bought[0])
    return "\n".join(out)


def status():
    sc, b = S.kread("/trade-api/v2/portfolio/balance")
    print(f"Cash ${float(b['balance_dollars']):.2f}, open positions worth ${float(b.get('portfolio_value_dollars') or 0):.2f}"
          if sc == 200 else f"balance: HTTP {sc}")
    sc, r = S.kread("/trade-api/v2/portfolio/positions?limit=200")
    for p in (r.get("market_positions", []) if sc == 200 else []):
        if float(p.get("position_fp") or 0):
            print(f"  position {p['ticker']}: {p.get('position_fp')} (+ is YES, - is NO)")
    print(manage(live=False))


def parse(o, now):
    """Read one resting order. Returns None for anything not clearly understood."""
    try:
        if str(o.get("action", "buy")).lower() != "buy":
            return None
        side = str(o.get("outcome_side") or o.get("side") or "").lower()
        yp, npx = o.get("yes_price_dollars") or o.get("price"), o.get("no_price_dollars")
        if side in ("yes", "bid"):
            outcome, price = "YES", float(yp)
        elif side in ("no", "ask"):
            outcome, price = "NO", float(npx) if npx else 1 - float(yp)
        else:
            return None
        ct = o.get("created_time")
        age = (now - datetime.fromisoformat(ct.replace("Z", "+00:00"))).total_seconds() / 60 if ct else None
        return dict(id=o["order_id"], ticker=o["ticker"], side=outcome, price=price, age_min=age,
                    left=float(o.get("remaining_count_fp") or o.get("remaining_count") or 0))
    except Exception:
        return None


def verdict(p, r, now):
    """Why a resting order should go, or None to leave it working."""
    if r is None:
        return "its contract is no longer priced (settling, or no data)"
    mins = (datetime.fromisoformat(r["eff"]) - now).total_seconds() / 60
    if mins < CFG["rest_cutoff_minutes"]:
        return f"{max(mins, 0):.0f} min to the settlement print (cutoff {CFG['rest_cutoff_minutes']})"
    if p["age_min"] is not None and p["age_min"] > CFG["rest_ttl_minutes"]:
        return f"resting {p['age_min']:.0f} min (limit {CFG['rest_ttl_minutes']})"
    worst = r["fair_lo"] if p["side"] == "YES" else 1 - r["fair_hi"]
    if worst - CFG["model_err"] - r["slip"] - p["price"] < 0:
        return (f"bid {p['price'] * 100:.0f}c is no longer safely below value: worst case {worst * 100:.0f}c, "
                f"and spot can move it {r['slip'] * 100:.0f}c before the next check")
    return None


def manage(live=False):
    """Police resting FX orders. A resting bid only fills when someone wants to sell to you,
    which near settlement is usually because spot has already moved through it."""
    sc, r = S.kread("/trade-api/v2/portfolio/orders?status=resting&limit=200")
    if sc != 200:
        return f"Resting orders: could not read them (HTTP {sc})."
    orders = [o for o in r.get("orders", []) if S.SERIES.fullmatch(str(o.get("ticker", "")).split("-")[0])]
    if not orders:
        return "Resting orders: none."
    now = S.utc()
    parsed = [parse(o, now) for o in orders]
    _, rows, _, _, _ = S.run(only={p["ticker"] for p in parsed if p})
    by, out = {r["ticker"]: r for r in rows}, [f"Resting orders: {len(orders)}"]
    for o, p in zip(orders, parsed):
        if p is None:
            out.append(f"  CHECK BY HAND {o.get('ticker')} {o.get('order_id')}: order format not recognised")
            continue
        name = f"{p['left']:g} {p['side']} {p['ticker']} at {p['price'] * 100:.0f}c"
        reason = verdict(p, by.get(p["ticker"]), now)
        if not reason:
            out.append(f"  keep    {name}")
        elif live:
            sc, resp = Kalshi(trading=True).cancel(p["id"], p["ticker"])
            out.append(f"  {'CANCELLED' if sc in (200, 204) else f'CANCEL FAILED ({sc})'} {name}: {reason}")
        else:
            out.append(f"  SHOULD CANCEL {name}: {reason}")
    return "\n".join(out)


def rest(ticker, outcome, cents, count, minutes, dry):
    outcome, price = outcome.upper(), cents / 100
    _, rows, _, _, _ = S.run(only={ticker})
    if not rows:
        print("Cannot price that contract, so no resting order.")
        return
    r, now = rows[0], S.utc()
    eff = datetime.fromisoformat(r["eff"])
    expiry = min(now + timedelta(minutes=minutes), eff - timedelta(minutes=CFG["rest_cutoff_minutes"]))
    if expiry < now + timedelta(minutes=2):
        print(f"Too close to the settlement print ({eff.astimezone():%a %H:%M}) to leave an order resting.")
        return
    why = verdict(dict(side=outcome, price=price, age_min=0), r, now)
    if why:
        print(f"Not sending: {why}.")
        return
    worst = r["fair_lo"] if outcome == "YES" else 1 - r["fair_hi"]
    b = body(ticker, outcome, price, count, "good_till_canceled", expiry, post_only=True)
    print(f"Resting bid: {count} {outcome} {ticker} at {cents:.0f}c (${count * price:.2f}). Worst-case value {worst * 100:.0f}c.\n"
          f"The exchange cancels it at {expiry.astimezone():%H:%M} whether or not this computer is on. Maker fill, no fee.")
    if dry:
        print("DRY RUN, would send:", json.dumps(b))
        return
    if ask_user("Send this order? [y/n] ") == "y":
        sc, resp, filled, avg, oid = send(b)
        print(f"HTTP {sc}: {str(resp)[:300]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="*", default=["review"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--minutes", type=float, default=CFG["rest_ttl_minutes"])
    a = ap.parse_args()
    c = a.cmd[0]
    if c == "review":
        review(a.dry_run)
    elif c == "status":
        status()
    elif c == "manage":
        print(manage(live=a.live))
    elif c == "rest" and len(a.cmd) == 5:
        rest(a.cmd[1], a.cmd[2], float(a.cmd[3]), int(a.cmd[4]), a.minutes, a.dry_run)
    else:
        ap.print_help()
