"""Option-implied FX distribution from LSEG quotes, for sub-week Kalshi digitals.

Differences from src/fair_value.py (left untouched, it documents September):
  * digital = -dC/dK on the smile, so the SLOPE of the smile is included.
    N(d2) at the strike's own vol omits it; on skewed pairs that is several cents.
  * the clock weights each hour by how much that pair actually moves in it
    (weekends zero, holidays near zero) instead of counting all weekday hours alike.
Standard library only, so it is easy to test.
"""
import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
Z25 = 0.6744897501960817
# FX "day" is 17:00 ET to 17:00 ET. Weight applied to that whole session.
HOLIDAYS = {"2026-12-25": 0.10, "2027-01-01": 0.10, "2027-12-24": 0.4, "2027-12-25": 0.10}
# A volatility quote is priced from only if it is recent and tight. On 27 December 2026 an
# overnight quote of 0.17 bid, 3.2 offered, left over from the holiday, was read as 1.69.
VOL_MAX_AGE_H = 12.0             # hours the market has been open since the quote
VOL_MAX_WIDTH = 1.0              # bid-to-offer gap as a multiple of the midpoint


def ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2))


def session_date(t):
    """Date of the FX session containing t (rolls at 17:00 ET)."""
    e = t.astimezone(ET)
    return (e + timedelta(hours=7)).date()


def var_time(a, b, profile=None, hol_min=0.0):
    """Variance time from a to b, in trading days. profile: 24 weights by ET hour, mean 1."""
    if b <= a:
        return 0.0
    a, b = a.astimezone(UTC), b.astimezone(UTC)
    tot, cur = 0.0, a
    while cur < b:
        nxt = min(b, cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        d = session_date(cur)
        if d.weekday() < 5:
            w = profile[cur.astimezone(ET).hour] if profile else 1.0
            tot += (nxt - cur).total_seconds() / 86400 * w * max(hol_min, HOLIDAYS.get(d.isoformat(), 1.0))
        cur = nxt
    return tot


def market_hours(a, b):
    """Hours from a to b with the FX weekend (Friday 17:00 to Sunday 17:00 New York) left out."""
    if b <= a:
        return 0.0
    a, b = a.astimezone(UTC), b.astimezone(UTC)
    tot, cur = 0.0, a
    while cur < b:
        nxt = min(b, cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        if session_date(cur).weekday() < 5:
            tot += (nxt - cur).total_seconds() / 3600
        cur = nxt
    return tot


def quote_ok(bid, ask, age_hours):
    """Is a volatility quote fit to price from: two-sided, recent, and tight enough to mean something?"""
    if bid is None or ask is None or bid <= 0 or ask < bid:
        return False
    return age_hours <= VOL_MAX_AGE_H and ask - bid <= VOL_MAX_WIDTH * (ask + bid) / 2


def next_bd(d, n=1):
    while n:
        d += timedelta(days=1)
        if d.weekday() < 5 and HOLIDAYS.get(d.isoformat(), 1) > 0.2:
            n -= 1
    return d


def cut(d):
    """Option expiry instant: 10:00 New York."""
    return datetime(d.year, d.month, d.day, 10, tzinfo=ET)


def tenor_expiry(now, tenor):
    d = session_date(now)
    if tenor == "ON":
        return cut(next_bd(d))
    e = d + timedelta(days={"SW": 7, "2W": 14}[tenor])
    while e.weekday() > 4 or HOLIDAYS.get(e.isoformat(), 1) < 0.2:
        e += timedelta(days=1)
    return cut(e)


def total_var(now, settle, quotes, profile, hol_min=0.0):
    """Total variance now->settle. quotes: {tenor: vol as decimal}.

    Quoted vol is annualised on whole calendar days from trade date, so each quote
    carries sigma^2 * days/365 of variance; it is spread over variance time.
    """
    pts = [(0.0, 0.0)]
    for tn in ("ON", "SW", "2W"):
        if quotes.get(tn):
            e = tenor_expiry(now, tn)
            days = (e.date() - session_date(now)).days
            vt = var_time(now, e, profile, hol_min)
            if vt > pts[-1][0]:
                pts.append((vt, max(quotes[tn] ** 2 * days / 365, pts[-1][1])))
    if len(pts) == 1:
        raise ValueError("no vol quotes")
    x = var_time(now, settle, profile, hol_min)
    for (x0, w0), (x1, w1) in zip(pts, pts[1:]):
        if x <= x1:
            return w0 + (w1 - w0) * (x - x0) / (x1 - x0)
    x1, w1 = pts[-1]
    return w1 * x / x1


def prob_above(F, K, w, rr_ratio=0.0, bf_ratio=0.0, usd_base=False):
    """Fair value (0..1) of $1 paid if S_T > K. rr/bf are ratios to ATM vol."""
    if w <= 1e-14:
        return float(F > K)
    s = math.sqrt(w)
    b, c = rr_ratio / (2 * Z25), bf_ratio / Z25 ** 2

    def sd(k):
        x = 2 * math.tanh(math.log(k / F) / s / 2)       # smile flattens smoothly in the wings
        return s * max(0.25, 1 + b * x + c * x * x)

    def call(k):
        v = sd(k)
        d1 = math.log(F / k) / v + v / 2
        return F * ncdf(d1) - k * ncdf(d1 - v)

    h = F * s * 1e-3
    dig = (call(K - h) - call(K + h)) / (2 * h)
    # USD is the base currency: a dollar payout is an asset-or-nothing in quote terms.
    p = (call(K) + K * dig) / F if usd_base else dig
    return min(1.0, max(0.0, p))


def fee(p):
    return 0.07 * p * (1 - p)

def parse_schedule(text):
    """Pyth feed hours, e.g. 'America/New_York;O,O,O,O,0000-1700,C,1700-2400;1225/C'.
    Returns (tz, [sessions Mon..Sun], {MMDD: sessions}); a session is (start, end) in minutes."""
    tz, week, hol = (text.split(";") + ["", ""])[:3]

    def sess(x):
        if x == "O":
            return [(0, 1440)]
        if x in ("C", ""):
            return []
        return [(int(a[:2]) * 60 + int(a[2:]), int(b[:2]) * 60 + int(b[2:]))
                for a, b in (y.split("-") for y in x.split("&"))]

    return (ZoneInfo(tz), [sess(x) for x in week.split(",")],
            {h.split("/")[0]: sess(h.split("/")[1]) for h in hol.split(",") if "/" in h})


def effective_time(T, sched):
    """Last instant at or before T when the settlement feed is open.

    Kalshi's rule: if Pyth has no data at the stated time, the most recent value is used.
    So a contract observed while the feed is shut really settles on the feed's last print."""
    tz, week, hol = sched
    t = T.astimezone(tz)
    for back in range(12):
        d = (t - timedelta(days=back)).date()
        day0 = datetime(d.year, d.month, d.day, tzinfo=tz)
        for a, b in sorted(hol.get(f"{d:%m%d}", week[d.weekday()]), reverse=True):
            if day0 + timedelta(minutes=a) <= t:
                return min(t, day0 + timedelta(minutes=b))
    return T


def kelly(p, cost):
    """Fraction of bankroll that maximises log growth: pay `cost` for $1 with probability p."""
    return max(0.0, (p - cost) / (1 - cost)) if 0 < cost < 1 else 0.0
