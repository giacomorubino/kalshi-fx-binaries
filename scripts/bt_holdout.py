#!/usr/bin/env python3
"""Open the holdout once, as docs/HOLDOUT_PROTOCOL.md sets out.

    python scripts/bt_holdout.py inputs      hash every input and write docs/HOLDOUT_MANIFEST.json (committed and pushed before opening)
    python scripts/bt_holdout.py rehearse    every scoring step on invented outcomes; shows only whether each step ran and the checks
    python scripts/bt_holdout.py open        the real run: every scoring step in order, unattended, once

`open` refuses to run unless the code is exactly the tagged commit, the working tree is clean
and the holdout has not been opened before. It stops at the first step that fails, which
includes the outcome-free checks of the fills, so a faulty set of fills is never scored.
"""
import argparse, hashlib, json, os, platform, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BT = ROOT / "data" / "vendor" / "backtest"
MANIFEST = ROOT / "docs" / "HOLDOUT_MANIFEST.json"
OPENED = BT / "HOLDOUT_OPENED.json"
TAG = "holdout-v1"
PY = [sys.executable, "-u", "-W", "ignore"]

# the fills and their outcome-free checks first, for both sets of pairs; nothing is scored until every check has passed
STEPS = [["scripts/bt_phase2.py", "trade", "--period", "holdout"],
         ["scripts/bt_phase2.py", "starts", "--period", "holdout"],
         ["scripts/bt_phase2.py", "check", "--period", "holdout"],
         ["scripts/bt_phase2.py", "trade", "--period", "holdout", "--set", "new"],
         ["scripts/bt_phase2.py", "starts", "--period", "holdout", "--set", "new"],
         ["scripts/bt_phase2.py", "check", "--period", "holdout", "--set", "new"],
         ["scripts/bt_phase1.py", "score", "--period", "holdout"],
         ["scripts/bt_phase1.py", "placebo", "--period", "holdout"],
         ["scripts/bt_phase2.py", "score", "--period", "holdout"],
         ["scripts/bt_phase2.py", "realism", "--period", "holdout"],
         ["scripts/bt_phase1.py", "score", "--period", "holdout", "--set", "new"],
         ["scripts/bt_phase2.py", "score", "--period", "holdout", "--set", "new"],
         ["scripts/bt_phase2.py", "realism", "--period", "holdout", "--set", "new"]]
LISTED = ["data/vendor/kacdata/l2", "data/vendor/kacdata/trades", "data/vendor/kacdata/derived/quotes_1m", "data/vendor/lseg"]
INPUTS = ["config.json", "data/vendor/kacdata/derived/contracts.parquet", "data/vendor/kacdata/derived/files.parquet",
          "data/vendor/kalshi/outcomes.parquet", "data/vendor/backtest/pyth_schedule.json"]
BUILDS = ["phase1/holdout", "phase1/holdout_shift24h", "phase1/holdout_swap", "phase1/holdout_new", "phase2/holdout", "phase2/holdout_new"]
OUTPUTS = ["trades.parquet", "favourites.parquet", "orders.json", "verdict.json", "starts.json"]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def state():
    """The commit, and whether the code is exactly what was tagged."""
    head = git("rev-parse", "HEAD")
    tagged = git("rev-parse", f"{TAG}^{{commit}}")
    same = subprocess.run(["git", "diff", "--quiet", TAG, "HEAD", "--", "scripts", "src", "tests", "config.json"], cwd=ROOT).returncode == 0
    after = subprocess.run(["git", "merge-base", "--is-ancestor", TAG, "HEAD"], cwd=ROOT).returncode == 0
    return dict(head=head, tag=tagged, code_identical_to_tag=same and after, clean=git("status", "--porcelain") == "")


def versions():
    import numpy, pandas, pyarrow
    return dict(python=platform.python_version(), numpy=numpy.__version__, pandas=pandas.__version__, pyarrow=pyarrow.__version__)


def listing(folder):
    """One hash for a folder of many files: every file's path and size."""
    h = hashlib.sha256()
    for f in sorted((ROOT / folder).rglob("*")):
        if f.is_file():
            h.update(f"{f.relative_to(ROOT).as_posix()}|{f.stat().st_size}\n".encode())
    return h.hexdigest()


def hash_inputs():
    gone = [p for p in INPUTS if not (ROOT / p).exists()] + [b for b in BUILDS if not any((BT / b).glob("*.parquet"))]
    if gone:
        raise SystemExit(f"refusing: inputs or builds are missing: {gone}")
    files = {p: sha(ROOT / p) for p in INPUTS}
    files.update({f"{d} (names and sizes)": listing(d) for d in LISTED})
    for b in BUILDS:
        for f in sorted((BT / b).glob("*")):
            if f.is_file() and "blind" not in f.name and f.name not in OUTPUTS:
                files[f"data/vendor/backtest/{b}/{f.name}"] = sha(f)
    return files


def inputs(a):
    st = state()
    m = dict(protocol="docs/HOLDOUT_PROTOCOL.md", tag=TAG, written=now(), git=st, versions=versions(), inputs=hash_inputs(), runs=[])
    MANIFEST.write_text(json.dumps(m, indent=1))
    print(f"{len(m['inputs'])} input files hashed; commit {st['head'][:10]}, code identical to {TAG}: {st['code_identical_to_tag']}; written to {MANIFEST.relative_to(ROOT)}")


