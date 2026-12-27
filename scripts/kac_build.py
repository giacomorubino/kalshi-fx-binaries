#!/usr/bin/env python3
"""Check every downloaded order book file and build the tables the analysis reads.

    python scripts/kac_build.py                 build everything not yet built
    python scripts/kac_build.py --rebuild       start again from the raw files
    python scripts/kac_build.py --events KXUSDSEKAW-26SEP25
    python scripts/kac_build.py --verify 500    compare 500 random minute rows with a full replay

Reads   data/vendor/kacdata/l2/<YYYY>/<MM>/<DD>/<market_ticker>.parquet
        data/vendor/kalshi/outcomes.parquet     how each contract settled (scripts/kalshi_outcomes.py)
Writes  data/vendor/kacdata/derived/
    contracts.parquet            one row per FX contract: pair, strike, settlement time, result,
                                 settlement value, volume, days recorded
    files.parquet                one row per raw file: size, rows, and the result of each check
    quotes_1m/<series>/<event_ticker>.parquet
                                 the top of each contract's book, one row per minute in which
                                 the book changed (state at the end of that minute)
    lifecycle.parquet            when each FX contract was created, opened, closed, determined
                                 and settled, from the vendor's daily status files

Checks on every raw file:
    readable, with the expected columns
    starts with a full snapshot of the book
    the best YES bid and best NO bid never add to more than $1
    no change takes a price level below zero
    replaying the day's changes reproduces the end-of-day snapshot the vendor stored

Columns of quotes_1m (prices in dollars, sizes in contracts, times in UTC):
    minute, market_ticker
    yes_bid, yes_bid_size, yes_bid_size_2c, yes_bid_size_5c     best bid for YES, size there, size within 2c and 5c
    yes_ask, yes_ask_size, yes_ask_size_2c, yes_ask_size_5c     best offer of YES (1 - best NO bid), same sizes
    changes                                                     book changes in that minute
Buying NO costs 1 - yes_bid, and the size available is yes_bid_size. A missing price means
that side of the book was empty. To get the book at any minute, take the last row at or
before it (src/kac_store.py does this).
"""
import argparse, json, math, re, sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "vendor" / "kacdata"
RAW, DER = OUT / "l2", OUT / "derived"
FX = re.compile(r"KX(USD[A-Z]{3}|(?:EUR|GBP|AUD|NZD)USD)(AD|AW|W)?")
COLS = {"market_ticker", "timestamp", "local_timestamp", "event_type", "yes_prices", "yes_sizes",
        "no_prices", "no_sizes", "delta_price", "delta_size", "delta_side"}
TICK = 10000                                                  # prices held as whole ten-thousandths
MIN = 60_000_000                                              # microseconds in a minute
DAY = 1440 * MIN


def contracts():
    """One row per FX contract, from the vendor's catalog."""
    c = pd.read_parquet(OUT / "markets.parquet", columns=["event_ticker", "market_ticker", "series", "title", "yes_sub_title",
                                                         "market_start", "market_end", "record_start", "record_end"])
    c = c[c.series.map(lambda s: bool(FX.fullmatch(str(s))))].copy()
    m = c.market_ticker.str.extract(r"-([BT]?)(\d+(?:\.\d+)?)$")
    c["pair"] = c.series.str.extract(r"^KX([A-Z]{6})")[0]
    c["kind"] = m[0].map({"": "above", "B": "between", "T": "tail"})
    c["strike"] = m[1].astype(float)
    c["frequency"] = np.where(c.series.str.endswith("AW") | c.series.isin(["KXNZDUSD", "KXUSDJPYW"]), "weekly", "daily")
    c = c.rename(columns={"market_end": "settles", "market_start": "opens", "yes_sub_title": "label"})
    # the recording also picked up a few markets that had settled long before it began (2023 listings
    # that Kalshi still broadcast). They are kept, flagged, and left out by the reader.
    c["settled_before_recording"] = c.settles < c.record_start
    return c[["market_ticker", "event_ticker", "series", "pair", "frequency", "kind", "strike", "label", "title",
              "opens", "settles", "record_start", "record_end", "settled_before_recording"]].sort_values(["series", "settles", "strike"]).reset_index(drop=True)


