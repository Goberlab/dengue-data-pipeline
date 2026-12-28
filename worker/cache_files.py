"""Atomic cache files with hash/size manifests. Corrupt leftovers are rebuilt."""

from __future__ import annotations

import json
import os
from pathlib import Path

from dengue_panel.manifest import json_bytes

from .weather import sha


def part_path(path: Path) -> Path:
    return path.with_name(path.name + ".part")


def manifest_path(path: Path) -> Path:
    return path.with_name(path.name + ".json")


def clean_orphan_parts(root: Path) -> list[str]:
    removed = []
    if not root.exists():
        return removed
    for path in root.rglob("*.part"):
        if path.is_file():
            path.unlink()
            removed.append(str(path))
    return removed


def write_manifest(path: Path, **extra) -> dict:
    info = {"sha256": sha(path), "size": path.stat().st_size, **extra}
    dest = manifest_path(path)
    tmp = part_path(dest)
    tmp.write_bytes(json_bytes(info))
    os.replace(tmp, dest)
    return info


def manifest_matches(path: Path) -> bool:
    marker = manifest_path(path)
    if not path.is_file() or not marker.is_file():
        return False
    try:
        info = json.loads(marker.read_bytes())
    except (OSError, ValueError):
        return False
    return info.get("size") == path.stat().st_size and info.get("sha256") == sha(path)


def raster_opens(path: Path) -> bool:
    import rasterio

    try:
        with rasterio.open(path) as src:
            if src.width < 1 or src.height < 1:
                return False
            src.read(1, window=((0, 1), (0, 1)))
        return True
    except Exception:
        return False


def reusable_raster(path: Path) -> bool:
    return manifest_matches(path) and raster_opens(path)


def discard(path: Path) -> None:
    for candidate in (path, part_path(path), manifest_path(path), part_path(manifest_path(path))):
        if candidate.exists():
            candidate.unlink()
