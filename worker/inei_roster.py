"""INEI district roster used to map Sala Diaria names to UBIGEO."""

from __future__ import annotations

import csv
import json
import unicodedata
from pathlib import Path

from python_calamine import CalamineWorkbook

from .population import SOURCE_SHA256, parse_workbook
from .sala_diaria import normalize_name
from .weather import sha


def fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return normalize_name(text)


def index_rows(districts: list[dict]) -> dict:
    index = {}
    departments = {}
    for row in districts:
        departments[row.get("department_code") or row["ubigeo"][:2]] = row["department"]
        key = (fold(row["department"]), fold(row["province"]), fold(row["district"]))
        index.setdefault(key, []).append(row["ubigeo"])
        loose = (fold(row["department"]), fold(row["district"]))
        index.setdefault(loose, []).append(row["ubigeo"])
    return {"districts": districts, "index": index, "departments": departments}


def load_roster_json(path: Path) -> dict:
    return index_rows(json.loads(path.read_text()))


def load_roster(path: Path) -> dict:
    """Return department, province and district names keyed for matching."""
    if sha(path) != SOURCE_SHA256:
        raise ValueError("INEI workbook differs from the pinned edition")
    rows = CalamineWorkbook.from_path(path).get_sheet_by_name(
        CalamineWorkbook.from_path(path).sheet_names[0]
    ).to_python()
    districts, departments, _national = parse_workbook(path)
    names = {}
    current_dep = current_prov = None
    dep_names = {code: name for code, name, _ in departments}
    # parse_workbook drops province rows. Recover them from the same sheet.
    provinces = {}
    for row in rows:
        if not row:
            continue
        code = str(row[0] or "").strip()
        name = str(row[1] or "").strip()
        if len(code) == 6 and code.endswith("0000") and code != "000000":
            current_dep = code[:2]
            names[code[:2]] = name
        elif len(code) == 6 and code.endswith("00") and not code.endswith("0000"):
            current_prov = code[:4]
            provinces[current_prov] = name
        elif len(code) == 6 and not code.endswith("00"):
            provinces.setdefault(code[:4], current_prov or "")
    districts_out = []
    for code, name, _pops in districts:
        districts_out.append(
            {
                "ubigeo": code,
                "department_code": code[:2],
                "province_code": code[:4],
                "department": dep_names.get(code[:2], names.get(code[:2], "")),
                "province": provinces.get(code[:4], ""),
                "district": name,
            }
        )
    return index_rows(districts_out)


ALIASES_VERSION = "2026-12-28"
DEFAULT_ALIASES = Path(__file__).with_name("sala_aliases.csv")


def load_aliases(path: Path | None = None) -> dict[tuple[str, str, str], str]:
    """Load the hand-reviewed Sala name aliases. Keys are folded dep, prov, name."""
    source = path or DEFAULT_ALIASES
    aliases = {}
    with source.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (fold(row["dep"]), fold(row["prov"]), fold(row["nombre_sala"]))
            if key in aliases and aliases[key] != row["ubigeo"]:
                raise ValueError(f"ambiguous alias {key}")
            aliases[key] = row["ubigeo"]
    return aliases


def attach_aliases(roster: dict, aliases: dict | None = None) -> dict:
    roster = dict(roster)
    roster["aliases"] = aliases if aliases is not None else load_aliases()
    roster["aliases_version"] = ALIASES_VERSION
    return roster


def match_district(roster: dict, department: str, district: str, province: str | None = None) -> str | None:
    aliases = roster.get("aliases") or {}
    if province:
        alias = aliases.get((fold(department), fold(province), fold(district)))
        if alias:
            return alias
    loose = [
        ubigeo
        for (dep, _prov, name), ubigeo in aliases.items()
        if dep == fold(department) and name == fold(district)
    ]
    if len(set(loose)) == 1:
        return loose[0]
    if len(set(loose)) > 1:
        return None
    index = roster["index"]
    if province:
        hits = index.get((fold(department), fold(province), fold(district)), [])
        if len(set(hits)) == 1:
            return hits[0]
        if len(set(hits)) > 1:
            return None
    hits = index.get((fold(department), fold(district)), [])
    if len(set(hits)) == 1:
        return hits[0]
    return None
