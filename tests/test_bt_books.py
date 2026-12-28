"""bt_books.DayBook must give the same book as kalshi_book.book_at, which replays from the first row.

Uses the recorded files in data/vendor. Skips (and says so) when the store is not on this machine.

    python tests/test_bt_books.py
"""
import random, sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import bt_books as bb
import kac_store as ks
import kalshi_book as kb


def close(a, b):
    return a.keys() == b.keys() and all(abs(a[k] - b[k]) < 1e-9 for k in a)


def main(files=40, times=15):
    try:
        f = ks.files()
    except Exception:
        print("order book store not found: bt_books check skipped")
        return
    f = f[f.readable & (f.rows >= 20)]
    long = f[f.rows >= 150000]
    f = pd.concat([f[f.rows <= 60000], long.iloc[:: max(1, len(long) // 2)].head(2)])     # two very long files as well
    rng = random.Random(11)
    picks = rng.sample(range(len(f) - 2), min(files, len(f) - 2)) + [len(f) - 2, len(f) - 1]
    checked = 0
    for i in picks:
        r = f.iloc[i]
        path = ks.l2_path(r.market_ticker, r.date)
        if not path.exists():
            continue
        rows = kb.read(path)
        day = bb.DayBook(path)
        d0 = datetime.fromisoformat(str(r.date)[:10])
        stamps = [x["local_timestamp"] for x in rows if x["local_timestamp"] is not None]
        whens = [d0 + timedelta(seconds=rng.uniform(0, 86400)) for _ in range(times)]
        whens += [d0, d0 + timedelta(days=1), stamps[0], stamps[-1], stamps[len(stamps) // 2],
                  stamps[-1] + timedelta(microseconds=1)]
        for w in whens:
            slow, fast = kb.book_at(rows, w), day.at(w)
            assert close(slow.yes, fast.yes) and close(slow.no, fast.no), (r.market_ticker, r.date, w)
            checked += 1
        again = day.at(whens[0])                                         # the remembered answer must not be shared
        again.yes[0.5] = 1.0
        assert 0.5 not in day.at(whens[0]).yes or close(kb.book_at(rows, whens[0]).yes, day.at(whens[0]).yes)
    print(f"all order book lookup checks passed ({checked} books on {len(picks)} files)")


if __name__ == "__main__":
    main()
