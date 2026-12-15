"""An immutable, aggregated checkpoint. It contains no line lists or raw weather files."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import netCDF4
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel.github import PANEL_REPO
from dengue_panel.manifest import check, json_bytes

from .archive import SEED_MONTHS, SEED_TAG, WEIGHTS, VerifiedAssets
from .climate import grid, project
from .history import FILES, PILOT, closed_history, official_totals
from .retrospective import DELAY, PROJECTIONS, REFERENCES, REVIEW, approved, calendar, cell
from .weather import sha, validate_month

TAG = "pilot-checkpoint-2026-12"
CHECKPOINT_SHA = "6794caec9690cc09ecd0dd9ec37c3ab6e8010c051c9e522fee786cc51a2fdb91"


def prepare(archive, folder: Path, roster):
    """Operator runs this only after the archived input checks and coverage review pass."""
    check(approved() and len(roster) == 116, "Missing closed coverage or pilot roster")
    folder.mkdir(exist_ok=True, parents=True)
    counts, totals = closed_history(archive, roster)
    cells = [
        (u, y, w, cell(counts, roster, (u, y, w))) for y, w in calendar() for u in sorted(roster)
    ]
    schema = pa.schema(
        {
            "ubigeo": pa.string(),
            "epi_year": pa.int16(),
            "epi_week": pa.int8(),
            "cases_total": pa.int32(),
        }
    )
    table = pa.Table.from_arrays(list(zip(*cells, strict=True)), schema=schema)
    pq.write_table(table, folder / "closed.parquet", compression="zstd")
    files = ["closed.parquet"]
    for tag, name, h in (
        (REFERENCES, "projection_editions.parquet", PROJECTIONS),
        (REFERENCES, "piura_delay.parquet", DELAY),
        (SEED_TAG, "weights_era5_land_full.parquet", WEIGHTS),
    ):
        source = archive.get(tag, name, h)
        shutil.copyfile(source, folder / name)
        files.append(name)
    weights = grid(folder / "weights_era5_land_full.parquet", roster)
    for month, source_hash in SEED_MONTHS.items():
        raw = archive.get(
            SEED_TAG, "era5land_hourly_" + month.replace("-", "_") + ".nc", source_hash
        )
        validate_month(raw, month, 31)
        with netCDF4.Dataset(raw) as ds:
            path = folder / f"{month}.npy"
            np.save(path, project(ds, weights), allow_pickle=False)
            files.append(path.name)
    evidence = {
        "files": {name: sha(folder / name) for name in files},
        "review": sha(REVIEW),
        "weather_inputs": SEED_MONTHS,
        "roster": sorted(roster),
        "national": {str(y): totals[y, "00"] for y in range(2022, 2026)},
        "closed_inputs": [r[-1] for r in FILES],
    }
    (folder / "checkpoint.json").write_bytes(json_bytes(evidence))
    return sha(folder / "checkpoint.json")


class Checkpoint:
    def __init__(self, root, api):
        check(api.repo == PANEL_REPO and approved(), "No reviewed pilot checkpoint")
        assets = VerifiedAssets(root, api)
        self.info = json.loads(assets.get(TAG, "checkpoint.json", CHECKPOINT_SHA).read_bytes())
        check(
            self.info["review"] == sha(REVIEW)
            and self.info["weather_inputs"] == SEED_MONTHS
            and self.info["closed_inputs"] == [r[-1] for r in FILES],
            "Stale checkpoint",
        )
        self.paths = {k: assets.get(TAG, k, v) for k, v in self.info["files"].items()}
        self.weights = self.paths["weights_era5_land_full.parquet"]
        self.editions = self.paths["projection_editions.parquet"]
        self.delay = self.paths["piura_delay.parquet"]
        check(
            (sha(self.weights), sha(self.editions), sha(self.delay))
            == (WEIGHTS, PROJECTIONS, DELAY),
            "Checkpoint input mismatch",
        )

    def hourly(self, month, weights):
        check(list(weights) == self.info["roster"], "Wrong projected weather order")
        values = np.load(self.paths[f"{month}.npy"], allow_pickle=False)
        check(
            values.shape == (31 * 24, 116, 3) and np.isfinite(values).all(),
            "Invalid hourly aggregates",
        )
        return values

    def reviewed(self, roster):
        check(sorted(roster) == self.info["roster"], "Roster changed, review the baseline")
        expected = official_totals()
        totals = {(int(y), "00"): v for y, v in self.info["national"].items()}
        values = {}
        for u, y, w, v in zip(
            *[col.to_pylist() for col in pq.read_table(self.paths["closed.parquet"]).columns],
            strict=True,
        ):
            check(v >= 0 and u in roster, "Invalid cell in approved history")
            values[u, y, w] = v
            totals[y, u[:2]] = totals.get((y, u[:2]), 0) + v
        check(
            set(values) == {(u, y, w) for y, w in calendar() for u in roster}, "Missing closed cell"
        )
        for year in range(2022, 2026):
            for dep in (*PILOT, "00"):
                delta = int(year == 2025 and dep == "00")
                check(
                    totals[year, dep] == expected[year, dep][1] + delta, "Unexpected closed total"
                )
        return values, totals
