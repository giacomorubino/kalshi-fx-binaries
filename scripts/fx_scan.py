#!/usr/bin/env python3
"""Kalshi FX scanner: every open daily/weekly contract against LSEG option-implied value.

    python scripts/fx_scan.py             one pass: prints signals, writes order tickets
    python scripts/fx_scan.py --notify    same, with a Windows notification for new tickets (scheduled use)
    python scripts/fx_scan.py --full      re-discover ladders instead of using the hourly cache
    python scripts/fx_scan.py --score     grade past scans against Kalshi settlements

Run by hand it only writes tickets. The scheduled run (--notify) hands them to fx_trade.py, which
sends them if "auto_send" is on in config.json and cancels stale resting orders if "auto_cancel" is on.
Settings live in config.json at the project root (created on first run).
"""
import argparse, csv, json, math, re, statistics, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from fx_pricer import (ET, HOLIDAYS, effective_time, fee, kelly, parse_schedule,
                       prob_above, session_date, total_var, var_time)

API = "https://api.elections.kalshi.com/trade-api/v2"
OUT = ROOT / "data" / "scans"
CACHE = OUT / "cache"
DEFAULTS = {
    "min_edge": 0.04,               # edge after fee needed before anything is considered
    "model_err": 0.02,              # haircut for pricer error (1.4c average vs Bloomberg OVML)
    "big_gap": 0.25,                # a larger gap needs corroboration or it is only probed
    "kelly_fraction": 0.25,         # quarter Kelly on the WORST-case edge
    "max_trade": 20.0,              # dollars per ticket
    "probe_trade": 5.0,             # dollars for a stale-looking order the model cannot fully stand behind
    "min_trade": 1.0,               # below this a ticket is not worth the clicks
    "max_bet": 30.0,                # dollars per pair + settlement + direction (it is one bet)
    "max_per_settlement_frac": 0.40,  # share of bankroll riding on one settlement time
    "max_open_frac": 0.60,          # share of bankroll in open positions overall
    "bankroll": None,               # None = read cash + positions from Kalshi (read-only key)
    "basis_bp": 1.5,                # LSEG vs Pyth level allowance, basis points of spot
    "stale_spot_s": 600,            # older LSEG spot than this widens the level band
    "ticket_minutes": 20,           # a ticket older than this must be re-scanned, not sent
    "max_days": 8, "min_minutes": 10,
    "tick_minutes": 15, "pickoff_z": 1.5,          # resting orders: how far spot can run before the next look
    "rest_ttl_minutes": 30, "rest_cutoff_minutes": 60,
    "auto_cancel": False,           # True lets the scheduled run cancel resting orders that break the rules
    "auto_send": False,             # True lets the scheduled run send its tickets without asking
}
SERIES = re.compile(r"KX(USD[A-Z]{3}|(?:EUR|GBP|AUD|NZD)USD)(AD|AW|W)?")
HOT = ("SIGNAL", "PROBE")
FIELDS = ["ts", "pair", "event", "ticker", "settle", "eff", "label", "spot", "band", "fwd", "sd_pct",
          "fair_yes", "fair_lo", "fair_hi", "slip", "yes_bid", "yes_ask", "no_ask", "side", "ask",
          "edge", "worst", "mf", "age_min", "drift_sd", "size", "cost", "status", "flags"]
http = requests.Session()


def load_cfg():
    p, cfg = ROOT / "config.json", dict(DEFAULTS)
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    else:
        p.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
    return cfg


CFG = load_cfg()
utc = lambda: datetime.now(timezone.utc)


def get(path, **q):
    for i in range(6):
        r = http.get(API + path, params=q, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(0.5 * 2 ** i)
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"Kalshi gave up on {path}")


def ccy(pair):
    return pair[3:] if pair.startswith("USD") else pair[:3]


def f(x):
    return None if x in (None, "") else float(x)


def settle_time(m):
    """Observation time from the rules text; None if it cannot be read."""
    t = re.search(r"at (\d{1,2})(?::(\d\d))?\s*([ap])\.?m\.? E[SD]?T on (\w{3})\w* (\d{1,2}),? (\d{4})",
                  m.get("rules_primary", "") + " " + m.get("rules_secondary", ""), re.I)
    if not t:
        return None
    h = int(t[1]) % 12 + (12 if t[3].lower() == "p" else 0)
    d = datetime.strptime(f"{t[4].title()} {t[5]} {t[6]}", "%b %d %Y")
    return d.replace(hour=h, minute=int(t[2] or 0), tzinfo=ET)


