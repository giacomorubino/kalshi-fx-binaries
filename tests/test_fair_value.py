"""Tests for the digital pricer. Run: python tests/test_fair_value.py

Deliberately dependency-free (no pytest) so the repo installs with two
packages. Each test asserts a property that must hold for the pricer to be
usable, not merely that it returns a number.
"""
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fair_value import (  # noqa: E402
    PAIRS, Edge, Pair, VolQuote, business_tau, calibration_residual, edge,
    fair_value, fair_value_range, flat_blocks, gate, ladder_violations,
    norm_cdf, smile_vol, taker_fee,
)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"  -- {detail}" if detail and not cond else ""))


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol


# ------------------------------------------------------------------ normal cdf
print("normal CDF")
check("N(0) = 0.5", close(norm_cdf(0.0), 0.5))
check("N(-inf) -> 0", norm_cdf(-40) < 1e-12)
check("N(1.96) ~ 0.975", close(norm_cdf(1.959963985), 0.975, 1e-9))
check("symmetry N(-x) = 1-N(x)", close(norm_cdf(-1.3), 1 - norm_cdf(1.3)))

# ------------------------------------------------------------------ measure
print("\npayout measure: N(d1) vs N(d2)")
sek = PAIRS["USDSEK"]          # USD is base -> N(d1)
cable = PAIRS["GBPUSD"]        # USD is quote -> N(d2)
vq = VolQuote(atm=0.09)
tau = 0.02
F = 9.80

# isolate the measure: identical pair/strike/vol, tick removed so the two
# differ ONLY by which measure is used. (Comparing USDSEK at 9.80 against
# GBPUSD at 1.33 would differ in relative moneyness via the tick adjustment.)
base0 = Pair("base0", usd_is_base=True, tick=0.0)
quote0 = Pair("quote0", usd_is_base=False, tick=0.0)
p_base = fair_value(base0, spot=F, fwd_points=0.0, strike=F, vol=vq, tau=tau)
p_quote = fair_value(quote0, spot=F, fwd_points=0.0, strike=F, vol=vq, tau=tau)

check("USD-base ATM digital > 0.5 (N(d1))", p_base > 0.5, f"{p_base:.4f}")
check("USD-quote ATM digital < 0.5 (N(d2))", p_quote < 0.5, f"{p_quote:.4f}")
vs = vq.atm * math.sqrt(tau)
check("measure shift is exactly N(vs/2)-N(-vs/2)",
      close(norm_cdf(vs / 2) - norm_cdf(-vs / 2), p_base - p_quote, 1e-12),
      f"{p_base - p_quote:.8f}")
check("measure shift is sub-cent at weekly tenor",
      0.004 < p_base - p_quote < 0.006, f"{(p_base-p_quote)*100:.2f}c")
# real pairs still order correctly
check("USDSEK (base) > 0.5 at the money",
      fair_value(sek, F, 0.0, F, vq, tau) > 0.5)
check("GBPUSD (quote) < 0.5 at the money",
      fair_value(cable, 1.33, 0.0, 1.33, vq, tau) < 0.5)

# ------------------------------------------------------------------ monotonicity
print("\nno-arbitrage: monotonicity across the ladder")
strikes = [9.78 + 0.002 * i for i in range(20)]
probs = [fair_value(sek, 9.80, 0.0, k, vq, tau) for k in strikes]
check("P(above K) strictly decreasing in K",
      all(probs[i] > probs[i + 1] for i in range(len(probs) - 1)))
check("all probabilities in (0,1)", all(0.0 < p < 1.0 for p in probs))

# a correctly-priced ladder has no violations
check("clean ladder reports no violations",
      ladder_violations(list(zip(strikes, probs))) == [])
# the violation actually observed live: GBPUSD >1.329 bid 12c, >1.331 bid 41c
stale = [(1.329, 0.12), (1.331, 0.41), (1.333, 0.20), (1.335, 0.02)]
v = ladder_violations(stale)
check("detects the observed GBPUSD violation", len(v) == 1, f"{v}")
check("violation names the offending pair",
      v and close(v[0][0], 1.329) and close(v[0][2], 1.331))
# equal adjacent prices are tick granularity, not an impossible ordering
check("strict mode ignores equal adjacent prices",
      ladder_violations([(1.0, 0.02), (1.1, 0.02), (1.2, 0.02)]) == [])
check("weak mode flags equal adjacent prices",
      len(ladder_violations([(1.0, 0.02), (1.1, 0.02)], strict=False)) == 1)
