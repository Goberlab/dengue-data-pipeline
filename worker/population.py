"""Prepare INEI district population projections for the national panel."""

from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from python_calamine import CalamineWorkbook

from dengue_panel.manifest import check, json_bytes

from .weather import sha

# Official INEI workbook: Población Total proyectada al 30 de junio, 2018-2026.
# gob.pe imprint 2025-12-31; ADR-0001 stamps the digest-matched capture.
SOURCE_URL = (
    "https://cdn.www.gob.pe/uploads/document/file/8261096/"
    "6894980-peru-poblacion-total-proyectada-al-30-de-junio-de-cada-ano-"
    "segun-departamento-provincia-y-distrito-2018-2026.xlsx"
)
SOURCE_PAGE = (
    "https://www.gob.pe/institucion/inei/informes-publicaciones/6894980-peru-"
    "poblacion-total-proyectada-al-30-de-junio-de-cada-ano-segun-departamento-"
    "provincia-y-distrito-2018-2026"
)
SOURCE_SHA256 = "9436df29b883fd4a9db3705040a6668ff4efe7047c2643249b6b6bedd90d5c8b"
TABLE_SHA256 = "5588dcaedcaa107355ac03e0dc3402f88e983f2cc7fff6259f96afb38d5d62d4"
RELEASE_ID = "inei-proyecciones-2018-2026"
AVAILABLE_AT = datetime.fromisoformat("2026-02-19T05:54:42+00:00")
YEARS = tuple(range(2018, 2027))
PANEL_YEARS = tuple(range(2023, 2027))
NATIONAL_TOTALS = {
    2018: 31_562_130,
    2019: 32_131_400,
    2020: 32_625_948,
    2021: 33_035_304,
    2022: 33_396_698,
    2023: 33_725_844,
    2024: 34_038_457,
    2025: 34_350_244,
    2026: 34_660_114,
}
CREATED = "distrito creado"
SCHEMA = pa.schema(
    {
        "ubigeo": pa.string(),
        "department_code": pa.string(),
        "name": pa.string(),
        "reference_year": pa.int16(),
        "population": pa.int64(),
        "population_release_id": pa.string(),
        "available_at": pa.timestamp("us", tz="UTC"),
        "area_level": pa.string(),
    }
)


def code_of(value) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, float):
        check(value.is_integer(), "Non-integer UBIGEO")
        value = int(value)
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    if not text.isdigit():
        return None
    code = text.zfill(6)
    check(len(code) == 6, "UBIGEO longer than 6 digits")
    return code


def _population(value):
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text or text == "-" or CREATED in text.lower():
            return None
        value = text.replace(" ", "").replace(",", "")
    number = float(value)
    check(number.is_integer() and number > 0, "Invalid district population")
    return int(number)


def parse_rows(rows, *, strict=True):
    """Return district and department rows. Created-district blanks stay null."""
    years = None
    districts = []
    departments = []
    national = {}
    for row in rows:
        if not row:
            continue
        values = list(row) + [None] * 11
        if years is None and values[2:11] == [float(y) for y in YEARS]:
            years = YEARS
            continue
        code = code_of(values[0])
        if code is None or years is None:
            continue
        name = str(values[1] or "").strip()
        pops = [_population(v) for v in values[2:11]]
        record = dict(zip(years, pops, strict=True))
        if code == "000000":
            national = record
        elif code.endswith("0000"):
            departments.append((code[:2], name, record))
        elif not code.endswith("00"):
            districts.append((code, name, record))
    check(years == YEARS, "Unexpected INEI year headers")
    check(len({code for code, _, _ in districts}) == len(districts), "Duplicate district UBIGEO")
    if strict:
        check(national == NATIONAL_TOTALS, "National INEI totals changed")
        check(len(districts) == 1892, "Expected 1,892 district rows")
        check(
            {code[:2] for code, _, _ in districts} == {f"{i:02d}" for i in range(1, 26)},
            "Missing department",
        )
    return districts, departments, national


def parse_workbook(path: Path):
    workbook = CalamineWorkbook.from_path(path)
    return parse_rows(workbook.get_sheet_by_name(workbook.sheet_names[0]).to_python())


