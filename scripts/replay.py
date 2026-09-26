#!/usr/bin/env python3
"""Run the staleness detectors over order books recorded during cycle 1.

Works offline, so the detectors in src/fair_value.py can be demonstrated and
regression-tested when no markets are open (Kalshi FX weeklies are unlisted
between Friday settlement and the following week's open).

    python scripts/replay.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from fair_value import flat_blocks, ladder_violations  # noqa: E402

BOOKS = ROOT / "data" / "recorded_books.json"


def main():
    books = json.loads(BOOKS.read_text(encoding="utf-8"))
    total_v = total_b = 0

    for name, b in books.items():
        if name.startswith("_"):
            continue
        rungs = [(k, p) for k, p in b["rungs"]]
        viol = ladder_violations(rungs)
        blocks = flat_blocks(rungs)
        total_v += len(viol)
        total_b += len(blocks)

        print(f"\n=== {name}  ({b['series']}, {len(rungs)} strikes) ===")
        print(f"  {b['note']}")

        if viol:
            print(f"  NON-MONOTONIC: {len(viol)} violation(s)")
            for k1, p1, k2, p2 in viol[:4]:
                print(f"     >{k1:.4f} bid {p1 * 100:>3.0f}c  vs  "
                      f">{k2:.4f} bid {p2 * 100:>3.0f}c   <-- impossible ordering")
            if len(viol) > 4:
                print(f"     ... and {len(viol) - 4} more")
        if blocks:
            print(f"  FLAT BLOCKS: {len(blocks)} run(s) of >=3 identical quotes")
            for blk in blocks[:4]:
                print(f"     {len(blk):>2} strikes {blk[0]:.4f}..{blk[-1]:.4f} "
                      f"at a single price")
            if len(blocks) > 4:
                print(f"     ... and {len(blocks) - 4} more")
        if not viol and not blocks:
            print("  clean: monotonic, no flat blocks")

    print(f"\ntotal across recorded books: {total_v} monotonicity violation(s), "
          f"{total_b} flat block(s)")
    print("Every one of these was present in a live, tradeable Kalshi book.")


if __name__ == "__main__":
    main()
