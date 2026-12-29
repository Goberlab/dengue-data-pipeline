"""Parse Sala Diaria workbooks and map district names to UBIGEO."""

from __future__ import annotations

import io
from pathlib import Path

from python_calamine import CalamineWorkbook

from .archive import NATIONAL_DEPARTMENTS
from .formato import FormatoCambiado
from .inei_roster import fold, match_district

TBL_DEP_HEADER = (
    "N°",
    "DIRIS/GERESA/DIRESA",
    "Confirmados",
    "Probables",
    "Total de casos",
)
TBL_DIS_HEADER = ("Departamento", "Provincia", "Distrito", "Casos**")
SOURCE = "sala_diaria"

# Sala labels Lima health directorates separately. Canonical department is LIMA.
LIMA_LABELS = {
    "DIRIS LIMA NORTE",
    "DIRIS LIMA SUR",
    "DIRIS LIMA ESTE",
    "DIRIS LIMA CENTRO",
    "LIMA DIRIS NORTE",
    "LIMA DIRIS SUR",
    "LIMA DIRIS ESTE",
    "LIMA DIRIS CENTRO",
    "LIMA REGION",
    "LIMA REGIÓN",
}


def _rows(body: bytes) -> list:
    book = CalamineWorkbook.from_filelike(io.BytesIO(body))
    return book.get_sheet_by_name(book.sheet_names[0]).to_python()


def _header(rows: list, expected: tuple[str, ...], name: str) -> list[str]:
    if not rows:
        raise FormatoCambiado(SOURCE, f"{name}: empty workbook")
    header = [str(cell) for cell in rows[0]]
    missing = [col for col in expected if col not in header]
    if missing:
        raise FormatoCambiado(SOURCE, f"{name}: missing columns {missing}; headers {header}")
    return header


def _int(value, name: str) -> int:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is not int or value < 0:
        raise FormatoCambiado(SOURCE, f"{name}: invalid count {value!r}")
    return value


def canonical_department(label: str) -> str | None:
    text = fold(label.replace("****", ""))
    if (
        text in LIMA_LABELS
        or text.startswith("DIRIS LIMA")
        or text.startswith("LIMA DIRIS")
        or text.startswith("LIMA REGION")
    ):
        return "LIMA"
    if text in NATIONAL_DEPARTMENTS:
        return text
    return None


def parse_tbl_dep(body: bytes) -> dict:
    rows = _rows(body)
    header = _header(rows, TBL_DEP_HEADER, "tbl_dep")
    ix = {name: header.index(name) for name in TBL_DEP_HEADER}
    departments = {}
    national = None
    for raw in rows[1:]:
        label = str(raw[ix["DIRIS/GERESA/DIRESA"]] or "")
        total = _int(raw[ix["Total de casos"]], "tbl_dep")
        if fold(label) == "TOTAL":
            national = total
            continue
        name = canonical_department(label)
        if name is None:
            raise FormatoCambiado(SOURCE, f"tbl_dep: unknown department {label!r}")
        departments[name] = departments.get(name, 0) + total
    if national is None:
        raise FormatoCambiado(SOURCE, "tbl_dep: missing TOTAL row")
    return {"departments": departments, "national": national, "rows": len(rows) - 1}


def parse_tbl_dis(body: bytes) -> list[dict]:
    rows = _rows(body)
    header = _header(rows, TBL_DIS_HEADER, "tbl_dis")
    ix = {name: header.index(name) for name in ("Departamento", "Provincia", "Distrito", "Casos**")}
    out = []
    for raw in rows[1:]:
        department = canonical_department(str(raw[ix["Departamento"]] or ""))
        if department is None:
            raise FormatoCambiado(SOURCE, f"tbl_dis: unknown department {raw[ix['Departamento']]!r}")
        out.append(
            {
                "department": department,
                "province": str(raw[ix["Provincia"]] or ""),
                "district": str(raw[ix["Distrito"]] or ""),
                "cases": _int(raw[ix["Casos**"]], "tbl_dis"),
            }
        )
    return out


