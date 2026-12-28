"""Read content-verified, private source captures for the 25 national departments."""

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

# Canonical Observatorio department names and UBIGEO prefixes. Lima is ingested
# from LIMA; LIMA REGION and LIMA METROPOLITANA are the published subsets.
NATIONAL_DEPARTMENTS = {
    "AMAZONAS": "01",
    "ANCASH": "02",
    "APURIMAC": "03",
    "AREQUIPA": "04",
    "AYACUCHO": "05",
    "CAJAMARCA": "06",
    "CALLAO": "07",
    "CUSCO": "08",
    "HUANCAVELICA": "09",
    "HUANUCO": "10",
    "ICA": "11",
    "JUNIN": "12",
    "LA LIBERTAD": "13",
    "LAMBAYEQUE": "14",
    "LIMA": "15",
    "LORETO": "16",
    "MADRE DE DIOS": "17",
    "MOQUEGUA": "18",
    "PASCO": "19",
    "PIURA": "20",
    "PUNO": "21",
    "SAN MARTIN": "22",
    "TACNA": "23",
    "TUMBES": "24",
    "UCAYALI": "25",
}
LIMA_SUBSETS = ("LIMA REGION", "LIMA METROPOLITANA")
# Pilot departments remain the reviewed weather, population and closed-history scope.
DEPARTMENTS = {"PIURA": "20", "LAMBAYEQUE": "14", "TUMBES": "24"}
CLASSES = ("CONFIRMADO", "PROBABLE")
CLOSED_YEAR = 2025
SEED_TAG = "pilot-inputs-2026-12"
WEIGHTS = "c7618366195edf77fb0b15bc8a277c827670208cc246804b43db72a5fee52805"
SEED_MONTHS = {
    "2023-03": "9ccd01efbfd2a2c8be293f03253cd68df78d2ec0d60039090319f09e7b3276c5",
    "2024-07": "70af219fd388bb09ae6f422d6642b4ec29ce44ffab3356135e3515d0ca812f25",
}
UNLOCATED = "999999"
NATIONAL_PREFIXES = frozenset(NATIONAL_DEPARTMENTS.values())
# Archiver writes YYYY-SEww with a zero-padded week. Accept one or two digits.
LAST_WEEK_WITH_TIPO = re.compile(r"([0-9]{4})-SE([0-9]{1,2})")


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


def _index_files(meta):
    files = {}
    for row in meta["files"]:
        if row["case_class"] not in CLASSES:
            continue
        key = (row["department"], row["case_class"])
        check(key not in files, "Duplicate department export")
        files[key] = row
    return files


def _lima_sources(files):
    """Prefer canonical LIMA. Fall back to the two published subsets."""
    if all(("LIMA", klass) in files for klass in CLASSES):
        return ["LIMA"]
    check(
        all((name, klass) in files for name in LIMA_SUBSETS for klass in CLASSES),
        "Expected LIMA or both Lima subset exports",
    )
    return list(LIMA_SUBSETS)


def selected_exports(meta):
    """Return the 25 canonical department exports, with Lima subset handling."""
    files = _index_files(meta)
    selected = []
    for name, code in NATIONAL_DEPARTMENTS.items():
        sources = _lima_sources(files) if name == "LIMA" else [name]
        for source in sources:
            for klass in CLASSES:
                row = files.get((source, klass))
                check(row is not None, f"Missing {source} {klass} export")
                selected.append((code, source, klass, row))
    present = {row["department"] for row in meta["files"] if row["case_class"] in CLASSES}
    missing = [name for name in NATIONAL_DEPARTMENTS if name != "LIMA" and name not in present]
    check(not missing, f"Incomplete national department list {missing}")
    return selected


def _typed_week(value):
    """Parse last_week_with_tipo. None or blank means the export has no typed week."""
    if value in (None, ""):
        return None
    check(isinstance(value, str), "Source cut disagreement")
    match = LAST_WEEK_WITH_TIPO.fullmatch(value)
    check(match is not None, "Source cut disagreement")
    typed_year, typed_week = int(match.group(1)), int(match.group(2))
    try:
        cutoff(typed_year, typed_week)
    except FeedError as exc:
        raise FeedError("Source cut disagreement") from exc
    return typed_year, typed_week


