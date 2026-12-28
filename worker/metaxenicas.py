"""Metaxénicas fallback. District series exist only as per-district charts."""

from __future__ import annotations

import json
from pathlib import Path

URL = "https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/"


def capture_from_fixture(path: Path) -> dict:
    payload = json.loads(path.read_text())
    values = {}
    defects = list(payload.get("defects") or [])
    for row in payload.get("district_weeks") or []:
        values[row["ubigeo"], row["epi_year"], row["epi_week"]] = (
            int(row["confirmed"]),
            int(row["probable"]),
        )
    if payload.get("grain") != "district":
        defects.append(
            "Metaxénicas national tables are department or province grain and carry no UBIGEO"
        )
    return {
        "source": "metaxenicas",
        "cut": tuple(payload["cut"]),
        "values": values,
        "available_at": payload["available_at"],
        "id": payload["id"],
        "digest": payload["digest"],
        "fecha_corte": payload["fecha_corte"],
        "cut_at": payload.get("cut_at") or payload["fecha_corte"],
        "actualizacion": payload.get("actualizacion") or payload["fecha_corte"],
        "has_case_class": True,
        "defects": defects,
        "url": URL,
    }
