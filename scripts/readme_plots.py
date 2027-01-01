"""Draws the README charts from results/perf_*.csv in the style of LSEG Workspace's dark charts. Needs matplotlib.

    python scripts/readme_plots.py [pnl] [monte] [coin] [weeks]

No exchange or vendor data is read: run scripts/readme_stats.py first to build the results files.
Colours and layout follow LSEG's public Element Framework chart examples. Figtree (open licence, assets/fonts)
stands in for LSEG's own typeface, which is licensed for LSEG products only."""
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, matplotlib.dates as md
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap, to_rgba
from matplotlib.offsetbox import AnchoredOffsetbox, HPacker, TextArea, VPacker
R = Path(__file__).resolve().parent.parent; RES, IMG = R / "results", R / "docs" / "img"
for f in (R / "assets" / "fonts").glob("*.ttf"): fm.fontManager.addfont(f)
FRAME, PANEL, GRID, EDGE, TXT, DIM, WHITE = "#0d0d0d", "#1a1a1a", "#292929", "#404040", "#cccccc", "#999999", "#ffffff"
BLUE, ORANGE, GREEN, AMBER, RED = "#6678ff", "#ff5000", "#00c389", "#ffc800", "#f5475b"
plt.rcParams.update({"font.family": "Figtree", "font.size": 11, "text.color": TXT, "figure.facecolor": FRAME, "savefig.facecolor": FRAME, "axes.facecolor": PANEL, "axes.edgecolor": EDGE, "axes.linewidth": .8, "axes.grid": True, "grid.color": GRID, "grid.linewidth": .8, "axes.axisbelow": True, "xtick.color": DIM, "ytick.color": DIM, "xtick.labelcolor": TXT, "ytick.labelcolor": TXT, "xtick.major.size": 0, "ytick.major.size": 4, "ytick.major.width": .8, "lines.linewidth": 1.5, "lines.solid_joinstyle": "round", "savefig.dpi": 200, "axes.unicode_minus": False})
usd = lambda v: f"{'-' if v < 0 else ''}${abs(v):,.0f}"
sgn = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.0f}"
kay = lambda v: f"{'-' if v < 0 else ''}{abs(v) / 1e3:g}K" if v else "0"
def sheet(h, title, sub, **k):
    """Dark frame with a header strip, like a Workspace chart window."""
    f = plt.figure(figsize=(11, h)); f.text(.018, 1 - .26 / h, title, color=WHITE, fontsize=13.5, weight=600, va="center"); f.text(.018, 1 - .55 / h, sub, color=DIM, fontsize=10.5, va="center"); return f, 1 - .82 / h
def right(a, fmt):
    a.yaxis.tick_right(); a.yaxis.set_label_position("right"); a.yaxis.set_major_formatter(lambda v, _: fmt(v)); [a.spines[s].set_visible(False) for s in ("left", "top")]; a.margins(x=0)
def tag(a, y, text, col, ink=WHITE, dotted=True, dy=0):
    """Last-value label on the right axis, with the dotted line that LSEG charts run across the panel."""
    if dotted: a.axhline(y, color=col, lw=.9, ls=(0, (1.5, 2)), zorder=2)
    a.annotate(text, (1, y), xycoords=("axes fraction", "data"), xytext=(5, dy), textcoords="offset points", va="center", ha="left", color=ink, fontsize=10.5, weight=600, zorder=9, annotation_clip=False, bbox=dict(boxstyle="square,pad=.32", fc=col, ec="none"))
def legend(a, rows, loc="upper left"):
    """Name : value pairs, value in the series colour."""
    z = [HPacker(children=[TextArea(n + "  ", textprops=dict(color=TXT if v else WHITE, fontsize=10.5 if v else 11.5, weight=400 if v else 600)), TextArea(v, textprops=dict(color=c, fontsize=10.5, weight=600))], pad=0, sep=0) for n, v, c in rows]; o = AnchoredOffsetbox(loc, child=VPacker(children=z, pad=0, sep=4), frameon=True, pad=.45, borderpad=.5, prop=dict(size=10.5)); o.patch.set(fc=PANEL, ec="none", alpha=.86, boxstyle="square,pad=0"); o.set_zorder(8); a.add_artist(o)