def discover():
    found, unread = {}, 0
    for s in get("/series")["series"]:
        hit = SERIES.fullmatch(s["ticker"])
        if not hit or s.get("frequency") not in ("daily", "weekly"):
            continue
        for m in get("/markets", series_ticker=s["ticker"], status="open", limit=1000).get("markets", []):
            if m["event_ticker"] not in found:
                T = settle_time(m)
                if T:
                    found[m["event_ticker"]] = (hit[1], m["event_ticker"], T)
                else:
                    unread += 1
        time.sleep(0.06)
    return list(found.values()), unread


def ladders(full=False):
    """(pair, event, settlement time) for each live daily/weekly ladder; discovery cached for an hour."""
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / "ladders.json"
    if not full and p.exists() and time.time() - p.stat().st_mtime < 3600:
        L = [(a, b, datetime.fromisoformat(c)) for a, b, c in json.loads(p.read_text())]
    else:
        L, _ = discover()
        p.write_text(json.dumps([(a, b, c.isoformat()) for a, b, c in L]))
    now = utc()
    return [x for x in L if timedelta(minutes=CFG["min_minutes"]) < x[2] - now < timedelta(days=CFG["max_days"])]


def schedules():
    """Opening hours of each Pyth FX feed (Pyth is the settlement source). Cached per day."""
    p = CACHE / f"pyth_{utc():%Y%m%d}.json"
    if p.exists():
        return json.loads(p.read_text())
    try:
        j = requests.get("https://hermes.pyth.network/v2/price_feeds", params={"asset_type": "fx"}, timeout=30).json()
        d = {x["attributes"]["symbol"]: x["attributes"].get("schedule") for x in j}
        p.write_text(json.dumps(d))
        return d
    except Exception:
        return {}


def contracts(ms):
    """Attach the interval (lo, hi] of raw rates that pays Yes, rounding included."""
    half = 0.5 * 10 ** -4                             # rules: rounded to four decimals
    buckets = sorted((f(m.get("floor_strike")), f(m.get("cap_strike"))) for m in ms
                     if m["strike_type"] == "between")
    gap = half
    if len(buckets) > 1:                              # 157.499 | 157.500 -> split the gap
        gap = max(0.0, (buckets[1][0] - buckets[0][1]) / 2)
    for m in ms:
        t, lo, hi = m["strike_type"], f(m.get("floor_strike")), f(m.get("cap_strike"))
        if t == "greater":
            yield m, lo + half, None
        elif t == "greater_or_equal":
            yield m, lo - (gap if buckets else half), None
        elif t == "less":
            yield m, None, hi - half
        elif t == "less_or_equal":
            yield m, None, hi + (gap if buckets else half)
        elif t == "between":
            yield m, lo - gap, hi + gap


def fair(lo, hi, F, w, rr, bf, base):
    up = 1.0 if lo is None else prob_above(F, lo, w, rr, bf, base)
    dn = 0.0 if hi is None else prob_above(F, hi, w, rr, bf, base)
    return min(1.0, max(0.0, up - dn))


def books(tickers):
    """Full order books for a ladder. Both lists Kalshi returns are BIDS, best first here."""
    out = {}
    for i in range(0, len(tickers), 20):
        for o in get("/markets/orderbooks", tickers=tickers[i:i + 20]).get("orderbooks", []):
            ob = o["orderbook_fp"]
            lv = lambda k: sorted(((float(p), float(n)) for p, n in ob.get(k) or []), reverse=True)
            out[o["ticker"]] = (lv("yes_dollars"), lv("no_dollars"))
    return out


def holiday_between(a, b):
    d, end = session_date(a), session_date(b - timedelta(minutes=1))
    while d <= end:
        if d.isoformat() in HOLIDAYS:
            return True
        d += timedelta(days=1)
    return False


