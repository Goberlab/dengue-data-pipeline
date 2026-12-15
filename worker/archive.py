"""Read only content-verified, private source captures for the three pilot departments."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

from python_calamine import CalamineWorkbook

from dengue_panel.github import ARCHIVE_REPO, GitHub
from dengue_panel.manifest import FeedError, check, cutoff, digest
from dengue_panel.storage import verify

DEPARTMENTS = {"PIURA": "20", "LAMBAYEQUE": "14", "TUMBES": "24"}
CLASSES = ("CONFIRMADO", "PROBABLE")
CLOSED_YEAR = 2025
SEED_TAG = "pilot-inputs-2026-12"
WEIGHTS = "c7618366195edf77fb0b15bc8a277c827670208cc246804b43db72a5fee52805"
SEED_MONTHS = {
    "2023-03": "9ccd01efbfd2a2c8be293f03253cd68df78d2ec0d60039090319f09e7b3276c5",
    "2024-07": "70af219fd388bb09ae6f422d6642b4ec29ce44ffab3356135e3515d0ca812f25",
}


class VerifiedAssets:
    """A run sees one index per tag. Every object is checked against GitHub and any local pin."""

    def __init__(self, root: Path, api: GitHub):
        api.verify_private()
        self.api = api
        self.root = root
        root.mkdir(exist_ok=True, parents=True)
        self._indexes = {}

    def index(self, tag):
        if tag not in self._indexes:
            release = self.api.api("releases/tags/" + tag, missing=True)
            self._indexes[tag] = {a["name"]: a for a in release["assets"]} if release else {}
        return self._indexes[tag]

    def get(self, tag, name, expected=None):
        obj = self.index(tag).get(name)
        check(obj is not None and obj["state"] == "uploaded", "Incomplete archive release")
        checksum = digest(obj["digest"].removeprefix("sha256:"))
        check(expected is None or expected == checksum, "Archive differs from the pinned source")
        dest = self.root / checksum
        if dest.exists():
            try:
                verify(dest, checksum, obj["size"])
                return dest
            except FeedError:
                pass  # Re-fetch into staging and verify before replacement.
        part = dest.with_suffix(".part")
        part.unlink(missing_ok=True)
        with self.api.download(obj["id"]) as src, part.open("xb") as out:
            while b := src.read(1024 * 1024):
                check(out.tell() + len(b) <= obj["size"], "Archive file too large")
                out.write(b)
        verify(part, checksum, obj["size"])
        os.replace(part, dest)
        return dest


class Archive(VerifiedAssets):
    def __init__(self, root: Path, api: GitHub):
        check(api.repo == ARCHIVE_REPO, "Expected the private source archive")
        super().__init__(root, api)

    def captures(self, before):
        """Prefer the newest complete eligible capture. Never date a legacy file by fetch start."""
        date = before.date().replace(day=1)
        for _ in range(3):
            tag = f"observatorio-{date:%Y-%m}"
            assets = self.index(tag)
            for name in sorted(assets, reverse=True):
                if not re.fullmatch(r"observatorio_[0-9]{8}T[0-9]{6}Z_meta\.json", name):
                    continue
                meta = json.loads(self.get(tag, name).read_bytes())
                check(
                    name == f"observatorio_{meta['stamp']}_meta.json"
                    and meta["source"] == "observatorio",
                    "Unexpected capture identity",
                )
                info = meta["summary"]
                if info["exports"] < 50:
                    continue
                check(len(meta["files"]) == info["exports"], "Incomplete national archive")
                completed = meta.get("completed_at_utc")
                if not completed:
                    names = [name, *(f["asset"] for f in meta["files"])]
                    check(all(n in assets for n in names), "Legacy capture is missing a workbook")
                    completed = max(assets[n]["updated_at"] for n in names)
                when = datetime.fromisoformat(completed)
                if when < before:
                    yield tag, meta, when
            date = (date - timedelta(days=1)).replace(day=1)


@lru_cache(maxsize=256)
def weeks(year):
    last = cutoff(year + 1, 1) - cutoff(year, 1)
    return last.days // 7


def read_capture(archive, tag, meta, roster):
    """Read every explicit matrix cell, preserve the cut and reject mismatched C/P coverage."""
    info = meta["summary"]
    year = info["slider_years"][-1]
    last = info["semana_corte"]
    cutoff(year, last)
    check(year > CLOSED_YEAR and info.get("cut_epi_year", year) == year, "Inconsistent open year")
    check(info.get("cut_epi_week", last) == last, "Inconsistent cut week")
    files = [
        r for r in meta["files"] if r["department"] in DEPARTMENTS and r["case_class"] in CLASSES
    ]
    check(
        len(files) == 6 and len({(r["department"], r["case_class"]) for r in files}) == 6,
        "Expected two case-class exports per pilot department",
    )
    values = {c: {} for c in CLASSES}
    for r in files:
        check(
            r["last_week_with_tipo"] == f"{year}-SE{last}" and r["semana_corte"] == last,
            "Source cut disagreement",
        )
        code = DEPARTMENTS[r["department"]]
        target = values[r["case_class"]]
        file = archive.get(tag, r["asset"], r["sha256"])
        with file.open("rb") as data:
            sheet = CalamineWorkbook.from_filelike(data).get_sheet_by_name("Distrito").to_python()
        cols = [sheet[0].index(k) for k in ("UBIGEO", "Ano", "Semana", "Casos")]
        for row in sheet[1:]:
            u, y, w, n = [row[i] for i in cols]
            if int(y) <= CLOSED_YEAR:
                continue
            check(y == int(y) and w == int(w), "Invalid week in matrix")
            y, w = int(y), int(w)
            check(u in roster and u.startswith(code) and y <= year, "Unexpected district or year")
            if (y, w) > (year, last):
                check(n in (0, "", None), "Nonzero after live cut")
                continue
            key = (u, y, w)
            check(1 <= w <= weeks(y) and key not in target, "Duplicate or invalid coverage")
            check(
                isinstance(n, (int, float)) and int(n) == n and n >= 0,
                "Blank or invalid matrix count",
            )
            target[key] = int(n)
    c, p = values.values()
    expected = len(roster) * (sum(weeks(y) for y in range(CLOSED_YEAR + 1, year)) + last)
    check(c.keys() == p.keys() and len(c) == expected, "Pilot coverage mismatch")
    return {k: (v, p[k]) for k, v in c.items()}


def latest_capture(archive, before, roster):
    """A repeated identical matrix is a heartbeat. Keep its first capture time."""
    latest = None
    for tag, meta, at in archive.captures(before):
        cut = (meta["summary"]["slider_years"][-1], meta["summary"]["semana_corte"])
        if latest and latest["cut"] != cut:
            check(latest["cut"] > cut, "Regressing cut")
            break
        values = read_capture(archive, tag, meta, roster)
        if latest and latest["values"] != values:
            break
        latest = {
            "cut": cut,
            "values": values,
            "available_at": at,
            "id": meta["stamp"],
            "digest": hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest(),
        }
    check(latest is not None, "No full eligible archive capture in the last three months")
    return latest