def _read_matrix(archive, tag, row, year, last, code, target):
    # semana_corte is the official Observatorio cut. last_week_with_tipo is the
    # last week whose Tipo caso is filled in that department-class export, so a
    # low-incidence department can lag the cut or have no typed week at all.
    check(row["semana_corte"] == last, "Source cut disagreement")
    typed = _typed_week(row.get("last_week_with_tipo"))
    check(typed is None or typed <= (year, last), "Source cut disagreement")
    file = archive.get(tag, row["asset"], row["sha256"])
    with file.open("rb") as data:
        sheet = CalamineWorkbook.from_filelike(data).get_sheet_by_name("Distrito").to_python()
    cols = [sheet[0].index(k) for k in ("UBIGEO", "Ano", "Semana", "Casos")]
    districts = set()
    for raw in sheet[1:]:
        u, y, w, n = [raw[i] for i in cols]
        u = str(u).zfill(6)
        if u == UNLOCATED:
            continue
        if int(y) <= CLOSED_YEAR:
            continue
        check(y == int(y) and w == int(w), "Invalid week in matrix")
        y, w = int(y), int(w)
        check(
            re.fullmatch(r"[0-9]{6}", u) is not None
            and u[:2] == code
            and u[:2] in NATIONAL_PREFIXES
            and y <= year,
            "Unexpected district or year",
        )
        districts.add(u)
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
    return districts


def read_capture(archive, tag, meta, roster=None):
    """Read every explicit matrix cell, preserve the cut and reject mismatched C/P coverage."""
    info = meta["summary"]
    year = info["slider_years"][-1]
    last = info["semana_corte"]
    cutoff(year, last)
    check(year > CLOSED_YEAR and info.get("cut_epi_year", year) == year, "Inconsistent open year")
    check(info.get("cut_epi_week", last) == last, "Inconsistent cut week")
    values = {c: {} for c in CLASSES}
    districts = {c: set() for c in CLASSES}
    lima_parts = {c: set() for c in CLASSES}
    lima_canonical = {c: set() for c in CLASSES}
    for code, source, klass, row in selected_exports(meta):
        found = _read_matrix(archive, tag, row, year, last, code, values[klass])
        districts[klass].update(found)
        if source == "LIMA":
            lima_canonical[klass] = found
        elif source in LIMA_SUBSETS:
            lima_parts[klass].update(found)
    files = _index_files(meta)
    if all(("LIMA", klass) in files for klass in CLASSES) and all(
        (name, klass) in files for name in LIMA_SUBSETS for klass in CLASSES
    ):
        for klass in CLASSES:
            union = set()
            for name in LIMA_SUBSETS:
                extra = {}
                union.update(_read_matrix(archive, tag, files[name, klass], year, last, "15", extra))
                for key, count in extra.items():
                    check(values[klass].get(key) == count, "Lima subset disagrees with LIMA")
            check(union == lima_canonical[klass], "LIMA differs from Lima subset districts")
    elif lima_parts["CONFIRMADO"] or lima_parts["PROBABLE"]:
        check(
            lima_parts["CONFIRMADO"] == lima_parts["PROBABLE"],
            "Lima subset case-class districts differ",
        )
    c, p = values.values()
    roster = districts["CONFIRMADO"]
    check(roster and roster == districts["PROBABLE"], "National district roster mismatch")
    check({u[:2] for u in roster} == NATIONAL_PREFIXES, "Capture does not cover 25 departments")
    expected = {
        (u, y, w)
        for u in roster
        for y in range(CLOSED_YEAR + 1, year + 1)
        for w in range(1, (last if y == year else weeks(y)) + 1)
    }
    check(c.keys() == p.keys() == expected, "National coverage mismatch")
    return {k: (v, p[k]) for k, v in c.items()}


def latest_capture(archive, before, roster=None):
    """A repeated identical matrix is a heartbeat. Keep its first capture time.

    The worker reads archived captures. A stale live Observatorio page does not
    invent a newer available_at and does not block a previously verified capture
    whose completed_at_utc is still before the issue cutoff.
    """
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
            "actualizacion": meta["summary"].get("actualizacion")
            or meta["summary"].get("published_on"),
            "fecha_corte": meta["summary"].get("fecha_corte"),
        }
    check(latest is not None, "No full eligible archive capture in the last three months")
    return latest


def districts_of(capture):
    return {ubigeo for ubigeo, _, _ in capture["values"]}