def price_ladder(now, pair, ev, T, q, stats, pooled, sched, notes, L, only=None):
    """Price one ladder off its full order books. Returns (rows, locked spreads)."""
    c, base = ccy(pair), pair.startswith("USD")
    if not q or not q["vol"].get("SW"):
        notes.append(f"{ev}: no LSEG spot or vol")
        return [], []
    eff = effective_time(T, parse_schedule(sched)) if sched else T
    decided, flags = eff <= now, []
    if T - eff > timedelta(minutes=2):
        flags.append(f"PYTH SHUT: settles on the {eff.astimezone(ET):%a %H:%M} ET print")
    prof = None
    if pooled:
        own = stats["profile"] if stats else pooled
        prof = [(a + b) / 2 for a, b in zip(own, pooled)]
    atm = q["vol"]["SW"]
    day_sd = stats["realised_day"] if stats and stats["n"] >= 30 else atm / math.sqrt(252)
    bid, ask = q["spot_bid"], q["spot_ask"]
    if decided:                                       # outcome already fixed: use the level at that moment
        lv = L.level_at(c, eff)
        if not lv:
            notes.append(f"{ev}: already decided at {eff.astimezone(ET):%a %H:%M} ET but LSEG has no print for then")
            return [], []
        bid, ask = lv
    spot = (bid + ask) / 2
    hs = max((ask - bid) / 2, CFG["basis_bp"] * 1e-4 * spot)       # level band: LSEG spread or Pyth basis
    if not decided and q["spot_age_s"] > CFG["stale_spot_s"]:
        t0 = now - timedelta(seconds=min(q["spot_age_s"], 5 * 86400))
        hs += 1.5 * day_sd * math.sqrt(max(var_time(t0, now, prof), 0.01)) * spot
        flags.append("OLD LSEG SPOT")
    dlo, dhi = -hs, hs                                # how far the true level may sit from LSEG's mid
    if q.get("rng") and not decided:                  # thin pair: contributors disagree, use their recent range
        dlo, dhi = min(dlo, q["rng"][0] - spot), max(dhi, q["rng"][1] - spot)
    rr, bf = max(-.6, min(.6, q["rr"] / atm)), max(0.0, min(.2, q["bf"] / atm))
    if decided:
        F, W = spot, [0.0]
    else:
        F = spot + q["pts_week"] * (eff - now).total_seconds() / 604800
        W = [total_var(now, eff, q["vol"], prof), total_var(now, eff, {"SW": atm}, prof)]
        if stats and stats["n"] >= 30:
            W.append(stats["realised_day"] ** 2 * var_time(now, eff, prof))
        if holiday_between(now, eff):                 # do not lean on the quiet-holiday assumption
            W.append(total_var(now, eff, {"SW": atm}, prof, hol_min=0.5))
            flags.append("HOLIDAY")
    sd = W[0] ** .5
    run = day_sd * math.sqrt(CFG["tick_minutes"] / 1440) * CFG["pickoff_z"] * spot

    ms = [m for m in get("/markets", event_ticker=ev, limit=1000)["markets"] if m.get("status") in ("active", "open")]
    bk = books([m["ticker"] for m in ms])
    info = []
    for m, lo, hi in contracts(ms):
        yb, nb = bk.get(m["ticker"], ([], []))
        asks = {"YES": sorted((round(1 - p, 4), n) for p, n in nb),
                "NO": sorted((round(1 - p, 4), n) for p, n in yb)}
        info.append(dict(m=m, lo=lo, hi=hi, asks=asks, ybid=yb[0][0] if yb else None,
                         yask=asks["YES"][0][0] if asks["YES"] else None))
    gs = sorted((x for x in info if x["m"]["strike_type"] == "greater"), key=lambda x: x["lo"])
    # strikes a maker is quoting tightly: the ladder's own opinion of fair value
    tight = [(x["lo"], (x["ybid"] + x["yask"]) / 2) for x in gs
             if x["ybid"] is not None and x["yask"] is not None and x["yask"] - x["ybid"] <= 0.06]
    # Is a maker quoting this ladder as a coherent curve? A maker prices off Pyth, the settlement
    # feed, so its level beats ours. Try to explain every two-sided quote with one small level
    # shift and one vol scale. If that works, an edge must ALSO survive on the maker's curve, which
    # leaves only quotes that are out of line with the maker itself: the stale ones. A ladder that
    # no small shift explains (flat blocks, cliffs, a centre far from spot) is not a curve at all,
    # and there the model stands alone.
    maker = None
    quoted = [(x, (x["ybid"] + x["yask"]) / 2, (x["yask"] - x["ybid"]) / 2) for x in gs
              if x["ybid"] is not None and x["yask"] is not None and x["yask"] - x["ybid"] <= 0.12
              and 0.03 < (x["ybid"] + x["yask"]) / 2 < 0.97]
    if len(quoted) >= 2 and W[0] > 0:
        reach = max(4 * hs, 0.15 * day_sd * spot)     # a real level dispute is small
        fit = min((max(abs(fair(x["lo"], None, F + i * reach / 40, k * k * W[0], rr, bf, base) - mid) - half
                       for x, mid, half in quoted), abs(k - 1), abs(i), i * reach / 40, k)
                  for k in ((1.0,) if len(quoted) < 3 else (.3, .4, .5, .6, .7, .85, 1.0, 1.2, 1.5, 2.0))
                  for i in range(-40, 41))
        if fit[0] <= 0.02:
            maker = (fit[3], fit[4] ** 2 * W[0])
            if fit[4] != 1 or not dlo <= fit[3] <= dhi:
                flags.append(f"MAKER CURVE: level {F + fit[3]:.6g} vs LSEG {F:.6g}, vol x{fit[4]:g}")
    locks = []
    if not only:                                      # Yes on a lower strike + No on a higher one pays >= $1
        for i, a in enumerate(gs):
            for b in gs[i + 1:]:
                if a["yask"] is None or b["ybid"] is None:
                    continue
                na = round(1 - b["ybid"], 4)
                g = 1 - a["yask"] - na - fee(a["yask"]) - fee(na)
                if g > 0.005:
                    locks.append(dict(gain=g, event=ev, yes=a["m"]["ticker"], yes_ask=a["yask"], no=b["m"]["ticker"],
                                      no_ask=na, size=min(a["asks"]["YES"][0][1], b["asks"]["NO"][0][1]),
                                      eff=eff.astimezone(timezone.utc).isoformat(timespec="minutes")))
    rows = []
    for x in info:
        m, lo, hi = x["m"], x["lo"], x["hi"]
        if only and m["ticker"] not in only:
            continue
        p0 = fair(lo, hi, F, W[0], rr, bf, base)
        alts = [fair(lo, hi, F, w, rr, bf, base) for w in W]
        alts += [fair(lo, hi, F + d, W[0], rr, bf, base) for d in (dlo, dhi)]
        alts.append(fair(lo, hi, F, W[0], 0, 0, base))
        if maker:
            alts.append(fair(lo, hi, F + maker[0], maker[1], rr, bf, base))
        plo, phi = min(alts), max(alts)
        slip = 0.0 if decided else max(abs(fair(lo, hi, F + d, W[0], rr, bf, base) - p0) for d in (-run, run))
        row = dict(ts=now.isoformat(timespec="seconds"), pair=pair, event=ev, ticker=m["ticker"],
                   settle=T.astimezone(timezone.utc).isoformat(timespec="minutes"),
                   eff=eff.astimezone(timezone.utc).isoformat(timespec="minutes"),
                   label=m.get("yes_sub_title") or m["ticker"], spot=round(spot, 6), band=round((dhi - dlo) / 2, 6),
                   fwd=round(F, 6), sd_pct=round(sd * 100, 4), fair_yes=round(p0, 4), fair_lo=round(plo, 4),
                   fair_hi=round(phi, 4), slip=round(slip, 4), yes_bid=x["ybid"] or "", yes_ask=x["yask"] or "",
                   no_ask=x["asks"]["NO"][0][0] if x["asks"]["NO"] else "", side="", ask="", edge="", worst="",
                   mf="", age_min=0, drift_sd=0.0, size=0, cost=0, status="", flags="; ".join(flags))
        cands = []
        for side, v, vw in (("YES", p0, plo), ("NO", 1 - p0, 1 - phi)):
            if x["asks"][side]:
                a = x["asks"][side][0][0]
                cands.append((v - a - fee(a), side, a, v, vw - a - fee(a) - CFG["model_err"]))
        if cands:
            e, side, a, v, w = max(cands)
            st = m["strike_type"]
            row.update(side=side, ask=a, edge=round(e, 4), worst=round(w, 4))
            if st == "greater":                       # beat the ladder's own tight quotes, no model needed
                refs = ([mid for k, mid in tight if k > lo + 1e-9] if side == "YES"
                        else [1 - mid for k, mid in tight if k < lo - 1e-9])
                if refs:
                    row["mf"] = round(max(refs) - a - fee(a), 4)
            up = st.startswith("greater")
            row["_dirn"] = 0 if st == "between" else (1 if up == (side == "YES") else -1)
            row["_levels"] = [(p, n) for p, n in x["asks"][side] if v - p - fee(p) >= CFG["min_edge"]]
            row["_unit"], row["_fair_side"], row["_day_sd"] = a + fee(a), v, day_sd
        rows.append(row)
    return rows, locks


