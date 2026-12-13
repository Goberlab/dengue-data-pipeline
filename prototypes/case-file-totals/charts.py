# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pyarrow>=17", "matplotlib>=3.9"]
# ///
"""PROTOTYPE (ticket #10). One figure: how far the closed file sits below CDC's
live year-end count, by year, for Perú and each pilot department.

Writes docs/prototypes/case-file-totals/live-vs-closed.png. Set DENGUE_DATA to the
data/ folder if it isn't next to this checkout.
"""
import os
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "docs/prototypes/case-file-totals"
OUT.mkdir(parents=True, exist_ok=True)
DATA = Path(os.environ.get("DENGUE_DATA", ROOT / "data"))
REL = DATA / "prototypes/case-file-regimes/release_2026-10-22.parquet"

PILOT = {"14": "LAMBAYEQUE", "20": "PIURA", "24": "TUMBES"}
geo_case = "case substr(ubigeo,1,2) " + " ".join(f"when '{k}' then '{v}'" for k, v in PILOT.items()) + " end"
rows = duckdb.sql(f"""
with f as (
  select ano::int as year, 'PERU' as geo, count(*) as n from '{REL}' group by 1
  union all
  select ano::int, {geo_case}, count(*) from '{REL}'
  where substr(ubigeo,1,2) in ('14','20','24') group by 1, 2
)
select o.geo, o.year, o.total, f.n, 100.0 * (f.n - o.total) / o.total as pct
from read_csv('{HERE / 'official_totals.csv'}', header=true) o join f using (year, geo)
where o.stage = 'live' order by o.geo, o.year
""").fetchall()

BLUE, INK, INK2, GRID = "#257de0", "#191919", "#666666", "#e6e6e6"
panels = [("PERU", "Perú"), ("PIURA", "Piura"), ("TUMBES", "Tumbes"), ("LAMBAYEQUE", "Lambayeque")]
years = sorted({r[1] for r in rows})

fig, axes = plt.subplots(1, 4, figsize=(13, 3.6), sharey=True)
for ax, (key, title) in zip(axes, panels):
    data = {r[1]: r for r in rows if r[0] == key}
    xs = list(range(len(years)))
    for x, y in zip(xs, years):
        if y not in data:
            ax.text(x, -2, "n/a", ha="center", va="top", fontsize=7, color=INK2)
            continue
        _, _, live, closed, pct = data[y]
        ax.bar(x, pct, width=0.6, color=BLUE, edgecolor="white", linewidth=1)
        ax.text(x, pct - 1.5, (f"{pct:.1f}" if abs(pct) < 1 else f"{pct:.0f}"), ha="center", va="top", fontsize=7.5, color=INK)
    ax.set_xticks(xs, [str(y) for y in years], fontsize=7.5, color=INK2, rotation=45)
    ax.axhline(0, color=INK2, linewidth=0.8)
    ax.set_title(title, fontsize=10, color=INK, loc="left")
    ax.set_ylim(-75, 3)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="y", colors=INK2, labelsize=7.5, length=0)
    ax.tick_params(axis="x", length=0)
axes[0].set_ylabel("Closed file vs live year-end count (%)", fontsize=8, color=INK2)
fig.suptitle("The closed case file is always below CDC's year-end count", x=0.01, ha="left",
             fontsize=11, color=INK)
fig.text(0.01, -0.02, "Live = current-year column of CDC's last bulletin or sala of that year. "
         "Closed = row count of datosabiertos release 2026-10-22. Department = ubigeo prefix.",
         fontsize=7, color=INK2)
fig.text(0.01, -0.055, "Live pilot figures for 2011, 2024 and 2025 come from bulletin tables by health "
         "directorate (DIRESA); the other live pilot figures are by department.", fontsize=7, color=INK2)
fig.tight_layout()
fig.savefig(OUT / "live-vs-closed.png", dpi=150, bbox_inches="tight", facecolor="white")
print("wrote", OUT / "live-vs-closed.png")
