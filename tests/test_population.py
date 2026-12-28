"""INEI population parsing and coverage. Fixtures only; no network."""

from datetime import UTC, datetime, timedelta

from dengue_panel.manifest import issue_cutoff
from worker.population import coverage, issue_rows, parse_rows


def _header():
    return [
        ["CUADRO Nº 01"],
        ["title"],
        ["note"],
        ["UBIGEO", "name", "pob"],
        ["", "", 2018.0, 2019.0, 2020.0, 2021.0, 2022.0, 2023.0, 2024.0, 2025.0, 2026.0],
    ]


def test_parse_rows_reads_numeric_ubigeo_and_created_district_blanks():
    rows = _header() + [
        ["000000", "PERU", 1, 1, 1, 1, 1, 1, 1, 1, 1],
        ["010000", "AMAZONAS", 10, 10, 10, 10, 10, 10, 10, 10, 10],
        ["010100", "CHACHAPOYAS", 10, 10, 10, 10, 10, 10, 10, 10, 10],
        ["010101", "CHACHAPOYAS", 5, 5, 5, 5, 5, 6, 7, 8, 9],
        [160405.0, "SANTA ROSA DE LORETO", *["Distrito creado en 2025"] * 7, 3202.0, 3179.0],
    ]
    districts, departments, national = parse_rows(rows, strict=False)
    by_code = {code: record for code, _, record in districts}
    assert by_code["010101"][2026] == 9
    assert by_code["160405"][2024] is None
    assert by_code["160405"][2025] == 3202
    assert departments[0][0] == "01"
    assert national[2018] == 1


def test_issue_rows_and_coverage_keep_missing_districts_null():
    gate = issue_cutoff("2026-W52")
    stamp = gate - timedelta(days=1)
    catalog = {
        "010101": [
            {
                "ubigeo": "010101",
                "reference_year": 2026,
                "population": 42342,
                "population_release_id": "inei-proyecciones-2018-2026",
                "available_at": stamp,
                "area_level": "district",
            }
        ]
    }
    rows = issue_rows(catalog, {"010101", "120307"}, "2026-W52", gate)
    found = {row["ubigeo"]: row for row in rows}
    assert found["010101"]["population"] == 42342
    assert found["120307"]["population"] is None
    report = coverage({"010101", "120307"}, catalog)
    assert report["missing"] == ["120307"]
    assert report["with_population"] == 1
    assert datetime(2026, 2, 19, tzinfo=UTC) < gate