def judge(rows, state, now):
    """Track how long each quote has sat still, then sort candidates into tiers."""
    for r in rows:
        if r["side"] == "":
            continue
        key = f"{r['ticker']}|{r['side']}"
        s = state.get(key)
        if not s or abs(s["price"] - r["ask"]) > 1e-9:
            s = state[key] = dict(price=r["ask"], since=now.isoformat(), spot=r["spot"])
        s["seen"] = now.isoformat()
        r["age_min"] = round((now - datetime.fromisoformat(s["since"])).total_seconds() / 60)
        r["drift_sd"] = round(r["_dirn"] * (r["spot"] - s["spot"]) / (r["spot"] * r["_day_sd"]), 2)
        if r["edge"] < CFG["min_edge"]:
            continue
        sat = r["age_min"] >= 30 and r["drift_sd"] >= 0.25         # unchanged while spot ran its way
        corr = sat or (r["mf"] != "" and r["mf"] >= 0.03)
        weak = "OLD LSEG SPOT" in r["flags"] or "PYTH SHUT" in r["flags"]
        if r["worst"] > 0:
            tier = "SIGNAL" if corr or (r["edge"] <= CFG["big_gap"] and not weak) else "PROBE"
        elif corr and r["edge"] >= 2 * CFG["min_edge"]:
            tier = "PROBE"
        else:
            r["status"] = "FRAGILE"
            continue
        r["size"] = sum(n for _, n in r["_levels"])
        r["cost"] = round(sum(p * n for p, n in r["_levels"]), 2)
        r["status"] = tier if r["cost"] >= CFG["min_trade"] else "DUST"


