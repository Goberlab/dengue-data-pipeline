"""Aggregate CHIRPS v3 daily rainfall to district epi-weeks."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from dengue_panel.manifest import cutoff

from .archive import weeks
from .climate import grid
from .weights import chirps_axes

NODATA = -9000


def week_dates(year: int, week: int):
    stop = cutoff(year, week).date()
    start = stop - timedelta(days=7)
    return [start + timedelta(days=i) for i in range(7)]


def read_day(path: Path):
    import rasterio
    from rasterio.windows import from_bounds

    lats, lons = chirps_axes()
    west, east = float(lons[0] - 0.025), float(lons[-1] + 0.025)
    south, north = float(lats[-1] - 0.025), float(lats[0] + 0.025)
    with rasterio.open(path) as src:
        window = from_bounds(west, south, east, north, src.transform)
        data = src.read(1, window=window, boundless=True, fill_value=np.nan).astype("float64")
        transform = src.window_transform(window)
        values = np.full((len(lats), len(lons)), np.nan)
        for i, lat in enumerate(lats):
            for j, lon in enumerate(lons):
                row, col = rasterio.transform.rowcol(transform, float(lon), float(lat))
                if 0 <= row < data.shape[0] and 0 <= col < data.shape[1]:
                    values[i, j] = data[row, col]
    values = np.where(np.isfinite(values) & (values > NODATA) & (values >= 0), values, np.nan)
    return values


def district_day(grid_values, weights):
    out = {}
    for ubigeo, (i, j, w) in weights.items():
        cells = grid_values[i, j]
        finite = np.isfinite(cells)
        if finite.mean() < 0.5:
            out[ubigeo] = None
            continue
        ww = w[finite]
        total = ww.sum()
        out[ubigeo] = float(cells[finite] @ (ww / total)) if total > 0 else None
    return out


def locate_day(root: Path, day: date):
    """Prefer final, then preliminary. Keep the capture timestamp."""
    for stage in ("final", "prelim"):
        folder = root / stage / day.isoformat()
        meta = folder / "latest.json"
        if not meta.exists():
            continue
        info = json.loads(meta.read_bytes())
        path = folder / (info["sha256"] + ".tif")
        if path.exists():
            return path, info
    return None, None


def observations(weights_path: Path, directory: Path, before: datetime, roster):
    weights = grid(weights_path, roster, require_all=False)
    result = {}
    stamps = {}
    cache = {}
    if not weights or not directory.exists():
        return result, stamps
    for year in range(2023, before.year + 1):
        for number in range(1, weeks(year) + 1):
            stop = cutoff(year, number)
            if stop > before:
                continue
            days = week_dates(year, number)
            daily = []
            sources = []
            stages = []
            available = []
            complete = True
            for day in days:
                if day not in cache:
                    path, info = locate_day(directory, day)
                    cache[day] = None if path is None else (read_day(path), info)
                item = cache[day]
                if item is None:
                    complete = False
                    break
                daily.append(district_day(item[0], weights))
                sources.append(item[1]["sha256"])
                stages.append(item[1].get("stage", "prelim/sat"))
                available.append(datetime.fromisoformat(item[1]["available_at"]))
            if not complete:
                continue
            stamp = max(available)
            # A week stays preliminary until every day has a final capture.
            # locate_day already prefers final and falls back to preliminary.
            stage = "prelim/sat" if any(s.startswith("prelim") for s in stages) else "final/sat"
            for ubigeo in weights:
                series = [day[ubigeo] for day in daily]
                if any(v is None for v in series):
                    continue
                result[ubigeo, year, number] = {
                    "ptot_chirps": float(sum(series)),
                    "chirps_resolved_available_at": stamp,
                    "chirps_stage": stage,
                    "chirps_source_hashes": sorted(set(sources)),
                }
            stamps[f"{year}-W{number:02d}"] = stamp.isoformat()
    return result, stamps
