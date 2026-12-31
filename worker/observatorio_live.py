"""Parse and capture Observatorio department workbooks."""

from __future__ import annotations

import io
from pathlib import Path

from python_calamine import CalamineWorkbook

from .archive import CLASSES, NATIONAL_DEPARTMENTS
from .formato import FormatoCambiado
from .live_download import OBS_URL, parse_observatorio, fetch_text

DISTRITO_COLUMNS = ("Departamento", "UBIGEO", "Ano", "Semana", "Tipo caso", "Casos")
SOURCE = "observatorio"


def _sheet_rows(body: bytes) -> tuple[list[str], list]:
    book = CalamineWorkbook.from_filelike(io.BytesIO(body))
    return list(book.sheet_names), book


def workbook_sheet_names(body: bytes) -> list[str]:
    names, _ = _sheet_rows(body)
    return names


def is_pais_only_workbook(body: bytes) -> bool:
    names = workbook_sheet_names(body)
    return names == ["Pais"] or (len(names) == 1 and names[0].lower() == "pais")


def inspect_workbook(body: bytes, *, department: str, case_class: str) -> dict:
    names, book = _sheet_rows(body)
    if "Distrito" not in names:
        if is_pais_only_workbook(body):
            raise FormatoCambiado(
                SOURCE,
                f"{department}/{case_class}: national Pais export only; district matrix not ready "
                "(department inputs did not propagate before download)",
            )
        raise FormatoCambiado(
            SOURCE,
            f"{department}/{case_class}: expected sheet Distrito, got {names}",
        )
    rows = book.get_sheet_by_name("Distrito").to_python()
    if not rows:
        raise FormatoCambiado(SOURCE, f"{department}/{case_class}: empty Distrito sheet")
    header = [str(cell) for cell in rows[0]]
    missing = [col for col in DISTRITO_COLUMNS if col not in header]
    if missing:
        raise FormatoCambiado(
            SOURCE,
            f"{department}/{case_class}: Distrito sheet lacks {missing}; headers {header}",
        )
    return {"sheets": names, "header": header, "rows": rows, "cells": max(0, len(rows) - 1)}


def parse_workbook(body: bytes, *, department: str, case_class: str, cut: tuple[int, int]) -> dict:
    info = inspect_workbook(body, department=department, case_class=case_class)
    header = info["header"]
    ix = {name: header.index(name) for name in DISTRITO_COLUMNS}
    year, last = cut
    values = {}
    districts = set()
    for raw in info["rows"][1:]:
        ubigeo = str(raw[ix["UBIGEO"]]).zfill(6)
        epi_year = int(raw[ix["Ano"]])
        epi_week = int(raw[ix["Semana"]])
        count = raw[ix["Casos"]]
        if isinstance(count, float) and count.is_integer():
            count = int(count)
        if type(count) is not int or count < 0:
            raise FormatoCambiado(SOURCE, f"{department}: invalid Casos {count!r} at {ubigeo}")
        if str(raw[ix["Departamento"]]) != department:
            raise FormatoCambiado(
                SOURCE,
                f"{department}: row for {raw[ix['Departamento']]!r}",
            )
        districts.add(ubigeo)
        if epi_year == year and 1 <= epi_week <= last:
            values[ubigeo, epi_year, epi_week] = count
    if not values:
        raise FormatoCambiado(SOURCE, f"{department}/{case_class}: Distrito sheet has no cut-year cells")
    return {
        "department": department,
        "case_class": case_class,
        "districts": sorted(districts),
        "values": values,
        "cells": info["cells"],
        "header": header,
    }


def combine_classes(confirmed: dict, probable: dict) -> dict:
    if confirmed.keys() != probable.keys():
        raise FormatoCambiado(SOURCE, "confirmed and probable district-week keys differ")
    return {key: (confirmed[key], probable[key]) for key in confirmed}


def capture_from_files(folder: Path, cut_meta: dict) -> dict:
    """Build a capture from saved department workbooks."""
    year = int(str(cut_meta["fecha_corte"])[:4])
    week = int(cut_meta["semana_corte"])
    combined = {}
    roster = set()
    files = []
    for department in NATIONAL_DEPARTMENTS:
        pair = {}
        for klass in CLASSES:
            path = folder / f"{department.lower().replace(' ', '-')}_{klass.lower()}.xlsx"
            if not path.is_file():
                raise FormatoCambiado(SOURCE, f"missing workbook {path.name}")
            parsed = parse_workbook(path.read_bytes(), department=department, case_class=klass, cut=(year, week))
            pair[klass] = parsed["values"]
            roster.update(parsed["districts"])
            files.append(path.name)
        combined.update(combine_classes(pair["CONFIRMADO"], pair["PROBABLE"]))
    return {
        "source": SOURCE,
        "fecha_corte": cut_meta["fecha_corte"],
        "cut_at": cut_meta.get("cut_at") or cut_meta["fecha_corte"],
        "cut": (year, week),
        "semana_corte": week,
        "actualizacion": cut_meta.get("actualizacion") or cut_meta["fecha_corte"],
        "values": combined,
        "roster": sorted(roster),
        "has_case_class": True,
        "files": files,
        "defects": [],
    }


def read_cut() -> dict:
    return parse_observatorio(fetch_text(OBS_URL))