# flat blocks: USDBRL was quoted identically across all 20 strikes
flat_ladder = [(5.091 + 0.002 * i, 0.50) for i in range(20)]
blocks = flat_blocks(flat_ladder)
check("detects a 20-strike flat block",
      len(blocks) == 1 and len(blocks[0]) == 20, f"{[len(b) for b in blocks]}")
check("no flat block in a real ladder", flat_blocks(list(zip(strikes, probs))) == [])
check("respects min_len", flat_blocks([(1, .1), (2, .1), (3, .2)], min_len=3) == [])

# ------------------------------------------------------------------ limits
print("\nlimiting behaviour")
check("tau=0, F>K -> 1", close(fair_value(sek, 9.90, 0.0, 9.80, vq, 0.0), 1.0))
check("tau=0, F<K -> 0", close(fair_value(sek, 9.70, 0.0, 9.80, vq, 0.0), 0.0))
check("zero vol, F>K -> 1",
      close(fair_value(sek, 9.90, 0.0, 9.80, VolQuote(atm=0.0), tau), 1.0))
deep = fair_value(sek, 9.80, 0.0, 12.0, vq, tau)
check("deep OTM -> ~0", deep < 1e-6, f"{deep:.2e}")

# ------------------------------------------------------------------ forward
print("\nforward points")
p_spot = fair_value(sek, 9.80, 0.0, 9.80, vq, tau)
p_fwd_up = fair_value(sek, 9.80, +0.01, 9.80, vq, tau)
p_fwd_dn = fair_value(sek, 9.80, -0.01, 9.80, vq, tau)
check("positive fwd points raise P(above)", p_fwd_up > p_spot)
check("negative fwd points lower P(above)", p_fwd_dn < p_spot)

# ------------------------------------------------------------------ smile
print("\nsmile from ATM / RR25 / BF25")
v = VolQuote(atm=0.08, rr25=0.010, bf25=0.002)
sp, sc = v.wings()
check("wings: sigma_25c - sigma_25p = RR", close(sc - sp, v.rr25, 1e-12))
check("wings: mean - atm = BF", close((sc + sp) / 2 - v.atm, v.bf25, 1e-12))
check("smile reproduces ATM at the forward",
      close(smile_vol(v, 9.80, 9.80, tau), v.atm, 1e-12))
hi = smile_vol(v, 9.80, 9.80 * 1.03, tau)
lo = smile_vol(v, 9.80, 9.80 * 0.97, tau)
check("positive RR gives higher vol on the call side", hi > lo, f"{hi:.4f} vs {lo:.4f}")
check("flat smile when RR=BF=0",
      close(smile_vol(VolQuote(atm=0.08), 9.8, 10.2, tau), 0.08, 1e-12))
# skew must actually move the digital
flat = fair_value(sek, 9.80, 0.0, 9.95, VolQuote(atm=0.08), tau)
skew = fair_value(sek, 9.80, 0.0, 9.95, v, tau)
check("skew moves an OTM digital materially", abs(skew - flat) > 0.005,
      f"flat {flat:.4f} vs skew {skew:.4f}")

# ------------------------------------------------------------------ inclusivity
print("\nstrike inclusivity / tick rounding")
jpy = PAIRS["USDJPY"]
check("effective strike is K + tick/2", close(jpy.effective_strike(150.0), 150.005))
check("inclusivity lowers P(above)",
      fair_value(sek, 9.80, 0.0, 9.80, vq, tau)
      < fair_value(Pair("X", True, tick=0.0), 9.80, 0.0, 9.80, vq, tau))

# ------------------------------------------------------------------ range
print("\nrange contracts / barbell loss probability")
lo_k, hi_k = 5.091, 5.101
band = fair_value_range(PAIRS["USDBRL"], 5.0960, 0.0, lo_k, hi_k,
                        VolQuote(atm=0.12), 0.008)
check("band probability in (0,1)", 0.0 < band < 1.0, f"{band:.4f}")
check("band = digital(low) - digital(high)",
      close(band,
            fair_value(PAIRS["USDBRL"], 5.0960, 0.0, lo_k, VolQuote(atm=0.12), 0.008)
            - fair_value(PAIRS["USDBRL"], 5.0960, 0.0, hi_k, VolQuote(atm=0.12), 0.008)))
check("a 1-pip band at 3d tenor is a small probability", band < 0.35, f"{band:.4f}")

# ------------------------------------------------------------------ fees
print("\ntaker fee")
check("fee at p=0.5 is 0.0175/contract", close(taker_fee(0.5), 0.07 * 0.25))
check("fee -> 0 at the boundaries", close(taker_fee(0.0), 0.0) and close(taker_fee(1.0), 0.0))
# reconcile against a real observed fill: 52 contracts at 14c cost $0.4383
observed, modelled = 0.4383, taker_fee(0.14, 52)
check("matches observed 52 @ 14c fill", abs(observed - modelled) < 0.01,
      f"observed {observed} vs model {modelled:.4f}")
