"""Download, extract and install the national population and climate reference."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from dengue_panel.manifest import check, json_bytes

from .cache_files import clean_orphan_parts
from .population import TABLE_SHA256, download as download_population
from .population import prepare as prepare_population
from .weather import event, sha
from .weights import (
    CHIRPS_WEIGHTS_SHA256,
    DISTRICT_GPKG_SHA256,
    DISTRICT_RAR_SHA256,
    DISTRICT_URL,
    ERA5_WEIGHTS_SHA256,
    download as download_weights,
    peru_population,
    prepare as prepare_weights,
)

EXPECTED = {
    "population.parquet": TABLE_SHA256,
    "weights_era5_land.parquet": ERA5_WEIGHTS_SHA256,
    "weights_chirps.parquet": CHIRPS_WEIGHTS_SHA256,
}
VERSION = "national-reference-v1"


def national_dir(root: Path) -> Path:
    return root / "national"


def current(root: Path) -> bool:
    folder = national_dir(root)
    marker = folder / "reference.json"
    if not marker.is_file():
        return False
    try:
        info = json.loads(marker.read_bytes())
    except (OSError, ValueError):
        return False
    if info.get("version") != VERSION:
        return False
    for name, digest in EXPECTED.items():
        path = folder / name
        if not path.is_file() or sha(path) != digest:
            return False
    return True


def extract_rar(archive: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    commands = []
    if shutil.which("unar"):
        commands.append(["unar", "-f", "-o", str(dest), str(archive)])
    if shutil.which("bsdtar"):
        commands.append(["bsdtar", "-xf", str(archive), "-C", str(dest)])
    check(commands, "No RAR extractor. Install unar or libarchive-tools.")
    last_error = None
    for command in commands:
        try:
            subprocess.run(command, check=True, capture_output=True)
            found = next(dest.rglob("DISTRITO.gpkg"), None) or next(dest.rglob("distrito.gpkg"), None)
            if found:
                return found
        except (OSError, subprocess.CalledProcessError) as exc:
            last_error = exc
    raise RuntimeError("Could not extract DISTRITO.gpkg from Distrito.rar") from last_error


def ensure(root: Path, *, cache: Path | None = None) -> dict:
    """Install national/ atomically. Temporaries stay on the panel volume."""
    if current(root):
        event("national-reference-current", version=VERSION)
        return {"status": "current", "version": VERSION}
    work = root / "national-build"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    cache = cache or (root / "national-cache")
    cache.mkdir(parents=True, exist_ok=True)
    removed = clean_orphan_parts(root) + clean_orphan_parts(cache) + clean_orphan_parts(work)
    if removed:
        event("national-cache-parts-removed", files=removed)
    event("national-reference-start", version=VERSION)
    raw = work / "raw"
    raw.mkdir()
    workbook = download_population(raw / "poblacion-2018-2026.xlsx")
    rar = download_weights(DISTRICT_URL, raw / "Distrito.rar", DISTRICT_RAR_SHA256)
    gpkg = extract_rar(rar, raw / "extract")
    check(sha(gpkg) == DISTRICT_GPKG_SHA256, "Extracted GeoPackage checksum mismatch")
    prepared = work / "out"
    pop_report = prepare_population(workbook, prepared)
    mosaic = peru_population(cache)
    weight_report = prepare_weights(gpkg, mosaic, prepared)
    for name, digest in EXPECTED.items():
        check(sha(prepared / name) == digest, f"National output hash mismatch: {name}")
    marker = {
        "version": VERSION,
        "population": pop_report["exports"],
        "weights": weight_report["exports"],
        "files": EXPECTED,
    }
    (prepared / "reference.json").write_bytes(json_bytes(marker))
    target = national_dir(root)
    staging = root / "national-install"
    if staging.exists():
        shutil.rmtree(staging)
    os.replace(prepared, staging)
    if target.exists():
        backup = root / "national-previous"
        if backup.exists():
            shutil.rmtree(backup)
        os.replace(target, backup)
    os.replace(staging, target)
    shutil.rmtree(work, ignore_errors=True)
    event("national-reference-ready", version=VERSION, files=sorted(EXPECTED))
    return {"status": "installed", "version": VERSION, "files": EXPECTED}
