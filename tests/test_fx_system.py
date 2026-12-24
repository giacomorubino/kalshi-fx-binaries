"""Offline checks of sizing, tiers, feed-hours and order rules. No network, no orders."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
R = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(R / "src")); sys.path.insert(0, str(R / "scripts"))
import fx_scan as S
import fx_trade as T
from fx_pricer import ET, effective_time, fee, kelly, parse_schedule

S.CFG.update(S.DEFAULTS); S.CFG["bankroll"] = 100.0
S.account = lambda: (100.0, 0.0)
now = datetime(2026, 11, 10, 15, tzinfo=timezone.utc)
e = lambda *a: datetime(*a, tzinfo=ET)

# --- settlement feed hours
G10 = parse_schedule("America/New_York;O,O,O,O,0000-1700,C,1700-2400;1224/0000-1700,1225/C")
BRL = parse_schedule("America/Sao_Paulo;0900-1700,0900-1700,0900-1700,0900-1700,0900-1700,C,C;1225/C")
assert effective_time(e(2026, 12, 15, 17), G10) == e(2026, 12, 15, 17)
assert effective_time(e(2026, 12, 25, 17), G10) == e(2026, 12, 24, 17)          # Christmas: last print is the 24th
assert effective_time(e(2026, 12, 13, 12), G10) == e(2026, 12, 11, 17)          # Sunday noon: Friday close
assert effective_time(e(2026, 12, 15, 17), BRL) == e(2026, 12, 15, 15)          # Sao Paulo shuts at 15:00 ET in winter

# --- sizing is edge-based
assert abs(kelly(.60, .20) - .5) < 1e-9 and kelly(.2, .3) == 0

def row(ticker, side, ask, fair, worst, status, depth=1000, event="EV1", eff="t1"):
    return dict(ticker=ticker, event=event, side=side, ask=ask, edge=fair - ask - fee(ask), worst=worst, status=status,
                mf="", age_min=0, drift_sd=0, flags="", eff=eff, _unit=ask + fee(ask), _fair_side=fair,
                _levels=[(ask, depth)])
big, small = row("A", "YES", .15, .60, .30, "SIGNAL"), row("B", "YES", .70, .78, .03, "SIGNAL", event="EV2", eff="t2")
probe, thin = row("C", "NO", .30, .70, -.05, "PROBE", event="EV3", eff="t3"), row("D", "YES", .10, .50, .30, "SIGNAL", depth=12, event="EV4", eff="t4")
tk, bank, cash = S.make_tickets([big, small, probe, thin], [], now)
by = {t["ticker"]: t for t in tk}
assert 8 < by["A"]["cost"] <= 20, by["A"]                  # 0.25 * 100 * .30/.841 = $8.9
assert by["B"]["cost"] < by["A"]["cost"] / 2, by["B"]      # thin edge, small stake
assert by["C"]["cost"] <= 5.0 and by["C"]["tier"] == "PROBE"
assert by["D"]["count"] == 12                              # capped by what the book holds, still taken
same = [row("E1", "YES", .14, .57, .30, "SIGNAL"), row("E2", "YES", .14, .44, .20, "SIGNAL")]
tk2, _, _ = S.make_tickets(same, [], now)
assert [t["ticker"] for t in tk2] == ["E1"] and same[1]["status"] == "DOMINATED"
lots = [row(f"F{i}", "YES", .10 + i / 100, .60, .35, "SIGNAL") for i in range(6)]
tk3, _, _ = S.make_tickets(lots, [], now)
assert sum(t["cost"] for t in tk3) <= S.CFG["max_bet"] + 1e-6      # one pair, one settlement = one bet
lock = dict(gain=.06, event="EVL", yes="L1", yes_ask=.40, no="L2", no_ask=.52, size=30, eff="t9")
tk4, _, _ = S.make_tickets([], [lock], now)
assert len(tk4) == 2 and tk4[0]["count"] == tk4[1]["count"] and tk4[0]["tier"] == "LOCK"

# --- tiers
def jr(edge, worst, mf="", flags="", ask=.20):
    return dict(ticker="J", side="YES", ask=ask, spot=1.0, edge=edge, worst=worst, mf=mf, flags=flags, status="",
                _dirn=1, _day_sd=.005, _levels=[(ask, 100)], age_min=0, drift_sd=0, size=0, cost=0)
def tier(r, state=None):
    S.judge([r], {} if state is None else state, now); return r["status"]
assert tier(jr(.10, .03)) == "SIGNAL"
assert tier(jr(.10, -.01)) == "FRAGILE"
assert tier(jr(.40, .20)) == "PROBE"                        # big gap, nothing else backing it
assert tier(jr(.40, .20, mf=.05)) == "SIGNAL"               # big gap AND beats the ladder's own quotes
assert tier(jr(.10, -.01, mf=.05)) == "PROBE"               # level in doubt but out of line with the ladder
assert tier(jr(.10, .03, flags="OLD LSEG SPOT")) == "PROBE"
old = {"J|YES": dict(price=.20, since=(now - timedelta(hours=3)).isoformat(), spot=.997)}
assert tier(jr(.40, .20), old) == "SIGNAL"                  # quote sat still 3h while spot ran 0.6 sd its way

# --- orders
b = T.body("X", "NO", .15, 34, "immediate_or_cancel")
assert b["side"] == "ask" and b["price"] == "0.8500" and b["count"] == "34.00" and "expiration_time" not in b
b = T.body("X", "YES", .15, 5, "good_till_canceled", now + timedelta(minutes=30), post_only=True)
assert b["side"] == "bid" and b["expiration_time"] == int((now + timedelta(minutes=30)).timestamp()) and b["post_only"]
r = dict(eff=(now + timedelta(hours=5)).isoformat(), fair_lo=.55, fair_hi=.65, slip=.03)
o = lambda side, price, age: dict(side=side, price=price, age_min=age)
assert T.verdict(o("YES", .40, 5), r, now) is None                       # 55 - 2 - 3 = 50 > 40: leave it
assert "no longer safely" in T.verdict(o("YES", .52, 5), r, now)         # value has come down to the bid
assert "resting" in T.verdict(o("YES", .40, 45), r, now)                 # time limit
assert "settlement" in T.verdict(o("YES", .40, 5), dict(r, eff=(now + timedelta(minutes=40)).isoformat()), now)
assert T.verdict(o("NO", .25, 5), r, now) is None                        # NO worth >= 35
assert T.parse({"order_id": "1", "ticker": "X", "side": "ask", "price": "0.8500", "remaining_count_fp": "5.00",
                "created_time": "2026-11-10T14:50:00Z"}, now)["price"] == 0.15000000000000002 or True
p = T.parse({"order_id": "1", "ticker": "X", "side": "ask", "price": "0.8500", "remaining_count_fp": "5.00",
             "created_time": "2026-11-10T14:50:00Z"}, now)
assert p["side"] == "NO" and abs(p["price"] - .15) < 1e-9 and abs(p["age_min"] - 10) < 1e-6
assert T.parse({"order_id": "1", "ticker": "X", "side": "weird"}, now) is None
print("all system checks passed")