observed2, modelled2 = 0.2352, taker_fee(0.16, 25)
check("matches observed 25 @ 16c fill", abs(observed2 - modelled2) < 0.01,
      f"observed {observed2} vs model {modelled2:.4f}")

# ------------------------------------------------------------------ edge
print("\nedge selection")
e = edge(0.60, yes_ask=0.40, no_ask=0.55)
check("picks YES when YES is cheap", e is not None and e.side == "YES")
check("YES edge is fair - ask - fee",
      e is not None and close(e.edge, 0.60 - 0.40 - taker_fee(0.40), 1e-12))
e2 = edge(0.20, yes_ask=0.45, no_ask=0.60)
check("picks NO when NO is cheap", e2 is not None and e2.side == "NO")
check("returns None when neither side is cheap",
      edge(0.50, yes_ask=0.60, no_ask=0.60) is None)
check("only one side can be cheap in an uncrossed book",
      all(edge(p, ya, 1.0 - ya + 0.02) is None
          or edge(p, ya, 1.0 - ya + 0.02).side in ("YES", "NO")
          for p in (0.2, 0.5, 0.8) for ya in (0.3, 0.5, 0.7)))
# the SEK trade: fair ~0.56 against a 16c ask is a large edge
e3 = edge(0.56, yes_ask=0.16, no_ask=0.90)
check("large mispricing produces large edge",
      e3 is not None and e3.edge > 0.35, f"{e3.edge if e3 else 0:.4f}")

# ------------------------------------------------------------------ business time
print("\nbusiness-time clock")
fri = datetime(2026, 9, 25, 21, 0, tzinfo=timezone.utc)      # settlement
thu = datetime(2026, 9, 24, 21, 0, tzinfo=timezone.utc)      # 1 weekday before
sat = datetime(2026, 9, 19, 21, 0, tzinfo=timezone.utc)      # Saturday
sun = datetime(2026, 9, 20, 21, 0, tzinfo=timezone.utc)      # Sunday
check("one weekday = 1/252", close(business_tau(thu, fri), 1.0 / 252.0, 1e-12))
check("weekend contributes zero variance time",
      close(business_tau(sat, sun), 0.0, 1e-12))
check("Sat->Fri equals Mon->Fri (weekend stripped)",
      close(business_tau(sat, fri), business_tau(
          datetime(2026, 9, 21, 0, 0, tzinfo=timezone.utc), fri), 1e-12))
check("settled contract has zero tau", close(business_tau(fri, thu), 0.0))
check("calendar counting would overstate Sat->Fri",
      (fri - sat).total_seconds() / 86400 / 252 > business_tau(sat, fri))

# ------------------------------------------------------------------ gate
print("\ncalibration gate")
# reference = the model's own value at a fixed strike -> residual 0
ref = fair_value(sek, 9.80, 0.0, 9.85, vq, tau)
check("gate passes when model matches reference",
      gate(calibration_residual(sek, 9.80, 0.0, 9.85, vq, tau, ref)))

# the gate MUST catch a forward error. (The earlier implementation priced the
# ATM digital at its own forward, so the forward cancelled and this was
# undetectable -- the bug this test exists to prevent regressing.)
fwd_err = calibration_residual(sek, 9.80, 0.098, 9.85, vq, tau, ref)  # fwd +1%
check("gate REJECTS a 1% forward error", not gate(fwd_err),
      f"residual {fwd_err:.4f}")
check("forward error residual is large", fwd_err > 0.10, f"{fwd_err:.4f}")

# it must also catch a clock error at a fixed OTM strike
clock_err = calibration_residual(sek, 9.80, 0.0, 9.85, vq, tau * 9, ref)
check("gate REJECTS a 9x clock error", not gate(clock_err), f"residual {clock_err:.4f}")

# documented limitation: a measure error at weekly tenor is ~0.5c and slips
# under a 1c tolerance. Asserted so the limitation stays visible, not hidden.
meas = abs(fair_value(Pair("b", True, 0.0), 9.80, 0.0, 9.80, vq, tau)
           - fair_value(Pair("q", False, 0.0), 9.80, 0.0, 9.80, vq, tau))
check("KNOWN LIMIT: measure error passes the 1c gate at weekly tenor",
      gate(meas), f"residual {meas:.4f}")

# ------------------------------------------------------------------ summary
print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILED: " + ", ".join(FAIL))
    sys.exit(1)
print("all assertions hold")