def top(side, n2, n5):
    """Best price and sizes of a {price: size} side of bids, prices in ticks."""
    if not side:
        return None, 0.0, 0.0, 0.0
    b = max(side)
    s2 = s5 = 0.0
    for p, s in side.items():
        if p >= b - n5:
            s5 += s
            if p >= b - n2:
                s2 += s
    return b, side[b], s2, s5


def _same(a, b):
    return all(abs(a.get(k, 0.0) - b.get(k, 0.0)) < 1e-6 for k in set(a) | set(b))


def one_file(path):
    """Replay one raw file. Returns (stats dict, list of minute rows)."""
    st = {"path": "/".join(path.parts[-4:]), "bytes": path.stat().st_size, "rows": 0, "snapshots": 0, "changes": 0,
          "readable": False, "starts_with_snapshot": False, "crossed_rows": 0, "negative_levels": 0, "end_of_day_match": None,
          "first_change": None, "last_change": None, "error": None}
    try:
        t = pq.read_table(path)
    except Exception as e:
        st["error"] = str(e)[:120]
        return st, []
    if not COLS <= set(t.column_names):
        st["error"] = "columns missing"
        return st, []
    n = t.num_rows
    st.update(readable=True, rows=n)
    if n == 0:
        return st, []
    snap = pc.equal(t["event_type"], "orderbook_snapshot").to_numpy(zero_copy_only=False)
    when = pc.cast(pc.coalesce(t["timestamp"], t["local_timestamp"]), pa.int64()).to_numpy(zero_copy_only=False)
    local = pc.cast(t["local_timestamp"], pa.int64()).to_numpy(zero_copy_only=False)
    dp = np.rint(pc.fill_null(pc.cast(t["delta_price"], pa.float64()), 0.0).to_numpy(zero_copy_only=False) * TICK).astype(np.int64)
    ds = pc.fill_null(pc.cast(t["delta_size"], pa.float64()), 0.0).to_numpy(zero_copy_only=False)
    isyes = pc.fill_null(pc.equal(t["delta_side"], "yes"), False).to_numpy(zero_copy_only=False)
    lists = {k: t[k] for k in ("yes_prices", "yes_sizes", "no_prices", "no_sizes")}
    st.update(snapshots=int(snap.sum()), changes=int(n - snap.sum()), starts_with_snapshot=bool(snap[0]))
    ch = when[~snap]
    if len(ch):
        st["first_change"], st["last_change"] = pd.Timestamp(int(ch.min()), unit="us"), pd.Timestamp(int(ch.max()), unit="us")
    day0 = (int(local[0]) if snap[0] else int(when.min())) // DAY * DAY
    eod = day0 + DAY

    def load(i):
        y = {int(round(float(p) * TICK)): float(s) for p, s in zip(lists["yes_prices"][i].as_py() or [], lists["yes_sizes"][i].as_py() or [])}
        o = {int(round(float(p) * TICK)): float(s) for p, s in zip(lists["no_prices"][i].as_py() or [], lists["no_sizes"][i].as_py() or [])}
        return y, o

    yes, no, rows, cur, dirty, count = {}, {}, [], None, False, 0

    def emit(minute):
        by, bys, by2, by5 = top(yes, 200, 500)
        bn, bns, bn2, bn5 = top(no, 200, 500)
        if by is not None and bn is not None and by + bn > TICK:
            st["crossed_rows"] += 1
        rows.append((minute * MIN, None if by is None else by / TICK, bys, by2, by5,
                     None if bn is None else (TICK - bn) / TICK, bns, bn2, bn5, count))

    for i in range(n):
        if snap[i]:
            w = int(local[i])
            if i == n - 1 and i > 0 and w == eod:               # the vendor's end-of-day book: compare, do not emit
                y, o = load(i)
                st["end_of_day_match"] = bool(_same(y, yes) and _same(o, no))
                break
            m = w // MIN
        else:
            m = int(when[i]) // MIN
        if cur is not None and m > cur and dirty:
            emit(cur)
            dirty, count = False, 0
        if cur is None or m > cur:
            cur = m
        if snap[i]:
            yes, no = load(i)
        else:
            side = yes if isyes[i] else no
            p = int(dp[i])
            s = side.get(p, 0.0) + ds[i]
            if s < -1e-6:
                st["negative_levels"] += 1
            if s > 1e-9:
                side[p] = s
            else:
                side.pop(p, None)
        dirty, count = True, count + 1
    if dirty and cur is not None:
        emit(min(cur, eod // MIN - 1))
    return st, rows


SCHEMA = pa.schema([("minute", pa.timestamp("us", tz="UTC")), ("market_ticker", pa.string()),
                    ("yes_bid", pa.float64()), ("yes_bid_size", pa.float64()), ("yes_bid_size_2c", pa.float64()), ("yes_bid_size_5c", pa.float64()),
                    ("yes_ask", pa.float64()), ("yes_ask_size", pa.float64()), ("yes_ask_size_2c", pa.float64()), ("yes_ask_size_5c", pa.float64()),
                    ("changes", pa.int32())])


def one_event(job):
    """All raw files of one event -> one quotes file. Returns the per-file stats."""
    event, series, files = job
    stats, cols = [], [[] for _ in SCHEMA.names]
    for ticker, path in files:
        st, rows = one_file(Path(path))
        st.update(market_ticker=ticker, event_ticker=event, series=series, date=pd.Timestamp("-".join(Path(path).parts[-4:-1])), minutes=len(rows))
        stats.append(st)
        for r in rows:
            cols[0].append(r[0]); cols[1].append(ticker)
            for k in range(1, 10):
                cols[k + 1].append(r[k])
    out = DER / "quotes_1m" / series / f"{event}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tbl = pa.table([pa.array(c, type=f.type) for c, f in zip(cols, SCHEMA)], schema=SCHEMA)
    tbl = tbl.sort_by([("market_ticker", "ascending"), ("minute", "ascending")])
    part = out.with_suffix(".part")
    pq.write_table(tbl, part, compression="zstd")
    part.replace(out)
    return stats


def _eq(a, b):
    a = None if a is None or (isinstance(a, float) and math.isnan(a)) else a
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) < 1e-9)