def _table(districts, departments):
    rows = []
    stamp = AVAILABLE_AT
    for code, name, record in districts:
        for year in YEARS:
            rows.append(
                {
                    "ubigeo": code,
                    "department_code": code[:2],
                    "name": name,
                    "reference_year": year,
                    "population": record[year],
                    "population_release_id": RELEASE_ID,
                    "available_at": stamp,
                    "area_level": "district",
                }
            )
    for dep, name, record in departments:
        for year in YEARS:
            rows.append(
                {
                    "ubigeo": dep + "0000",
                    "department_code": dep,
                    "name": name,
                    "reference_year": year,
                    "population": record[year],
                    "population_release_id": RELEASE_ID,
                    "available_at": stamp,
                    "area_level": "department",
                }
            )
    return pa.Table.from_pylist(rows, schema=SCHEMA)


def download(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and sha(dest) == SOURCE_SHA256:
        return dest
    tmp = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "Goberlab-dengue-data-pipeline/1"})
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as out:
        while chunk := response.read(1024 * 1024):
            out.write(chunk)
    check(sha(tmp) == SOURCE_SHA256, "INEI workbook checksum mismatch")
    tmp.replace(dest)
    return dest


def prepare(source: Path, directory: Path):
    check(sha(source) == SOURCE_SHA256, "INEI workbook differs from the pinned edition")
    districts, departments, national = parse_workbook(source)
    directory.mkdir(parents=True, exist_ok=True)
    table = _table(districts, departments)
    path = directory / "population.parquet"
    pq.write_table(table, path, compression="zstd")
    missing = {
        str(year): sorted(code for code, _, record in districts if record[year] is None)
        for year in PANEL_YEARS
    }
    report = {
        "source": SOURCE_URL,
        "source_page": SOURCE_PAGE,
        "source_sha256": SOURCE_SHA256,
        "release_id": RELEASE_ID,
        "available_at": AVAILABLE_AT.isoformat(),
        "districts": len(districts),
        "departments": len(departments),
        "national": national,
        "missing_panel_years": missing,
        "exports": {"population.parquet": sha(path)},
    }
    (directory / "population.json").write_bytes(json_bytes(report))
    return report


def load_districts(path: Path):
    rows = pq.read_table(path).to_pylist()
    catalog = {}
    for row in rows:
        if row["area_level"] != "district":
            continue
        catalog.setdefault(row["ubigeo"], []).append(row)
    return catalog


def coverage(roster, catalog, years=PANEL_YEARS):
    missing = []
    present = 0
    for ubigeo in sorted(roster):
        values = {
            row["reference_year"]: row["population"]
            for row in catalog.get(ubigeo, [])
            if row["reference_year"] in years
        }
        if any(values.get(year) for year in years):
            present += 1
        else:
            missing.append(ubigeo)
    return {
        "roster": len(roster),
        "with_population": present,
        "missing": missing,
        "share": (present / len(roster)) if roster else 0.0,
    }


def issue_rows(catalog, roster, issue_week, gate):
    year, week = int(issue_week[:4]), int(issue_week[-2:])
    stamp = {"issue_epi_year": year, "issue_epi_week": week}
    rows = []
    for ubigeo in sorted(roster):
        emitted = False
        for row in catalog.get(ubigeo, []):
            if row["available_at"] < gate and row["reference_year"] <= year and row["population"]:
                rows.append(
                    {
                        **stamp,
                        "ubigeo": ubigeo,
                        "reference_year": row["reference_year"],
                        "population": row["population"],
                        "population_release_id": row["population_release_id"],
                        "available_at": row["available_at"],
                    }
                )
                emitted = True
        if not emitted:
            rows.append(
                {
                    **stamp,
                    "ubigeo": ubigeo,
                    "reference_year": year,
                    "population": None,
                    "population_release_id": RELEASE_ID,
                    "available_at": AVAILABLE_AT if AVAILABLE_AT < gate else datetime.fromtimestamp(gate.timestamp() - 1, UTC),
                }
            )
    return rows


def locate(root: Path) -> Path | None:
    for candidate in (
        root / "national" / "population.parquet",
        root / "population.parquet",
        Path("data/national-reference/population.parquet"),
    ):
        if candidate.is_file():
            return candidate
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path("data/raw/inei-population/poblacion-2018-2026.xlsx"))
    parser.add_argument("--output", type=Path, default=Path("data/national-reference"))
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    source = download(args.source) if args.download or not args.source.exists() else args.source
    print(json.dumps(prepare(source, args.output), indent=2, default=str))