def parse_casos_sem(body: bytes, *, department: str | None = None) -> dict:
    rows = _rows(body)
    if not rows:
        raise FormatoCambiado(SOURCE, "casos_sem: empty workbook")
    header = [str(cell) for cell in rows[0]]
    if not header or header[0] not in {"Distrito", "Departamento"}:
        raise FormatoCambiado(SOURCE, f"casos_sem: unexpected header {header[:3]}")
    if "Total" not in header:
        raise FormatoCambiado(SOURCE, "casos_sem: missing Total column")
    weeks = []
    for label in header[1:]:
        if label == "Total":
            break
        if not str(label).isdigit():
            raise FormatoCambiado(SOURCE, f"casos_sem: invalid week label {label!r}")
        weeks.append(int(label))
    if weeks != sorted(weeks) or len(set(weeks)) != len(weeks):
        raise FormatoCambiado(SOURCE, f"casos_sem: week columns are not ordered {weeks[:6]}")
    records = []
    total = None
    for raw in rows[1:]:
        name = str(raw[0] or "")
        if fold(name) == "TOTAL":
            total = _int(raw[header.index("Total")], "casos_sem")
            continue
        counts = {}
        for week, cell in zip(weeks, raw[1:], strict=False):
            if cell in ("", None):
                counts[week] = None
                continue
            counts[week] = _int(cell, "casos_sem")
        records.append({"name": name, "weeks": counts, "total": _int(raw[header.index("Total")], "casos_sem")})
    return {
        "grain": header[0],
        "department": department,
        "weeks": weeks,
        "records": records,
        "total": total,
        "rows": len(records),
    }


def build_daily_advance(
    *,
    tbl_dep: dict,
    tbl_dis: list[dict],
    national_matrix: dict,
    department_matrices: dict[str, dict],
    roster: dict,
    cut_at: str,
    fecha_corte: str,
    cut_week: int,
) -> dict:
    unmatched = []
    district_totals = {name: 0 for name in NATIONAL_DEPARTMENTS}
    mapped = {}
    province_of = {}
    for row in tbl_dis:
        province_of[(fold(row["department"]), fold(row["district"]))] = row["province"]
    missing_departments = []
    for department in NATIONAL_DEPARTMENTS:
        matrix = department_matrices.get(department)
        if matrix is None:
            missing_departments.append(department)
            continue
        for record in matrix["records"]:
            province = province_of.get((fold(department), fold(record["name"])))
            ubigeo = match_district(roster, department, record["name"], province)
            if ubigeo is None:
                unmatched.append(
                    {
                        "department": department,
                        "province": province,
                        "district": record["name"],
                        "cases": record["total"],
                    }
                )
                continue
            mapped[ubigeo] = record
            district_totals[department] += record["total"]
    absent_zero = []
    unreported = []
    present_sum = sum(tbl_dep["departments"].values())
    for department in missing_departments:
        if present_sum == tbl_dep["national"] and department not in tbl_dep["departments"]:
            absent_zero.append(department)
            district_totals[department] = 0
        else:
            unreported.append(department)
    problems = []
    if sum(tbl_dep["departments"].values()) != tbl_dep["national"]:
        problems.append("department totals do not equal the national tbl_dep total")
    for department, total in tbl_dep["departments"].items():
        mapped_sum = district_totals.get(department, 0)
        unmatched_sum = sum(row["cases"] for row in unmatched if row["department"] == department)
        if mapped_sum + unmatched_sum != total:
            problems.append(
                f"{department}: district sum {mapped_sum} plus unmatched {unmatched_sum} != tbl_dep {total}"
            )
    return {
        "source": SOURCE,
        "layer": "daily_advance",
        "fecha_corte": fecha_corte,
        "cut_at": cut_at,
        "cut": (int(fecha_corte[:4]), cut_week),
        "provisional_week": cut_week,
        "national_total": tbl_dep["national"],
        "department_totals": tbl_dep["departments"],
        "mapped_districts": len(mapped),
        "unmatched": unmatched,
        "absent_departments_zero": absent_zero,
        "unreported_departments": unreported,
        "quality_ok": not problems and not unreported,
        "quality_problems": problems,
        "values": {},
        "has_case_class": False,
        "defects": problems,
    }
