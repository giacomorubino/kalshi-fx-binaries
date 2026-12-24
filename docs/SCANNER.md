# The automated scanner (December 2026)

Replaces the manual Bloomberg OVML routine. FX only, daily and weekly contracts.

| File | Job |
|---|---|
| `scripts/fx_scan.py` | Prices every open ladder, finds stale orders, sizes them, writes tickets. Never trades. |
| `scripts/fx_trade.py` | You run it. Confirms and sends tickets, polices resting orders. |
| `src/fx_pricer.py` | Digital pricing off the smile, variance clock, Pyth feed hours, Kelly. |
| `src/lseg_feed.py` | LSEG Workspace: spot, forwards, vols, minute and hourly history. |
| `config.json` | Every threshold and cap. Edit and the next run uses it. |
| `data/scans/` | `latest.txt`, `tickets.json`, daily `scan_*.csv`, `trades.csv`. Not committed. |

A Windows scheduled task, "Kalshi FX scan", runs `fx_scan.py --notify` every 15 minutes while FX is open.
It needs the laptop awake and LSEG Workspace logged in.

## How a quote becomes a ticket

1. **Fair value.** Probability from the LSEG vol surface (overnight, 1 week, 2 week), digital priced as the
   slope of call prices so the skew counts. Averages 1.4c from eight Bloomberg OVML screens.
2. **When it really settles.** Kalshi settles on Pyth and uses the last value if Pyth is shut. The scanner
   reads Pyth's feed hours, so a contract observed while the feed is closed is priced to the feed's last
   print (USD/BRL shuts at 17:00 Sao Paulo; most feeds are shut on 25 December and 1 January).
3. **Worst case.** The edge is recomputed under 1-week vol, realised vol, no skew, both ends of the level
   band, and the maker's own curve if the ladder has one, then cut by 2c for pricer error.
4. **Level band, not exclusion.** Wide or old LSEG quotes widen the band instead of dropping the pair.
   A thin book still produces a ticket when the order is wrong at both ends of the band.
5. **Maker curve.** If one small level shift and one vol scale explain all of a ladder's two-sided quotes,
   a maker is pricing it off the settlement feed. Edges must then survive on that curve too, which leaves
   only quotes out of line with the maker: the stale ones. Flat blocks and cliffs fit no curve.
6. **Stale evidence that needs no model.** Locked pairs (Yes low strike + No high strike under $1), a quote
   better than a tightly quoted neighbouring strike, and a quote unchanged for 30+ minutes while spot moved
   at least a quarter of a daily move its way.
7. **Tier.** SIGNAL: positive worst case, and either a modest gap or corroborated. PROBE: looks stale but
   the level or the size of the gap is not fully trusted. Everything else is logged and left alone.
8. **Size.** SIGNAL: quarter Kelly on the worst-case edge. PROBE: fixed small stake. Then capped per ticket,
   per pair and settlement (one bet), per settlement time, by open exposure, and by what the book holds
   at prices that still clear the minimum edge.

## Orders

- Tickets expire after 20 minutes and are re-priced against live LSEG and Kalshi before sending.
- Tickets are sent immediate-or-cancel: nothing can be left resting.
- A deliberate resting bid (`fx_trade.py rest ...`) is post-only, carries an exchange-side expiry
  (default 30 minutes, never inside the last hour before the settlement print), and is refused if it would
  fail the cancel rule at entry.
- Cancel rule for anything resting: inside the cutoff, older than the time limit, or the bid is no longer
  below worst-case value by more than spot can plausibly move before the next 15-minute check.
  `fx_trade.py manage` reports it; `--live`, or `"auto_cancel": true` in config, acts on it.

## Known gaps

- LSEG is not the settlement feed. Pyth's live prices need a paid key. Near settlement a 1-2 pip basis
  decides contracts; the level band and maker-curve check are the defence, not a cure.
- Order sending, exchange-side expiry and cancel have been checked in dry run and against the API
  documentation, not with a live order.
- `fx_scan.py --score` is the only evidence that counts. Read it after a few weeks.
