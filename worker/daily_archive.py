"""Append-only daily surveillance captures. A stamp directory is never overwritten."""

from __future__ import annotations

import json
from pathlib import Path

from dengue_panel.manifest import check


def archive_capture(root: Path, source: str, cut_date: str, stamp: str, payload: dict) -> Path:
    folder = root / f"{source}-{cut_date}" / stamp
    check(not folder.exists(), f"Refusing to overwrite {folder}")
    folder.mkdir(parents=True)
    meta = folder / "meta.json"
    meta.write_text(json.dumps(_encode(payload), indent=2, sort_keys=True) + "\n")
    return folder


def archive_attempt(root: Path, source: str, cut_date: str, stamp: str, payload: dict) -> Path:
    """Store a page-only attempt beside the accepted capture for the same cut."""
    folder = root / f"{source}-{cut_date}" / "attempts" / stamp
    check(not folder.exists(), f"Refusing to overwrite {folder}")
    folder.mkdir(parents=True)
    meta = folder / "meta.json"
    meta.write_text(json.dumps(_encode(payload), indent=2, sort_keys=True) + "\n")
    return folder


def has_quality_capture(root: Path, source: str, cut_date: str) -> bool:
    folder = root / f"{source}-{cut_date}"
    if not folder.is_dir():
        return False
    for stamp_dir in folder.iterdir():
        if stamp_dir.name == "attempts" or not stamp_dir.is_dir():
            continue
        meta = stamp_dir / "meta.json"
        if meta.is_file() and json.loads(meta.read_text()).get("quality_ok"):
            return True
    return False


def _encode(value):
    if isinstance(value, dict):
        if value and all(isinstance(key, tuple) for key in value):
            return {
                "|".join(map(str, key)): _encode(item) for key, item in value.items()
            }
        return {str(key): _encode(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    return value


def _decode_capture(payload: dict) -> dict:
    values = payload.get("values")
    if isinstance(values, dict):
        restored = {}
        for key, pair in values.items():
            ubigeo, year, week = key.split("|")
            restored[ubigeo, int(year), int(week)] = tuple(pair)
        payload = dict(payload)
        payload["values"] = restored
        if isinstance(payload.get("cut"), list):
            payload["cut"] = tuple(payload["cut"])
    return payload


def latest_accepted(root: Path, source: str) -> dict | None:
    if not root.is_dir():
        return None
    candidates = []
    prefix = source.replace("_", "-")
    for folder in list(root.glob(f"{prefix}-*")) + list(root.glob(f"{source}-*")):
        if not folder.is_dir():
            continue
        for stamp_dir in folder.iterdir():
            if stamp_dir.name == "attempts" or not stamp_dir.is_dir():
                continue
            meta = stamp_dir / "meta.json"
            if meta.is_file():
                candidates.append((stamp_dir.name, _decode_capture(json.loads(meta.read_text()))))
    if not candidates:
        return None
    accepted = [item for item in candidates if item[1].get("quality_ok")]
    chosen = accepted or candidates
    chosen.sort()
    return chosen[-1][1]