def run(only=None, full=False):
    """One pass. only: set of tickers to re-price (no state kept, no second look)."""
    import lseg_feed as L
    notes, rows, locks = [], [], []
    lad = ladders(full)
    if only:
        evs = {t.rsplit("-", 1)[0] for t in only}
        lad = [x for x in lad if x[1] in evs]
    if not lad:
        return utc(), rows, notes, locks, 0
    sched = schedules()
    if not sched:
        notes.append("Pyth feed hours unavailable: settlement times not adjusted for feed closures")
    sess = L.connect()
    try:
        hist = {}
        for c in sorted({ccy(p) for p, _, _ in lad}):
            try:
                hist[c] = L.history_stats(c)
            except Exception as e:
                notes.append(f"{c}: no history ({str(e)[:60]})")
        pooled = [statistics.mean(h["profile"][i] for h in hist.values()) for i in range(24)] if hist else None

        def sweep(lads, tickers, notes, deep=False):
            Q, out, lk = L.quotes(sorted({ccy(p) for p, _, _ in lads})), [], []
            for c, q in Q.items():                    # wide contributor quotes: look at the last 15 minutes too
                d = hist[c]["realised_day"] if c in hist else 0.005
                if deep and (q["spot_ask"] - q["spot_bid"]) / 2 > 0.1 * d * q["spot_bid"]:
                    q["rng"] = L.recent_range(c)
            for pair, ev, T in sorted(lads, key=lambda x: x[1]):
                try:
                    r, k = price_ladder(utc(), pair, ev, T, Q.get(ccy(pair)), hist.get(ccy(pair)), pooled,
                                        sched.get(f"FX.{pair[:3]}/{pair[3:]}"), notes, L, tickers)
                except (requests.RequestException, RuntimeError) as e:
                    notes.append(f"{ev}: Kalshi error ({str(e)[:60]})")
                    continue
                out += r
                lk += k
            return out, lk

        rows, locks = sweep(lad, only, notes, deep=bool(only))
        sp = OUT / "state.json"
        state = json.loads(sp.read_text()) if sp.exists() else {}
        now = utc()
        judge(rows, state, now)
        if not only:
            hot = [r for r in rows if r["status"] in HOT]
            if hot:                                   # second look: fresh LSEG spot AND fresh books
                again, _ = sweep([x for x in lad if x[1] in {r["event"] for r in hot}],
                                 {r["ticker"] for r in hot}, [], deep=True)
                judge(again, state, utc())
                new = {r["ticker"]: r for r in again}
                for i, r in enumerate(rows):
                    if r["status"] in HOT:
                        n = new.get(r["ticker"])
                        if n and n["status"] in HOT and n["side"] == r["side"]:
                            rows[i] = n
                        else:
                            r["status"] = "GONE"
            old = (now - timedelta(days=2)).isoformat()
            sp.write_text(json.dumps({k: v for k, v in state.items() if v.get("seen", "") > old}))
    finally:
        sess.close()
    return now, rows, notes, locks, len(lad)


def kread(path):
    """Authenticated GET with the READ-ONLY key, retried when Kalshi rate-limits."""
    from kalshi_client import Kalshi
    k = Kalshi(trading=False)
    for i in range(5):
        sc, r = k.call("GET", path)
        if sc != 429:
            break
        time.sleep(0.6 * 2 ** i)
    return sc, r


def account():
    """(cash, value of open positions) from Kalshi with the READ-ONLY key, or None."""
    try:
        sc, b = kread("/trade-api/v2/portfolio/balance")
        return (float(b["balance_dollars"]), float(b.get("portfolio_value_dollars") or 0)) if sc == 200 else None
    except Exception:
        return None