def verify(n, seed=7):
    """Compare random rows of the minute tables with an independent full replay of the raw file."""
    sys.path.insert(0, str(ROOT / "src"))
    import kalshi_book as kb
    files = pd.read_parquet(DER / "files.parquet")
    files = files[files.minutes > 0]
    files = files.sample(min(len(files), max(20, n // 10)), random_state=seed)
    checked = bad = 0
    for ev, series, tk, day, path in zip(files.event_ticker, files.series, files.market_ticker, files.date, files.path):
        q = pd.read_parquet(DER / "quotes_1m" / series / f"{ev}.parquet")
        q = q[(q.market_ticker == tk) & (q.minute.dt.tz_localize(None).dt.normalize() == day)]
        if q.empty:
            continue
        rows = kb.read(RAW / path)
        for r in q.sample(min(len(q), 10), random_state=seed).itertuples():
            b = kb.book_at(rows, r.minute.tz_localize(None).to_pydatetime() + timedelta(minutes=1))
            by, bys = kb.best(b.yes)
            bn, bns = kb.best(b.no)
            same = (_eq(r.yes_bid, by) and _eq(r.yes_ask, None if bn is None else round(1 - bn, 4))
                    and abs(r.yes_bid_size - bys) < 1e-6 and abs(r.yes_ask_size - bns) < 1e-6)
            checked, bad = checked + 1, bad + (not same)
    print(f"minute rows compared with a full replay: {checked}, differences: {bad}", flush=True)
    return bad


def lifecycle(rebuild=False):
    """FX rows of the vendor's daily status files (all Kalshi markets) -> derived/lifecycle.parquet."""
    src, out = sorted((OUT / "lifecycle").rglob("*.parquet")), DER / "lifecycle.parquet"
    if not src or (out.exists() and not rebuild and out.stat().st_mtime > max(f.stat().st_mtime for f in src)):
        return
    parts = []
    for f in src:
        t = pq.read_table(f, columns=["market_ticker", "timestamp", "market_lifecycle_json"])
        parts.append(t.filter(pc.match_substring_regex(t["market_ticker"], "^" + FX.pattern + "-")))
    d = pa.concat_tables(parts).to_pandas()
    j = d.market_lifecycle_json.map(json.loads)
    d["event"] = j.map(lambda x: x.get("event_type"))
    d["result"] = j.map(lambda x: x.get("result") or None)
    d["settlement_value"] = pd.to_numeric(j.map(lambda x: x.get("settlement_value")), errors="coerce")
    d = d.rename(columns={"timestamp": "time", "market_lifecycle_json": "detail"})
    d["time"] = d.time.dt.tz_localize("UTC")
    d = d[["market_ticker", "time", "event", "result", "settlement_value", "detail"]].sort_values(["market_ticker", "time"]).reset_index(drop=True)
    d.to_parquet(out, index=False)
    print(f"lifecycle: {len(d):,} status events for {d.market_ticker.nunique():,} FX contracts from {len(src)} daily files; "
          f"events: {d.event.value_counts().to_dict()}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--events", default="", help="comma list of event tickers; default all")
    ap.add_argument("--rebuild", action="store_true", help="rebuild events that already have a quotes file")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--verify", type=int, default=0, help="compare this many random minute rows with a full replay, build nothing")
    a = ap.parse_args()
    if a.verify:
        raise SystemExit(1 if verify(a.verify) else 0)
    DER.mkdir(parents=True, exist_ok=True)
    c = contracts()
    by_ticker = dict(zip(c.market_ticker, zip(c.event_ticker, c.series)))
    groups = defaultdict(list)
    for f in RAW.rglob("*.parquet"):
        ev = by_ticker.get(f.stem)
        if ev:
            groups[ev].append((f.stem, str(f)))
    only = {e for e in a.events.split(",") if e}
    old = pd.read_parquet(DER / "files.parquet") if (DER / "files.parquet").exists() and not a.rebuild else None
    built = {} if old is None else old.groupby("event_ticker").size().to_dict()
    jobs = []
    for (event, series), files in sorted(groups.items()):
        if only and event not in only:
            continue
        done = (DER / "quotes_1m" / series / f"{event}.parquet").exists() and built.get(event) == len(files)
        if a.rebuild or not done:                              # new raw files for an event rebuild that event
            jobs.append((event, series, sorted(files)))
    print(f"contracts {len(c)}, events with raw files {len(groups)}, raw files {sum(len(v) for v in groups.values())}, events to build {len(jobs)}", flush=True)
    stats = []
    if jobs:
        with ProcessPoolExecutor(a.workers) as pool:
            for k, s in enumerate(pool.map(one_event, jobs, chunksize=2), 1):
                stats += s
                if k % 100 == 0:
                    print(f"  {k} of {len(jobs)} events", flush=True)
    new = pd.DataFrame(stats)
    if old is not None and len(new):
        old = old[~old.event_ticker.isin(set(new.event_ticker))]
    files = new if old is None else pd.concat([old, new], ignore_index=True)
    if len(files):
        files = files.sort_values(["series", "event_ticker", "market_ticker", "date"]).reset_index(drop=True)
        files.to_parquet(DER / "files.parquet", index=False)
        days = files.groupby("market_ticker").agg(days_recorded=("date", "nunique"), book_changes=("changes", "sum")).reset_index()
        c = c.merge(days, on="market_ticker", how="left").fillna({"days_recorded": 0, "book_changes": 0})
    outcomes = OUT.parent / "kalshi" / "outcomes.parquet"
    if outcomes.exists():
        o = pd.read_parquet(outcomes, columns=["market_ticker", "result", "settle_value", "strike_type", "floor_strike", "cap_strike", "volume", "settled_at"])
        c = c.merge(o.drop_duplicates("market_ticker"), on="market_ticker", how="left")
    c.to_parquet(DER / "contracts.parquet", index=False)
    lifecycle(a.rebuild and not only)
    if len(files):
        eod = files.end_of_day_match.dropna().astype(bool)
        print(f"files {len(files)}: unreadable {int((~files.readable).sum())}, not starting with a snapshot {int((files.readable & ~files.starts_with_snapshot).sum())}, "
              f"with crossed minutes {int((files.crossed_rows > 0).sum())}, with a level below zero {int((files.negative_levels > 0).sum())}, "
              f"end-of-day book reproduced {int(eod.sum())} of {len(eod)}", flush=True)
        print(f"raw {files.bytes.sum() / 1e9:.2f} GB, {int(files.rows.sum()):,} rows, {int(files.minutes.sum()):,} minute rows", flush=True)


if __name__ == "__main__":
    main()
