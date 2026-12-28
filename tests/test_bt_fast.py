"""The replay's quicker prob_above must return exactly the number the scanner's own does.

    python tests/test_bt_fast.py
"""
import math, random, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import fx_pricer as fp
import bt_feed as bf


def main(n=300000):
    rng = random.Random(5)
    for i in range(n):
        F = rng.choice([0.6, 0.86, 1.05, 1.31, 7.84, 9.4, 17.8, 64.2, 152.0, 1480.0]) * rng.uniform(0.95, 1.05)
        sd = 10 ** rng.uniform(-4.5, -1.2)                            # forecast spread from 0.003% to 6%
        K = F * math.exp(rng.gauss(0, 1) * sd * rng.choice([0.2, 1, 3, 8]))
        w = sd * sd if rng.random() > 0.01 else rng.choice([0.0, 1e-15, 1e-14])
        rr, b = rng.uniform(-0.6, 0.6), rng.uniform(0.0, 0.2)
        if rng.random() < 0.2:
            rr = b = 0.0
        usd = rng.random() < 0.5
        bf._SEEN.clear()
        a, c = fp.prob_above(F, K, w, rr, b, usd), bf.prob_above(F, K, w, rr, b, usd)
        assert a == c, (F, K, w, rr, b, usd, a, c)
        assert bf.prob_above(F, K, w, rr, b, usd) == a                # the remembered answer
    print(f"all quick-pricer checks passed ({n:,} random inputs, equal bit for bit)")


if __name__ == "__main__":
    main()
