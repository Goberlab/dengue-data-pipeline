"""Normalize Sala Diaria weekly matrices. The live app has no UBIGEO column."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .archive import NATIONAL_DEPARTMENTS

NAME = re.compile(r"[^A-Z0-9]+")


def normalize_name(value: str) -> str:
    text = (value or "").upper().replace("****", "").strip()
    return NAME.sub(" ", text).strip()


def load_crosswalk(path: Path) -> dict[tuple[str, str], str]:
    """Map (department, district name) to UBIGEO. Ambiguous names stay unmapped."""
    rows = json.loads(path.read_text())
    grouped: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        key = (normalize_name(row["department"]), normalize_name(row["district"]))
        grouped.setdefault(key, set()).add(row["ubigeo"])
    return {key: next(iter(codes)) for key, codes in grouped.items() if len(codes) == 1}


def parse_department_matrix(department: str, rows: list[list], crosswalk: dict) -> dict:
    """Read a Distrito × week matrix. Missing UBIGEO or omitted districts stay defects."""
    if not rows:
        return {"department": department, "error": "empty matrix", "values": {}, "unmapped": []}
    header = [str(cell) for cell in rows[0]]
    if not header or header[0] not in {"Distrito", "Departamento"}:
        return {"department": department, "error": "unexpected header", "values": {}, "unmapped": []}
    weeks = []
    for label in header[1:]:
        if label == "Total":
            break
        if not str(label).isdigit():
            return {
                "department": department,
                "error": f"invalid week label {label!r}",
                "values": {},
                "unmapped": [],
            }
        weeks.append(int(label))
    values = {}
    unmapped = []
    seen = set()
    for raw in rows[1:]:
        name = str(raw[0] or "")
        if normalize_name(name) in {"TOTAL", ""}:
            continue
        ubigeo = crosswalk.get((normalize_name(department), normalize_name(name)))
        if ubigeo is None:
            unmapped.append(name)
            continue
        if ubigeo in seen:
            unmapped.append(name)
            continue
        seen.add(ubigeo)
        for week, cell in zip(weeks, raw[1:], strict=False):
            if cell in ("", None):
                continue
            if type(cell) is float and cell.is_integer():
                cell = int(cell)
            if type(cell) is not int or cell < 0:
                return {
                    "department": department,
                    "error": f"invalid count {cell!r}",
                    "values": {},
                    "unmapped": unmapped,
                }
            # Sala Diaria publishes a combined total. Class split is unavailable here.
            values[ubigeo, 2026, week] = (cell, 0)
    return {
        "department": department,
        "error": None,
        "values": values,
        "unmapped": unmapped,
        "districts": seen,
        "weeks": weeks,
    }


def capture_from_fixture(path: Path, crosswalk: dict) -> dict:
    payload = json.loads(path.read_text())
    values = {}
    defects = []
    present = set()
    for department, matrix in payload["matrices"].items():
        if department not in NATIONAL_DEPARTMENTS:
            defects.append(f"unknown department {department}")
            continue
        parsed = parse_department_matrix(department, matrix, crosswalk)
        if parsed["error"]:
            defects.append(f"{department}: {parsed['error']}")
            continue
        if parsed["unmapped"]:
            defects.append(f"{department}: unmapped districts {parsed['unmapped']}")
        values.update(parsed["values"])
        present.add(NATIONAL_DEPARTMENTS[department])
    missing = sorted(set(NATIONAL_DEPARTMENTS) - set(payload["matrices"]))
    if missing:
        defects.append(f"omitted departments {missing}")
    roster = sorted({ubigeo for ubigeo in crosswalk.values()})
    mapped = {ubigeo for ubigeo, _, _ in values}
    absent = [ubigeo for ubigeo in roster if ubigeo not in mapped]
    if absent:
        defects.append(f"districts absent from the weekly matrices: {len(absent)}")
    year, last = payload["cut"]
    for ubigeo in mapped:
        for week in range(1, last + 1):
            values.setdefault((ubigeo, year, week), None)
    incomplete = [key for key, pair in values.items() if pair is None]
    if incomplete:
        defects.append("weekly matrix omitted district-weeks; missing is not zero")
        values = {key: pair for key, pair in values.items() if pair is not None}
    return {
        "source": "sala_diaria",
        "cut": tuple(payload["cut"]),
        "values": values,
        "available_at": payload["available_at"],
        "id": payload["id"],
        "digest": payload["digest"],
        "fecha_corte": payload["fecha_corte"],
        "cut_at": payload["cut_at"],
        "actualizacion": payload["fecha_corte"],
        "has_case_class": False,
        "defects": defects,
        "departments_present": sorted(present),
        "roster": roster,
    }
