"""Schema checks against real Observatorio and Sala Diaria downloads."""

from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from worker.formato import FormatoCambiado
from worker.inei_roster import load_roster_json, match_district
from worker.observatorio_live import inspect_workbook, parse_workbook
from worker.sala_live import parse_casos_sem, parse_tbl_dep, parse_tbl_dis

LIVE = Path(__file__).parent / "fixtures" / "daily" / "live"
ROSTER = Path(__file__).parent / "fixtures" / "daily" / "roster.json"


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    """Write a tiny workbook without adding a test-only Excel dependency."""
    shared = []
    index = {}

    def sid(value):
        text = str(value)
        if text not in index:
            index[text] = len(shared)
            shared.append(text)
        return index[text]

    def sheet_xml(rows):
        cells = []
        for r, row in enumerate(rows, start=1):
            parts = []
            for c, value in enumerate(row):
                col = chr(ord("A") + c)
                if isinstance(value, (int, float)):
                    parts.append(f'<c r="{col}{r}"><v>{value}</v></c>')
                else:
                    parts.append(f'<c r="{col}{r}" t="s"><v>{sid(value)}</v></c>')
            cells.append(f'<row r="{r}">{"".join(parts)}</row>')
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(cells)}</sheetData></worksheet>'
        )

    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                for i in range(1, len(sheets) + 1)
            )
            + "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(
                f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>'
                for i, name in enumerate(sheets, start=1)
            )
            + "</sheets></workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(sheets) + 1)
            )
            + '<Relationship Id="rIdStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
            "</Relationships>",
        )
        for i, rows in enumerate(sheets.values(), start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", sheet_xml(rows))
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{len(shared)}" uniqueCount="{len(shared)}">'
            + "".join(f"<si><t>{text}</t></si>" for text in shared)
            + "</sst>",
        )
    return buf.getvalue()


def test_live_observatorio_download_reports_formato_cambiado():
    body = (LIVE / "observatorio-download.xlsx").read_bytes()
    with pytest.raises(FormatoCambiado, match="formato cambiado: observatorio"):
        inspect_workbook(body, department="PIURA", case_class="CONFIRMADO")


def test_observatorio_distrito_schema_and_cell_count():
    body = _xlsx(
        {
            "Distrito": [
                ["Departamento", "UBIGEO", "Ano", "Semana", "Tipo caso", "Casos"],
                ["PIURA", "200101", 2026, 1, "CONFIRMADO", 0],
                ["PIURA", "200101", 2026, 2, "CONFIRMADO", 3],
            ]
        }
    )
    parsed = parse_workbook(body, department="PIURA", case_class="CONFIRMADO", cut=(2026, 2))
    assert parsed["cells"] == 2
    assert parsed["values"]["200101", 2026, 2] == 3
    broken = _xlsx({"Distrito": [["Departamento", "UBIGEO", "Ano"], ["PIURA", "200101", 2026]]})
    with pytest.raises(FormatoCambiado, match="formato cambiado"):
        inspect_workbook(broken, department="PIURA", case_class="CONFIRMADO")


def test_live_sala_downloads_match_pinned_headers():
    dep = parse_tbl_dep((LIVE / "sala-tbl_dep.xlsx").read_bytes())
    assert dep["national"] == 207064
    assert dep["departments"]["PIURA"] == 30083
    districts = parse_tbl_dis((LIVE / "sala-tbl_dis.xlsx").read_bytes())
    assert districts[0]["district"] == "ARAMANGO"
    national = parse_casos_sem((LIVE / "sala-casos_sem.xlsx").read_bytes())
    assert national["grain"] == "Departamento"
    assert national["total"] == 207064
    piura = parse_casos_sem((LIVE / "sala-casos_sem-piura.xlsx").read_bytes(), department="PIURA")
    assert piura["grain"] == "Distrito"
    assert piura["total"] == 30083
    assert piura["rows"] == 55


def test_sala_schema_change_is_explicit():
    with pytest.raises(FormatoCambiado, match="formato cambiado: sala_diaria"):
        parse_tbl_dep(_xlsx({"Sheet1": [["N°", "Departamento"], [1, "PIURA"]]}))


def test_name_match_uses_department_province_district():
    roster = load_roster_json(ROSTER)
    assert match_district(roster, "PIURA", "TAMBO GRANDE", "PIURA") == "200114"
    assert match_district(roster, "PIURA", "DESCONOCIDO", "PIURA") is None
    piura = parse_casos_sem((LIVE / "sala-casos_sem-piura.xlsx").read_bytes(), department="PIURA")
    matched = 0
    unmatched_cases = 0
    for record in piura["records"]:
        if match_district(roster, "PIURA", record["name"]):
            matched += 1
        else:
            unmatched_cases += record["total"]
    assert matched >= 5
    assert unmatched_cases > 0
