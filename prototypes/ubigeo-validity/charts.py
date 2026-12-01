# /// script
# requires-python = ">=3.11"
# dependencies = ["pandas>=2.2", "pyarrow>=17", "matplotlib>=3.9"]
# ///
"""PROTOTYPE (ticket #11). One chart: where the Piura family's cases sit by
year (Piura rows by locality code status, Veintiseis de Octubre). A locality
code never named anywhere in the extract is a lead for a moved locality, not
proof; rows with no 10-digit locality code can't be tested and are shown apart.
Writes docs/prototypes/ubigeo-validity/piura-split.png."""
import os
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DENGUE_DATA", HERE.parents[1] / "data"))
OUT = HERE.parents[1] / "docs/prototypes/ubigeo-validity"
c = pd.read_parquet(DATA / "prototypes/ubigeo-validity/cases.parquet")
c = c[c.ubigeo.isin(["200101", "200115"]) & c.ano.between(2007, 2025)]
allc = pd.read_parquet(DATA / "prototypes/ubigeo-validity/cases.parquet", columns=["localcod", "localidad"])
allc = allc[allc.localcod.str.fullmatch(r"\d{10}")]
named = (~allc.localidad.isin(["NULL", ""])).groupby(allc.localcod).any()
coded = c.localcod.str.fullmatch(r"\d{10}")
never = c.localcod.map(named).eq(False)
c = c.assign(series=["Veintiséis de Octubre (200115)" if u == "200115" else
                     "Piura (200101), no locality code (untestable)" if not k else
                     "Piura (200101), locality code never named in extract" if n else
                     "Piura (200101), named locality" for u, k, n in zip(c.ubigeo, coded, never)])
order = ["Piura (200101), named locality", "Piura (200101), no locality code (untestable)",
         "Piura (200101), locality code never named in extract", "Veintiséis de Octubre (200115)"]
colors = ["#257de0", "#c4c4c4", "#f47230", "#00b894"]
t = c.groupby(["ano", "series"]).size().unstack(fill_value=0).reindex(columns=order, fill_value=0)
share = t.div(t.sum(axis=1), axis=0)

fig, ax = plt.subplots(figsize=(10, 4.8), dpi=150)
bottom = pd.Series(0.0, index=share.index)
for s, col in zip(order, colors):
    ax.bar(share.index, share[s], bottom=bottom, color=col, width=0.72, edgecolor="white", linewidth=2, label=s)
    bottom += share[s]
for y, n in t.sum(axis=1).items():
    ax.text(y, 1.02, f"{n:,}", ha="center", va="bottom", fontsize=7, color="#555555")
ax.axvline(2012.5, color="#888888", lw=1, ls="--")
ax.text(2012.45, 1.12, "Ley 29991 creates\n200115 (Feb 2013)", ha="right", va="bottom", fontsize=8, color="#444444")
ax.axvline(2015.5, color="#888888", lw=1, ls=":")
ax.text(2015.55, 1.12, "first 200115\nonset (2016 SE 5)", ha="left", va="bottom", fontsize=8, color="#444444")
ax.set_ylim(0, 1.3)
ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=8, color="#555555")
ax.set_xticks(share.index)
ax.set_xticklabels(share.index, fontsize=8, color="#555555", rotation=0)
for sp in ["top", "right", "left"]:
    ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#bbbbbb")
ax.tick_params(length=0)
ax.set_title("Piura district family: share of case-file rows by code and locality, 2007 to 2025 "
             "(total rows above each bar)", fontsize=10, loc="left", color="#222222")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=2, frameon=False, fontsize=8)
fig.tight_layout()
fig.savefig(OUT / "piura-split.png")
print(t.to_string())
