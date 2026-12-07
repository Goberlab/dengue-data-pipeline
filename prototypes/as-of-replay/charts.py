# /// script
# requires-python = ">=3.12"
# dependencies = ["matplotlib==3.11.2"]
# ///
"""Plot deduplicated district outbreak starts evaluable at all four horizons."""
import json
from pathlib import Path

import matplotlib.pyplot as plt

root = Path(__file__).resolve().parents[2]
path = root / "data/prototypes/as-of-replay/findings.json"
events = json.loads(path.read_text())["events"]
years = [int(y) for y in events]
counts = [events[str(y)]["k1_all_horizons"] for y in years]
fig, ax = plt.subplots(figsize=(8, 3.3), layout="constrained")
bars = ax.bar(years, counts, color=["#146658" if y in (2017, 2023) else "#657b89" for y in years])
ax.bar_label(bars, padding=3, fontsize=9)
ax.set(xticks=years, ylim=(0, 145), xlabel="Epi-year of first onset week", ylabel="District outbreak starts")
ax.set_title("Evaluable outbreak starts in the pilot", loc="left")
ax.spines[["top", "right"]].set_visible(False)
out = root / "docs/prototypes/as-of-replay/outbreak-starts.png"
out.parent.mkdir(exist_ok=True)
fig.savefig(out, dpi=145)