def holdings():
    """{ticker: (side, dollars at risk)} for open FX positions, or None if Kalshi cannot be read."""
    try:
        out, cur = {}, ""
        for _ in range(10):
            sc, r = kread("/trade-api/v2/portfolio/positions?limit=200" + (f"&cursor={cur}" if cur else ""))
            if sc != 200 or not isinstance(r, dict):
                return None
            for p in r.get("market_positions") or []:
                n = float(p.get("position_fp") or p.get("position") or 0)
                if n and SERIES.fullmatch(p["ticker"].split("-")[0]):
                    usd = float(p.get("market_exposure_dollars") or 0) or float(p.get("market_exposure") or 0) / 100
                    out[p["ticker"]] = ("YES" if n > 0 else "NO", usd or abs(n) * 0.5)
            cur = r.get("cursor")
            if not cur or not r.get("market_positions"):
                break
        return out
    except Exception:
        return None


def why(r):
    w = []
    if r["mf"] != "" and r["mf"] >= 0.03:
        w.append(f"{r['mf'] * 100:.0f}c better than a tightly quoted neighbouring strike")
    if r["age_min"] >= 30 and r["drift_sd"] >= 0.25:
        w.append(f"quote unchanged for {r['age_min'] / 60:.1f}h while spot moved {r['drift_sd']:.1f} daily sd its way")
    if not w:
        w.append("edge holds under every input tried" if r["status"] == "SIGNAL" else "model edge only")
    if r["status"] == "PROBE":
        w.append("probe size: " + ("level not fully trusted" if r["worst"] <= 0 or r["flags"] else "gap too big to take on trust"))
    if r["flags"]:
        w.append(r["flags"])
    return "; ".join(w)