def fade(a, x, y, col, base, top=.42):
    """Gradient under a line, strongest at the top of the panel."""
    lo, hi = a.get_ylim(); xn = md.date2num(x) if np.issubdtype(np.asarray(x).dtype, np.datetime64) else np.asarray(x, float); c = LinearSegmentedColormap.from_list("g", [to_rgba(col, 0.), to_rgba(col, top)]); im = a.imshow(np.linspace(0, 1, 256)[:, None], extent=[xn[0], xn[-1], base, max(y.max(), base + 1e-9)], origin="lower", aspect="auto", cmap=c, zorder=1.5); p = a.fill_between(xn, y, base, color="none", lw=0); im.set_clip_path(p.get_paths()[0], a.transData); a.set_ylim(lo, hi)
def save(f, n): IMG.mkdir(parents=True, exist_ok=True); f.savefig(IMG / n); plt.close(f); print(n)
J = lambda: json.loads((RES / "perf_stats.json").read_text())

def pnl():
    d = pd.read_csv(RES / "perf_days.csv", parse_dates=["date"]); S = J(); o = (d.period == "oos").to_numpy(); j = int(np.flatnonzero(o)[0])
    # the curve starts at zero the day before the first settlement; the two periods meet on 1 November, the first day of the out-of-sample period
    cut = np.datetime64("2026-11-01"); x = np.r_[d.date.to_numpy()[:1] - np.timedelta64(1, "D"), d.date.to_numpy()[:j], cut, d.date.to_numpy()[j:]].astype("datetime64[ns]")
    eq = np.r_[0., d.cumulative.to_numpy()[:j], d.cumulative.to_numpy()[j - 1], d.cumulative.to_numpy()[j:]]; dd = eq - np.maximum.accumulate(eq); j += 1
    h = 6.6; f, top = sheet(h, "Kalshi FX scanner, cumulative profit of the replay", "Flat stake: up to \\$20 per contract and side, no starting bankroll, profit not reinvested. By settlement day, after fees."); g = f.add_gridspec(2, 1, height_ratios=[3.1, 1], hspace=.05, left=.018, right=.925, top=top, bottom=.062); a = f.add_subplot(g[0]); b = f.add_subplot(g[1], sharex=a)
    a.set_ylim(-600, 12400); b.set_ylim(-330, 26)
    for ax, y, base in ((a, eq, -600), (b, dd, None)):
        for s, col in ((slice(0, j + 1), BLUE), (slice(j, None), ORANGE)):
            ax.plot(x[s], y[s], color=col, zorder=4)
            if base is not None: fade(ax, x[s], y[s], col, base)
            else: ax.fill_between(x[s], y[s], 0, color=col, alpha=.22, lw=0)
        ax.axvline(x[j], color=WHITE, lw=.9, zorder=5)
    right(a, usd); right(b, usd); a.set_yticks(range(0, 12001, 2000)); b.set_yticks([0, -100, -200, -300]); a.set_xlim(x[0], x[-1] + np.timedelta64(2, "D")); plt.setp(a.get_xticklabels(), visible=False); a.spines["bottom"].set_visible(False)
    a.annotate("Backtest", (x[j], 12130), xytext=(-9, 0), textcoords="offset points", ha="right", va="top", color=WHITE, weight=600); a.annotate("Out-of-sample", (x[j], 12130), xytext=(9, 0), textcoords="offset points", ha="left", va="top", color=WHITE, weight=600)
    B, O = S["backtest"], S["oos"]; legend(a, [("Backtest", f"{sgn(B['profit'])}   {100*B['per_dollar']:+.1f}% on dollars paid", BLUE), ("Out-of-sample", f"{sgn(O['profit'])}   {100*O['per_dollar']:+.1f}% on dollars paid", ORANGE), ("Most money at work at one time", f"{usd(B['capital']['peak_at_work'])} and {usd(O['capital']['peak_at_work'])}".replace("$", "\\$"), WHITE)]); tag(a, eq[-1], usd(eq[-1]), ORANGE)
    [t.set_visible(False) for t, y in zip(a.get_yticklabels(), a.get_yticks()) if abs(y - eq[-1]) < 700]
    b.text(.009, .1, "Drawdown", transform=b.transAxes, color=TXT, fontsize=10.5, zorder=8); tk = pd.to_datetime(["2026-09-15", "2026-10-01", "2026-10-15", "2026-11-01", "2026-11-15", "2026-12-01", "2026-12-15"]); b.set_xticks(tk, [f"{d.day} {d:%b}" for d in tk]); save(f, "pnl_curve.png")