def run_steps(blind, log):
    env = dict(os.environ, PYTHONHASHSEED="0")
    env.pop("BT_BLIND", None)
    if not blind:
        env["BT_HOLDOUT_RUN"] = "1"
    done = []
    with open(log, "a", buffering=1, encoding="utf-8") as out:
        for step in STEPS:
            cmd = step + (["--blind"] if blind else [])
            out.write(f"\n=== {now()} start {' '.join(cmd)}\n")
            r = subprocess.run(PY + cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, env=env)
            out.write(f"=== {now()} end {' '.join(cmd)} (exit {r.returncode})\n")
            done.append(dict(step=" ".join(cmd), exit=r.returncode, ended=now()))
            print(f"exit {r.returncode}  {' '.join(cmd)}", flush=True)
            if r.returncode != 0 and not blind:
                break                                    # the real run stops at the first fault
    return done


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def rehearse(a):
    st = state()
    if not st["code_identical_to_tag"] or not MANIFEST.exists():
        raise SystemExit(f"refusing: the rehearsal is run on the tagged code, after `inputs` ({st})")
    log = BT / "holdout_rehearsal.log"
    if log.exists():
        log.unlink()
    done = run_steps(True, log)
    text = log.read_text(encoding="utf-8").splitlines()
    print("the outcome-free checks of the fills, from the rehearsal (nothing else in its log is meant to be read):")
    on = False
    for line in text:
        if line.startswith("=== "):
            on = " check " in line and " start " in line
        elif on and (line.startswith("  ok") or line.startswith("  FAIL") or line.startswith("fills ")):
            print("   " + line)
    bad = [d for d in done if d["exit"] != 0]
    blind = {f.relative_to(BT).as_posix(): sha(f) for b in ("phase2/holdout", "phase2/holdout_new") for f in sorted((BT / b).glob("*_blind.*"))}
    m = json.loads(MANIFEST.read_text())
    m["rehearsal"] = dict(ended=now(), git=st, clean=not bad, steps=done, inputs_digest=digest(hash_inputs()), files=blind, log_sha256=sha(log))
    MANIFEST.write_text(json.dumps(m, indent=1))
    print(f"rehearsal: {len(done) - len(bad)} of {len(done)} steps ran clean" + ("" if not bad else "; FAILED: " + "; ".join(d["step"] for d in bad)))
    raise SystemExit(1 if bad else 0)


def open_(a):
    st = state()
    if not (st["code_identical_to_tag"] and st["clean"]):
        raise SystemExit(f"refusing: the code must be exactly {TAG} with a clean working tree ({st})")
    if not MANIFEST.exists():
        raise SystemExit("refusing: run `inputs` first, then commit and push the manifest")
    m = json.loads(MANIFEST.read_text())
    changed = [p for p, h in hash_inputs().items() if m["inputs"].get(p) != h]
    if changed or len(hash_inputs()) != len(m["inputs"]):
        raise SystemExit(f"refusing: inputs differ from the manifest: {changed[:5]}")
    reh = m.get("rehearsal") or {}
    if not (reh.get("clean") and reh.get("inputs_digest") == digest(hash_inputs()) and reh.get("git", {}).get("tag") == st["tag"]
            and reh.get("git", {}).get("code_identical_to_tag")):
        raise SystemExit("refusing: there is no clean rehearsal on this tag and these inputs in the manifest")
    real = [n for b in ("phase2/holdout", "phase2/holdout_new") for n in OUTPUTS if (BT / b / n).exists()]
    already = OPENED.exists() or bool(m["runs"]) or bool(real) or (BT / "holdout_run.log").exists()
    if already and not a.rerun:
        raise SystemExit("refusing: the holdout has been opened before (sentinel, manifest, outputs or log on file). A second run needs --rerun with the reason.")
    first = not already
    if first:
        OPENED.write_text(json.dumps(dict(opened=now(), commit=st["head"]), indent=1))
    log = BT / ("holdout_run.log" if first else f"holdout_rerun_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.log")
    started = now()
    done = run_steps(False, log)
    outs = {}
    for b in ("phase2/holdout", "phase2/holdout_new"):
        for n in OUTPUTS:
            if (BT / b / n).exists():
                outs[f"{b}/{n}"] = sha(BT / b / n)
    outs[log.name] = sha(log)
    m["runs"].append(dict(kind="first run" if first else "rerun", reason=a.rerun or "", started=started, ended=now(), git=st, versions=versions(),
                          steps=done, outputs=outs))
    MANIFEST.write_text(json.dumps(m, indent=1))
    bad = [d for d in done if d["exit"] != 0]
    print(f"holdout run finished: {len(done)} steps, " + ("all clean" if not bad else "STOPPED at " + bad[0]["step"]) + f"; log {log.name}")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["inputs", "rehearse", "open"])
    ap.add_argument("--rerun", default="", help="open: the reason for running again after the holdout has been opened")
    a = ap.parse_args()
    {"inputs": inputs, "rehearse": rehearse, "open": open_}[a.what](a)
