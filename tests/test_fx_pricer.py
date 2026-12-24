"""Checks for src/fx_pricer.py, including September's Bloomberg OVML digitals."""
import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from fx_pricer import ET, prob_above, total_var, var_time

# (name, F, K, vol, rr, bf, usd_base, OVML price in cents), all 3-calendar-day screens
OVML = [("USDSEK", 9.8314, 9.7830, .09749, .00613, .00180, True, 73.67),
        ("USDMXN", 17.2986, 17.2986, .07989, .0148, .00311, True, 45.89),
        ("GBPUSD", 1.3346, 1.3346, .05805, -.00497, .00135, False, 53.93),
        ("USDBRL", 5.1048, 5.1048, .13627, .00741, .00168, True, 49.01),
        ("USDNOK", 9.4420, 9.4420, .08815, .00831, .00210, True, 49.12),
        ("NZDUSD", .5726, .5726, .10287, -.00699, .00181, False, 53.69),
        ("USDINR", 95.6375, 95.6375, .05427, .00131, .00138, True, 49.50),
        ("USDCHF", .8202, .8290, .07128, -.00328, .00134, True, 6.90)]
gaps, old = [], []
for n, F, K, v, rr, bf, b, ref in OVML:
    w = v * v * 3 / 365
    m = 100 * prob_above(F, K, w, rr / v, bf / v, b)
    flat = 100 * prob_above(F, K, w, 0, 0, b)
    gaps.append(abs(m - ref)); old.append(abs(flat - ref))
    print(f"{n}: model {m:5.1f}  OVML {ref:5.1f}  diff {m - ref:+.1f}   (ignoring skew {flat:.1f})")
print(f"mean gap to OVML {sum(gaps)/len(gaps):.1f}c, largest {max(gaps):.1f}c; ignoring skew {sum(old)/len(old):.1f}c, {max(old):.1f}c")

ps = [prob_above(1.07, 1.05 + i * .0005, 2e-5, -.13, .04) for i in range(80)]
assert all(a >= b - 1e-9 for a, b in zip(ps, ps[1:])), "not monotonic"
assert abs(prob_above(100, 100, 1e-4) - .498) < .001
assert prob_above(100, 100, 1e-4, usd_base=True) > prob_above(100, 100, 1e-4)
f, m = datetime(2026, 11, 13, 17, tzinfo=ET), datetime(2026, 11, 15, 17, tzinfo=ET)
assert var_time(f, m) == 0, "weekend must carry no variance"
assert abs(var_time(m, datetime(2026, 11, 16, 17, tzinfo=ET)) - 1) < 1e-9
assert abs(var_time(datetime(2026, 12, 24, 17, tzinfo=ET), datetime(2026, 12, 25, 17, tzinfo=ET)) - .1) < 1e-9
n0, q = datetime(2026, 11, 10, 12, tzinfo=ET), {"ON": .07, "SW": .08}
assert total_var(n0, datetime(2026, 11, 11, 17, tzinfo=ET), q, None) < total_var(n0, datetime(2026, 11, 13, 17, tzinfo=ET), q, None)
print("all assertions passed")