def monte():
    S = J(); h = 7.4; f, top = sheet(h, "Kalshi FX scanner, Monte Carlo of replay profit", "10,000 runs per period at the flat \\$20 stake, no starting bankroll. A run redraws the period's settlement days at random."); g = f.add_gridspec(2, 1, hspace=.13, left=.018, right=.915, top=top, bottom=.058)
    for k, (key, n, col, lim, ticks) in enumerate((("backtest", "Backtest edge", BLUE, (-3200, 19800), range(0, 15001, 5000)), ("oos", "Out-of-sample edge", ORANGE, (-1050, 6500), range(0, 6001, 2000)))):
        d = pd.read_csv(RES / f"perf_mc_{key}.csv"); a = f.add_subplot(g[k]); x = d.day; n_ = int(x.iloc[-1]); [a.plot(x, d[f"run{i}"], color=WHITE, lw=.5, alpha=.16, zorder=2.5) for i in range(1, 41)]
        a.fill_between(x, d.p5, d.p95, color=col, alpha=.16, lw=0, zorder=2); a.fill_between(x, d.p25, d.p75, color=col, alpha=.30, lw=0, zorder=2.2); a.axhline(0, color=DIM, lw=.9, zorder=3); a.plot(x, d["mean"], color=GREEN, zorder=5); a.plot(x, d.p50, color=WHITE, lw=2, zorder=6)
        right(a, kay); a.set_ylim(*lim); a.set_yticks(ticks); a.set_xlim(0, n_ * 1.0092); a.set_xticks([0, 10, 20, 30, n_], ["Start", "10 settlement days", "20", "30", f"{n_} days"]); a.get_xticklabels()[0].set_ha("left"); a.get_xticklabels()[-1].set_ha("right")
        e = d.iloc[-1]; z = S[key]["monte_carlo"]; gap = (lim[1] - lim[0]) * .095; sep = abs(e["mean"] - e.p50) / (lim[1] - lim[0]); dy = 11.5 if sep < .03 else 5.5 if sep < .095 else 0; tag(a, e["mean"], usd(e["mean"]), GREEN, FRAME, dy=dy); tag(a, e.p50, usd(e.p50), WHITE, FRAME, dy=-dy)
        a.annotate("95th percentile " + usd(e.p95), (x.iloc[-1], e.p95), xytext=(-7, 7), textcoords="offset points", ha="right", va="bottom", color=TXT, fontsize=9.5, zorder=7, bbox=dict(boxstyle="square,pad=.15", fc=PANEL, ec="none", alpha=.8)); a.annotate("5th percentile " + usd(e.p5), (x.iloc[-1], e.p5), xytext=(-7, -8), textcoords="offset points", ha="right", va="top", color=TXT, fontsize=9.5, zorder=7, bbox=dict(boxstyle="square,pad=.15", fc=PANEL, ec="none", alpha=.8))
        ahead = "every run" if z["ahead"] >= .99995 else f"{100*z['ahead']:.1f}%"
        legend(a, [(n, "", WHITE), ("Median run", usd(e.p50), WHITE), ("Average run", usd(e["mean"]), GREEN), ("Runs ending in profit", ahead, col), ("Bands", "middle 50% and 90% of runs", col)])
        [t.set_visible(False) for t, y in zip(a.get_yticklabels(), a.get_yticks()) if min(abs(y - e["mean"]), abs(y - e.p50)) < gap * .8]
    save(f, "monte_carlo.png")