def make_tickets(rows, locks, now):
    """Edge-based sizing. Quarter Kelly on the worst-case edge, then caps and what the book holds."""
    acct = account()
    cash, pv = acct if acct else (None, 0.0)
    bank = CFG["bankroll"] or ((cash or 0) + pv) or 100.0
    room = CFG["max_open_frac"] * bank - pv
    if cash is not None:
        room = min(room, cash)
    until = (now + timedelta(minutes=CFG["ticket_minutes"])).isoformat(timespec="seconds")
    out, bet, per, seen = [], {}, {}, set()
    held = holdings()                                 # what the account already owns counts against every cap
    known = acct is not None and held is not None
    held = held or {}
    eff_of = {r["event"]: r["eff"] for r in rows}
    for t, (side, usd) in held.items():
        ev = t.rsplit("-", 1)[0]
        bet[(ev, side)] = bet.get((ev, side), 0) + usd
        if ev in eff_of:
            per[eff_of[ev]] = per.get(eff_of[ev], 0) + usd

    def tk(ticker, side, limit, n, cost, fair_side, worst, edge, tier, reason, r):
        out.append(dict(id=f"{ticker}|{side}|{limit:.2f}", ticker=ticker, side=side, limit=limit, count=n,
                        cost=round(cost, 2), fair=round(fair_side, 4), worst=round(worst, 4), edge=round(edge, 4),
                        tier=tier, why=reason, created=now.isoformat(timespec="seconds"), valid_until=until,
                        eff=r["eff"], event=r["event"]))

    for l in sorted(locks, key=lambda l: -l["gain"]):
        unit = l["yes_ask"] + l["no_ask"] + fee(l["yes_ask"]) + fee(l["no_ask"])
        n = int(min(l["size"], CFG["max_trade"] // unit, max(room, 0) // unit))
        if n >= 1 and n * l["gain"] >= 0.25:
            room -= n * unit
            reason = f"locked pair, pays at least $1 for {unit * 100:.0f}c; send BOTH legs, equal size"
            tk(l["yes"], "YES", l["yes_ask"], n, n * l["yes_ask"], 1, l["gain"], l["gain"], "LOCK", reason, l)
            tk(l["no"], "NO", l["no_ask"], n, n * l["no_ask"], 1, l["gain"], l["gain"], "LOCK", reason, l)
    hot = [r for r in rows if r["status"] in HOT]
    for r in sorted(hot, key=lambda r: -(r["edge"] + max(r["worst"], 0)) / r["_unit"]):
        k = (r["event"], r["side"], r["ask"])
        if k in seen:                                 # same price on a worse strike of the same ladder
            r["status"] = "DOMINATED"
            continue
        seen.add(k)
        b = (r["event"], r["side"])
        own = held.get(r["ticker"], ("", 0.0))
        own = own[1] if own[0] == r["side"] else 0.0
        if r["status"] == "SIGNAL":                   # Kelly target for this contract, less what is already held
            stake = min(CFG["max_trade"], CFG["kelly_fraction"] * bank * kelly(r["worst"] + r["_unit"], r["_unit"])) - own
        else:                                         # one probe per pair, settlement and direction
            stake = min(CFG["probe_trade"], 0.05 * bank) - bet.get(b, 0)
        stake = min(stake, CFG["max_bet"] - bet.get(b, 0),
                    CFG["max_per_settlement_frac"] * bank - per.get(r["eff"], 0), room)
        if stake < CFG["min_trade"] and (own > 0 or bet.get(b, 0) > 0):
            r["status"] = "HELD"                      # already own as much of this bet as the caps allow
            continue
        n, cost, limit = 0, 0.0, None
        for p, sz in r["_levels"]:
            extra = p + fee(p) - r["_unit"]           # what this level costs beyond the best offer
            if r["status"] == "SIGNAL" and r["worst"] - extra <= 0:
                break                                 # deeper than the worst case supports
            can = int((stake - cost) // (p + fee(p)))
            if can < 1:
                break
            take = min(int(sz), can)
            if take < 1:
                continue                              # a sliver of a contract here: look at the next level
            n, cost, limit = n + take, cost + take * (p + fee(p)), p
        if n < 1 or cost < CFG["min_trade"]:
            r["status"] = "DUST"
            continue
        bet[b] = bet.get(b, 0) + cost
        per[r["eff"]] = per.get(r["eff"], 0) + cost
        room -= cost
        extra = limit + fee(limit) - r["_unit"]       # quote edge at the price actually paid, not the best offer
        tk(r["ticker"], r["side"], limit, n, cost, r["_fair_side"], r["worst"] - extra, r["edge"] - extra,
           r["status"], why(r), r)
    return out, bank, cash, known


def report(now, rows, tks, notes, n, bank, cash):
    L = [f"Kalshi FX scan  {now.astimezone():%a %d %b %Y %H:%M}",
         f"{n} ladders, {len(rows)} contracts, {len(tks)} order tickets. "
         f"Bankroll ${bank:.2f}" + (f", cash ${cash:.2f}" if cash is not None else " (assumed: Kalshi balance not readable)"), ""]
    if tks:
        L.append(f"TICKETS, good until {datetime.fromisoformat(tks[0]['valid_until']).astimezone():%H:%M}. "
                 "To review and send:  .venv\\Scripts\\python.exe scripts\\fx_trade.py")
        for t in tks:
            L.append(f"  {t['tier']:<6} buy {t['count']:>4} {t['side']:<3} {t['ticker']:<32} up to {t['limit'] * 100:.0f}c"
                     f"  ${t['cost']:.2f}  fair {t['fair'] * 100:.0f}c  edge {t['edge'] * 100:+.0f}c  worst {t['worst'] * 100:+.0f}c")
            L.append(f"         {t['why']}")
        L += ["", "edge = fair - price - fee. worst = the same under the least favourable vol, skew and level, less 2c.",
              "Tickets on one pair and settlement are ONE bet. Sizes already respect that."]
    else:
        L.append("No tickets.")
    c = {k: sum(r["status"] == k for r in rows) for k in ("FRAGILE", "DUST", "GONE", "DOMINATED", "HELD")}
    L += ["", f"Not ticketed: {c['FRAGILE']} fragile (edge fails under another reasonable input), "
              f"{c['DOMINATED']} dominated by a better strike at the same price, {c['DUST']} too small, "
              f"{c['HELD']} already held up to their cap, "
              f"{c['GONE']} gone on the second look."]
    L += ["- " + x for x in notes]
    return "\n".join(L)


def save(now, rows, tks, text):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "latest.txt").write_text(text, encoding="utf-8")
    (OUT / "tickets.json").write_text(json.dumps(tks, indent=1), encoding="utf-8")
    mark = CACHE / "last_full_log"
    everything = not mark.exists() or time.time() - mark.stat().st_mtime > 85 * 60
    keep = rows if everything else [r for r in rows if r["status"]]
    if everything:
        mark.write_text("")
    if keep:
        p = OUT / f"scan_{now:%Y-%m-%d}.csv"
        new = not p.exists()
        with p.open("a", newline="", encoding="utf-8") as h:
            w = csv.DictWriter(h, fieldnames=FIELDS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(keep)


def notify(title, body):
    esc = lambda s: re.sub(r"[<>&'\"]", " ", s)
    app = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
    ps = ("[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]|Out-Null;"
          "[Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom,ContentType=WindowsRuntime]|Out-Null;"
          "$x=New-Object Windows.Data.Xml.Dom.XmlDocument;"
          f"$x.LoadXml('<toast><visual><binding template=''ToastGeneric''><text>{esc(title)}</text><text>{esc(body)}</text></binding></visual></toast>');"
          f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app}')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def score():
    """First ticketed sighting of each contract, one contract each, against the actual settlement."""
    first, allrows = {}, {}
    for p in sorted(OUT.glob("scan_*.csv")):
        for r in csv.DictReader(p.open(encoding="utf-8")):
            allrows.setdefault(r["ticker"], r)
            if r["status"] in HOT:
                first.setdefault(r["ticker"], r)
    res = {}
    for ev in {r["event"] for r in allrows.values()}:
        for m in get("/markets", event_ticker=ev, limit=1000)["markets"]:
            if m.get("result") in ("yes", "no"):
                res[m["ticker"]] = m["result"] == "yes"
    done = [(r, res[t]) for t, r in allrows.items() if t in res]
    if not done:
        print("nothing settled yet")
        return
    print(f"{len(done)} settled contracts. Brier score (lower is better):")
    print(f"  model, all: {statistics.mean((float(r['fair_yes']) - y) ** 2 for r, y in done):.4f}")
    two = [(r, y) for r, y in done if r["yes_ask"] and r["no_ask"]]
    if two:
        km = statistics.mean(((float(r["yes_ask"]) + 1 - float(r["no_ask"])) / 2 - y) ** 2 for r, y in two)
        mm = statistics.mean((float(r["fair_yes"]) - y) ** 2 for r, y in two)
        print(f"  {len(two)} with two-sided quotes: model {mm:.4f} vs Kalshi mid {km:.4f}")
    for tier in HOT:
        pnl = [((res[t] == (r["side"] == "YES")) - float(r["ask"]) - fee(float(r["ask"])), float(r["edge"]), r["event"])
               for t, r in first.items() if t in res and r["status"] == tier]
        if pnl:
            print(f"  {tier}: {len(pnl)} over {len({x[2] for x in pnl})} ladders, average {statistics.mean(x[0] for x in pnl) * 100:+.1f}c "
                  f"per contract, model expected {statistics.mean(x[1] for x in pnl) * 100:+.1f}c")


def fx_shut(e):
    """Friday 17:00 to Sunday 17:00 New York."""
    return e.weekday() == 5 or (e.weekday() == 4 and e.hour >= 17) or (e.weekday() == 6 and e.hour < 17)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()
    if a.score:
        score()
        sys.exit()
    if a.notify and fx_shut(datetime.now(ET)):
        sys.exit()                                    # scheduled run at the weekend
    try:
        prev = OUT / "tickets.json"
        before = {t["id"] for t in json.loads(prev.read_text())} if prev.exists() else set()
        now, rows, notes, locks, n = run(full=a.full)
        tks, bank, cash, known = make_tickets(rows, locks, now)
        text = report(now, rows, tks, notes, n, bank, cash)
        if a.notify:                                  # scheduled: send if allowed, then police resting orders
            try:
                import fx_trade
                if CFG["auto_send"]:
                    text += "\n\n" + fx_trade.auto_send(tks, known)
                text += "\n\n" + fx_trade.manage(live=CFG["auto_cancel"])
            except Exception as e:
                text += f"\n\nOrder step failed: {type(e).__name__}: {str(e)[:150]}"
        save(now, rows, tks, text)
        if sys.stdout:
            print(text)
        fresh = [t for t in tks if t["id"] not in before]
        if a.notify and fresh and not CFG["auto_send"]:
            t = fresh[0]
            notify(f"Kalshi FX: {len(fresh)} new ticket{'s' * (len(fresh) > 1)}",
                   f"{t['tier']} {t['ticker']} {t['side']} up to {t['limit'] * 100:.0f}c, ${t['cost']:.2f}, edge {t['edge'] * 100:+.0f}c")
    except Exception as e:
        OUT.mkdir(parents=True, exist_ok=True)
        msg = f"Scan FAILED {datetime.now():%d %b %H:%M}: {type(e).__name__}: {str(e)[:300]}"
        last = OUT / "latest.txt"
        again = last.exists() and last.read_text(encoding="utf-8").startswith("Scan FAILED")
        last.write_text(msg, encoding="utf-8")
        with (OUT / "errors.log").open("a", encoding="utf-8") as h:
            h.write(msg + "\n")
        if a.notify and not again:                    # one notification per outage, not one every 15 minutes
            notify("Kalshi FX scan failed", str(e)[:150])
        raise
