# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "matplotlib>=3.9"]
# ///
"""PROTOTYPE (ticket #9). Draw the three figures in docs/prototypes/case-file-regimes/.

Run load.py first. Figures are aggregates only; no case rows leave data/.
"""
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/prototypes/case-file-regimes"
RAW = ROOT / "data/raw"
OUT = ROOT / "docs/prototypes/case-file-regimes"
OUT.mkdir(parents=True, exist_ok=True)

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, BAND = "#191919", "#666666", "#e6e6e6", "#f2f2f2"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK2, "xtick.color": INK2,
    "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
})

con = duckdb.connect()
con.execute(f"create view L as select *, semana::int wk, ano::int yr from '{D}/release_2026-10-22.parquet'")

# Figure 1: share of rows that are probable, by year, with the 2009-2014 closure regime.
rows = con.execute("select yr, 100*avg((tipo_dx='P')::int) from L group by 1 order by 1").fetchall()
fig, ax = plt.subplots(figsize=(8, 3.4))
ax.axvspan(2008.5, 2014.5, color=BAND, zorder=0)
ax.text(2011.5, 92, "2009-2014: probables\nresolved at closure", ha="center", va="top", color=INK2, fontsize=9)
ax.axvspan(2019.5, 2020.5, color=BAND, zorder=0)
ax.text(2020, 60, "COVID-19", ha="center", color=INK2, fontsize=9)
ax.bar([r[0] for r in rows], [r[1] for r in rows], width=0.6, color=BLUE)
ax.set_ylim(0, 100)
ax.set_ylabel("% of rows")
ax.set_xticks(range(2000, 2026, 2))
ax.set_title("Probable cases as a share of the closed national file, by onset year", loc="left", color=INK, fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "p-share-by-year.png", dpi=150)

# Figure 2: 2023 by onset week, CDC snapshot at SE19 vs closed file (C+P).
snap = dict(con.execute(f"""select Semana::int, sum(DIS::int) from read_csv('{RAW}/mills-peru-dengue-province/2010_2021_cases_full_data.csv',
  header=true, all_varchar=true) where Ano='2023' group by 1""").fetchall())
fin = dict(con.execute("select wk, count(*) from L where yr=2023 and wk<=19 group by 1").fetchall())
wks = sorted(snap)
fig, ax = plt.subplots(figsize=(8, 3.4))
ax.plot(wks, [snap[w] / 1000 for w in wks], color=ORANGE, lw=2, marker="o", ms=4, label="Snapshot at 2023-SE19")
ax.plot(wks, [fin[w] / 1000 for w in wks], color=BLUE, lw=2, marker="o", ms=4, label="Closed file (2026-10-22)")
ax.text(18.8, fin[19] / 1000, "Closed file", ha="right", va="center", color=INK2, fontsize=9)
ax.text(18.8, snap[19] / 1000 - 0.6, "Snapshot", ha="right", va="center", color=INK2, fontsize=9)
ax.set_xticks(range(1, 20, 2))
ax.set_xlabel("Onset epi-week, 2023")
ax.set_ylabel("Cases (thousands), C+P")
ax.legend(frameon=False, loc="upper left")
ax.set_title("2023 cases by onset week: what CDC showed at SE19 vs the closed file", loc="left", color=INK, fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "snapshot-2023-vs-closed.png", dpi=150)

# Figure 3: 2020 weekly national share of probable rows.
rows = con.execute("select wk, 100*avg((tipo_dx='P')::int) from L where yr=2020 group by 1 order by 1").fetchall()
fig, ax = plt.subplots(figsize=(8, 3.2))
ax.axvspan(11.5, 26.5, color=BAND, zorder=0)
ax.text(19, 52, "National quarantine\n16 Mar to 30 Jun 2020", ha="center", va="center", color=INK2, fontsize=9)
ax.plot([r[0] for r in rows], [r[1] for r in rows], color=BLUE, lw=2)
ax.set_ylim(0, 60)
ax.set_xlim(1, 53)
ax.set_xlabel("Onset epi-week, 2020")
ax.set_ylabel("% probable")
ax.set_title("2020: share of national cases left probable, by onset week", loc="left", color=INK, fontsize=11)
fig.tight_layout()
fig.savefig(OUT / "covid-2020-p-share.png", dpi=150)
print("wrote", sorted(p.name for p in OUT.glob("*.png")))