def coin():
    S = J(); h = 4.5; f, top = sheet(h, "Kalshi FX scanner against 10,000 coin-flip traders", "Profit per dollar paid, after fees. Each coin-flip trader makes the scanner's trades at the same moments but picks Yes or No by the toss of a coin."); g = f.add_gridspec(1, 2, wspace=.02, left=.018, right=.982, top=top, bottom=.082); bins = np.arange(-32.25, 32.3, .5)
    for k, (key, n, col) in enumerate((("backtest", "Backtest", BLUE), ("oos", "Out-of-sample", ORANGE))):
        a = f.add_subplot(g[k]); z = S[key]["coin"]; c = 100 * pd.read_csv(RES / f"perf_coin_{key}.csv").per_dollar; H, E = np.histogram(c, bins); v = 100 * z["scanner"]; fav = 100 * S[key]["favourites"]["per_dollar"]; M = 2620
        a.bar((E[:-1] + E[1:]) / 2, H, width=.4, color=["#5c5c5c" if e < v else col for e in E[:-1]], lw=0, zorder=3); a.set_ylim(0, M); a.set_xlim(-32.5, 32.5); [a.spines[s].set_visible(False) for s in ("left", "top", "right")]; a.set_yticks(range(0, 2401, 600), [""] * 5); a.tick_params(axis="y", length=0); a.set_xticks(range(-30, 31, 10), [f"{t:+d}%" if t else "0" for t in range(-30, 31, 10)])
        a.axvline(v, ymax=.60, color=col, lw=1.5, zorder=5); a.annotate(f"{v:+.1f}%", (v, .60 * M), ha="center", va="bottom", xytext=(0, 4), textcoords="offset points", color=WHITE, fontsize=10.5, weight=600, bbox=dict(boxstyle="square,pad=.32", fc=col, ec="none"), zorder=6)
        a.axvline(fav, ymax=.36, color=AMBER, lw=1.5, zorder=5); a.annotate(f"{fav:+.1f}%", (fav, .36 * M), ha="center", va="bottom", xytext=(0, 4), textcoords="offset points", color=FRAME, fontsize=10.5, weight=600, bbox=dict(boxstyle="square,pad=.32", fc=AMBER, ec="none"), zorder=6)
        beat = f"{100*z['beaten']:.2f}%" if z["beaten"] > .999 else f"{100*z['beaten']:.1f}%"
        legend(a, [(n, "", WHITE), ("Coin flips beaten", beat, col), ("p-value", "< 0.0001" if z["p"] < 1e-4 else f"{z['p']:.4f}", col), ("Average coin flip", f"{100*z['mean']:+.1f}%", TXT), ("Buying the favourites", f"{fav:+.1f}%", AMBER)], loc="upper right" if k == 9 else "upper left")
    save(f, "coin_flip.png")

def weeks():
    w = pd.read_csv(RES / "perf_weeks.csv", parse_dates=["week"]); S = J(); n = len(w); x = np.arange(n); col = np.where(w.period == "oos", ORANGE, BLUE); j = int((w.period == "backtest").sum())
    h = 6.0; f, top = sheet(h, "Kalshi FX scanner, profit and dollars paid by settlement week", "Flat stake of up to \\$20 per contract and side, no starting bankroll, after fees. Each bar is one week of settlements."); g = f.add_gridspec(2, 1, height_ratios=[2.2, 1], hspace=.05, left=.018, right=.925, top=top, bottom=.07); a = f.add_subplot(g[0]); b = f.add_subplot(g[1], sharex=a)
    a.bar(x, w.profit, width=.62, color=col, lw=0, zorder=3); a.axhline(0, color=DIM, lw=.9, zorder=4); b.bar(x, w.dollars, width=.62, color=col, alpha=.55, lw=0, zorder=3)
    for ax in (a, b): ax.axvline(j - .5, color=WHITE, lw=.9, zorder=5)
    right(a, usd); right(b, kay); a.set_ylim(-420, 3250); a.set_yticks(range(0, 3001, 1000)); b.set_ylim(0, 10800); b.set_yticks([0, 4000, 8000]); a.set_xlim(-.6, n - .4); plt.setp(a.get_xticklabels(), visible=False); a.spines["bottom"].set_visible(False); a.grid(axis="x", visible=False); b.grid(axis="x", visible=False)
    for i, v in enumerate(w.profit): a.annotate(sgn(v), (i, v), xytext=(0, 4 if v >= 0 else -4), textcoords="offset points", ha="center", va="bottom" if v >= 0 else "top", color=TXT, fontsize=9.5, zorder=6)
    a.annotate("Backtest", (j - .5, 3170), xytext=(-9, 0), textcoords="offset points", ha="right", va="top", color=WHITE, weight=600); a.annotate("Out-of-sample", (j - .5, 3170), xytext=(9, 0), textcoords="offset points", ha="left", va="top", color=WHITE, weight=600)
    B, O = S["backtest"], S["oos"]; legend(a, [("Backtest", f"{B['weeks_up']} of {B['weeks']} weeks up   {sgn(B['profit'] / B['weeks'])} a week", BLUE), ("Out-of-sample", f"{O['weeks_up']} of {O['weeks']} weeks up   {sgn(O['profit'] / O['weeks'])} a week", ORANGE)], loc="upper right")
    b.text(.009, .84, "Dollars paid", transform=b.transAxes, color=TXT, fontsize=10.5, zorder=8); b.set_xticks(x, [f"{d.day} {d:%b}" for d in w.week])
    save(f, "weekly.png")
for n in sys.argv[1:] or ["pnl", "monte", "coin", "weeks"]: globals()[n]()
