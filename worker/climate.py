"""Resolve complete ERA5-Land pilot epi-weeks from verified monthly captures."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import netCDF4
import numpy as np
import pyarrow.parquet as pq

from dengue_panel.manifest import check, cutoff

from .archive import SEED_MONTHS, weeks
from .weather import sha, validate_month

SEED_BOUND = datetime.fromisoformat("2026-11-26T05:00:00Z")


def grid(path: Path, roster):
    rows = pq.read_table(path).to_pylist()
    groups = {}
    for row in rows:
        if row["w_pop_reassigned"] > 0:
            groups.setdefault(row["ubigeo"], []).append(
                (row["i"], row["j"], row["w_pop_reassigned"])
            )
    wanted = set(roster)
    check(wanted <= set(groups), "Pilot roster and grid differ")
    result = {}
    for district, group in sorted(groups.items()):
        if district not in wanted:
            continue
        i, j, weights = zip(*group, strict=True)
        check(abs(sum(weights) - 1) < 1e-6, "Invalid district weights")
        result[district] = (list(i), list(j), np.array(weights))
    return result


def project(ds, weights):
    """Compute humidity for each hour and cell before population weighting."""
    t = ds["t2m"][:].astype("float64").filled(np.nan) - 273.15
    d = ds["d2m"][:].astype("float64").filled(np.nan) - 273.15
    rh = np.clip(100 * np.exp(17.625 * d / (243.04 + d) - 17.625 * t / (243.04 + t)), 0, 100)
    rain = ds["tp"][:].astype("float64").filled(np.nan) * 1000
    out = np.empty((len(t), len(weights), 3))
    for k, (i, j, w) in enumerate(weights.values()):
        for col, a in enumerate((t, rh, rain)):
            out[:, k, col] = a[:, i, j] @ w
    check(np.isfinite(out).all(), "Weather missing at a weighted land cell")
    return out


def weekly_values(hours):
    """169 UTC instants from 05:00 Sunday through the following Sunday at 05:00."""
    check(hours.shape[0] == 169, "Incomplete weather week")
    temperatures = hours[:168, :, 0].reshape(7, 24, -1)
    humidity = hours[:168, :, 1]
    rain = hours[:, :, 2]
    # ERA5-Land resets at 00 UTC. Combine each Lima day's two accumulation periods.
    days = rain[19:168:24] - rain[0:168:24] + rain[24::24]
    return {
        "tmean": temperatures.mean(axis=(0, 1)),
        "tmin": temperatures.min(axis=1).mean(axis=0),
        "tmax": temperatures.max(axis=1).mean(axis=0),
        "humr": humidity.mean(axis=0),
        "ptot_era5": np.maximum(0, days).sum(axis=0),
    }


def captures(directory: Path, before: datetime):
    for file in sorted(directory.glob("????-??-??.json")):
        m = json.loads(file.read_bytes())
        when = datetime.fromisoformat(m["available_at"])
        if when >= before:
            continue
        check(file.stem == f"{m['month']}-{m['days']:02}", "Weather capture filename mismatch")
        path = file.with_suffix(".nc")
        check(sha(path) == m["sha256"], "Climate checksum mismatch")
        yield m["month"], m["days"], when, path, m["sha256"]


def observations(checkpoint, directory: Path, before: datetime, roster):
    """Never borrow hours across a gap, even at December and January boundaries."""
    weights = grid(checkpoint.weights, roster)
    timeline = {}
    versions = {}
    if SEED_BOUND < before:
        for month, checksum in SEED_MONTHS.items():
            start = int(datetime.fromisoformat(month + "-01T00:00:00Z").timestamp())
            for i, values in enumerate(checkpoint.hourly(month, weights)):
                timeline[start + 3600 * i] = (values, SEED_BOUND, checksum)
            versions[checksum] = SEED_BOUND.isoformat()
    for month, days, when, path, checksum in sorted(
        captures(directory, before), key=lambda x: x[2]
    ):
        validate_month(path, month, days)
        with netCDF4.Dataset(path) as ds:
            projected = project(ds, weights)
            for ts, values in zip(ds["valid_time"][:], projected, strict=True):
                timeline[int(ts)] = (values, when, checksum)
        versions[checksum] = when.isoformat()
    result = {}
    for year in range(2022, before.year + 1):
        for number in range(1, weeks(year) + 1):
            stop = cutoff(year, number)
            if stop > before:
                continue
            start = int((stop - timedelta(weeks=1)).timestamp())
            times = range(start, start + 169 * 3600, 3600)
            if not all(t in timeline for t in times):
                continue
            hours, instants, checksums = zip(*(timeline[t] for t in times), strict=True)
            measures = weekly_values(np.stack(hours))
            stamp = max(instants)
            for k, u in enumerate(weights):
                result[u, year, number] = {
                    **{name: float(v[k]) for name, v in measures.items()},
                    "era5_resolved_available_at": stamp,
                    "era5_source_hashes": sorted(set(checksums)),
                }
    return result, versions
