# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "matplotlib>=3.8", "numpy>=1.26"]
# ///
"""PROTOTYPE (ticket #12). Write the PNGs in docs/prototypes/piura-reporting-delay/.

Reads data/prototypes/piura-reporting-delay/piura.parquet (from load.py).
"""
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
D = ROOT / "data/prototypes/piura-reporting-delay"
OUT = ROOT / "docs/prototypes/piura-reporting-delay"
OUT.mkdir(parents=True, exist_ok=True)

SERIES = {2023: "#257de0", 2024: "#f47230", 2025: "#00b894", 2026: "#f2a600"}
TEXT, TEXT2, GRID, BAR = "#191919", "#666666", "#e6e6e6", "#b3b3b3"
plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
})

con = duckdb.connect()
con.execute(f"""create view P as select *, TIPO_DX in ('C','P') final, substr(E_SALUD, 7, 1) subsector
  from '{D}/piura.parquet' where DIAGNOSTIC like 'A97%' and UBIGEO like '20%'
  and (onset_year < 2026 or onset <= DATE '2026-04-25')""")
K = list(range(9))


def curve(col: str, where: str = "true", extra_days: int = 6) -> dict:
    rows = con.execute(f"""
      with k as (select range k from range(0, 9))
      select onset_year, k, avg(({col} <= onset_week_start + ({extra_days} + 7 * k)::int)::int)
      from P, k where final and {where} group by all order by all""").fetchall()
    out: dict = {}
    for y, k, v in rows:
        out.setdefault(y, []).append(100 * v)
    return out


# 1. Completeness by lag ------------------------------------------------------------
fig, axes = plt.subplots(1, 2, figsize=(10, 4.2), sharey=True)
for ax, col, title in [
    (axes[0], "notified", "Notified (FECHA_NOT)"),
    (axes[1], "entered", "Entered in the system (FECHA_ING)"),
]:
    data = curve(col)
    # Direct labels at the line ends, nudged apart so close lines don't collide.
    ends = sorted(((vals[-1], y) for y, vals in data.items()), reverse=True)
    placed = []
    for v, y in ends:
        pos = v if not placed else min(v, placed[-1] - 4.5)
        placed.append(pos)
        ax.annotate(str(y), (K[-1], v), xytext=(K[-1] + 0.35, pos), textcoords="data",
                    va="center", color=TEXT, fontsize=9)
    for y, vals in data.items():
        ax.plot(K, vals, color=SERIES[y], lw=2, marker="o", ms=4, label=str(y))
    ax.set_title(title, loc="left", color=TEXT, fontsize=11)
    ax.set_xticks(K)
    ax.set_xlabel("Weeks after the onset week ends (k)")
    ax.set_ylim(0, 102)
axes[0].set_ylabel("% of the closed C+P count")
axes[1].legend(frameon=False, loc="lower right", bbox_to_anchor=(1.0, 0.02))
fig.suptitle("Piura: share of each onset week's dengue cases known k weeks later", x=0.01, ha="left",
             color=TEXT, fontsize=12)
fig.text(0.01, 0.005, "Cut at the Saturday ending epi-week w+k. 2026 onsets to SE 16. "
         "Source: DIRESA Piura vector-borne file, cut 2026-07-01.", color=TEXT2, fontsize=8)
fig.tight_layout(rect=(0, 0.03, 0.97, 1))
fig.savefig(OUT / "completeness-by-lag.png", dpi=150)
plt.close(fig)

# 2. Weekly series and k=1 completeness, 2023 and 2024 -------------------------------
rows = con.execute("""
  select onset_year, onset_week, count(*) filter (where final) n,
    avg((entered <= onset_week_start + 13)::int) filter (where final) c1,
    avg((notified <= onset_week_start + 13)::int) filter (where final) n1
  from P where onset_year in (2023, 2024) group by all order by all""").fetchall()
fig, axes = plt.subplots(2, 2, figsize=(11, 5.6), sharex=True, gridspec_kw={"height_ratios": [1.3, 1]})
for j, yr in enumerate((2023, 2024)):
    r = [x for x in rows if x[0] == yr]
    w = np.array([x[1] for x in r])
    axes[0, j].bar(w, [x[2] for x in r], width=0.8, color=BAR)
    axes[0, j].set_title(f"{yr}: closed C+P cases by onset week", loc="left", color=TEXT, fontsize=11)
    axes[1, j].plot(w, [100 * x[4] for x in r], color=SERIES[2024], lw=2, label="notified")
    axes[1, j].plot(w, [100 * x[3] for x in r], color=SERIES[2023], lw=2, label="entered")
    axes[1, j].set_ylim(0, 102)
    axes[1, j].set_title("% known one week after the onset week ends (k = 1)", loc="left",
                         color=TEXT, fontsize=10)
    axes[1, j].set_xlabel("Onset epi-week")
axes[1, 0].legend(frameon=False, loc="lower left")
fig.text(0.01, 0.005, "Source: DIRESA Piura vector-borne file. Entries slowed at the 2023 peak (onset weeks 19 to 24) "
         "in MINSA and EsSalud facilities alike.", color=TEXT2, fontsize=8)
fig.tight_layout(rect=(0, 0.03, 1, 1))
fig.savefig(OUT / "season-and-k1.png", dpi=150)
plt.close(fig)

# 3. Entries by facility subsector, 2023 to 2025 pooled ------------------------------
fig, ax = plt.subplots(figsize=(6, 4))
labels = {"A": "MINSA / regional (A)", "C": "EsSalud (C)"}
for s, color in (("A", SERIES[2023]), ("C", SERIES[2024])):
    v = con.execute(f"""
      with k as (select range k from range(0, 9))
      select k, 100 * avg((entered <= onset_week_start + (6 + 7 * k)::int)::int)
      from P, k where final and onset_year between 2023 and 2025 and subsector = '{s}' group by k order by k""").fetchall()
    ax.plot(K, [x[1] for x in v], color=color, lw=2, marker="o", ms=4, label=labels[s])
    ax.annotate(labels[s], (K[-1], v[-1][1]), xytext=(6, 0), textcoords="offset points", va="center",
                color=TEXT, fontsize=9)
ax.set_xticks(K)
ax.set_ylim(0, 102)
ax.set_xlabel("Weeks after the onset week ends (k)")
ax.set_ylabel("% of closed C+P entered")
ax.legend(frameon=False, loc="lower right")
ax.set_title("Entries by notifying subsector, 2023 to 2025", loc="left", color=TEXT, fontsize=11)
fig.tight_layout(rect=(0, 0, 0.86, 1))
fig.savefig(OUT / "entries-by-subsector.png", dpi=150)
plt.close(fig)
print("wrote", sorted(p.name for p in OUT.glob("*.png")))
