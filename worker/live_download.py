"""Live HTTP capture of Sala Diaria, Metaxénicas and Observatorio cut metadata."""

from __future__ import annotations

import hashlib
import re
import urllib.request
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
SALA_URL = "https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue"
METAX_URL = "https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/"
OBS_URL = "https://app7.dge.gob.pe/maps2/shiny_observatorio_web/"
UA = "Goberlab-dengue-data-pipeline/1"


def fetch_text(url: str, timeout: int = 60) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(2_000_000).decode("utf-8", "replace")


def visible_text(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text)


def _one(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1) if match else None


def parse_sala(html: str) -> dict:
    text = visible_text(html)
    date = _one(r"Corte diario:\s*(\d{2}-\d{2}-\d{4})", text)
    hour = _one(r"Hora de corte(?: \(Perú\))?:\s*(\d{2}:\d{2})", text)
    if not date:
        raise ValueError("Sala Diaria cut date missing")
    cut_at = None
    if hour:
        cut_at = datetime.strptime(f"{date} {hour}", "%d-%m-%Y %H:%M").replace(tzinfo=LIMA)
    fecha = datetime.strptime(date, "%d-%m-%Y").date().isoformat()
    return {
        "source": "sala_diaria",
        "fecha_corte": fecha,
        "cut_at": cut_at.isoformat() if cut_at else fecha,
        "url": SALA_URL,
    }


def parse_metaxenicas(html: str) -> dict:
    text = visible_text(html)
    date = _one(r"Fecha de corte:\s*\*?\s*(\d{2}-\d{2}-\d{4})", text) or _one(
        r"Fecha de corte:\s*\*?\s*(\d{2}/\d{2}/\d{4})", text
    )
    week = _one(r"Fecha de corte:.*?SE\s*(\d{1,2})", text)
    if not date:
        raise ValueError("Metaxénicas cut date missing")
    sep = "-" if "-" in date else "/"
    fecha = datetime.strptime(date, f"%d{sep}%m{sep}%Y").date().isoformat()
    return {
        "source": "metaxenicas",
        "fecha_corte": fecha,
        "cut_at": fecha,
        "semana_corte": int(week) if week else None,
        "url": METAX_URL,
    }


def parse_observatorio(html: str) -> dict:
    text = visible_text(html)
    date = _one(r"Fecha de corte:\s*(\d{2}-\d{2}-\d{4})", text) or _one(
        r"Fecha de corte:\s*(\d{4}-\d{2}-\d{2})", text
    )
    week = _one(r"Semana de corte\s*(\d{1,2})", text) or _one(
        r"Fecha de corte:.*?SE\s*(\d{1,2})", text
    )
    updated = _one(r"Actualizaci[oó]n:\s*(\d{2}-\d{2}-\d{4})", text)
    if not date:
        raise ValueError("Observatorio cut date missing")
    if "-" in date and date[2] == "-":
        fecha = datetime.strptime(date, "%d-%m-%Y").date().isoformat()
    else:
        fecha = date
    return {
        "source": "observatorio",
        "fecha_corte": fecha,
        "cut_at": fecha,
        "semana_corte": int(week) if week else None,
        "actualizacion": (
            datetime.strptime(updated, "%d-%m-%Y").date().isoformat() if updated else fecha
        ),
        "url": OBS_URL,
    }


def capture_page(source: str, html: str | None = None) -> dict:
    parsers = {
        "sala_diaria": (SALA_URL, parse_sala),
        "metaxenicas": (METAX_URL, parse_metaxenicas),
        "observatorio": (OBS_URL, parse_observatorio),
    }
    url, parser = parsers[source]
    text = html if html is not None else fetch_text(url)
    parsed = parser(text)
    stamp = datetime.now(UTC)
    digest = hashlib.sha256(text.encode()).hexdigest()
    year = int(parsed["fecha_corte"][:4])
    week = parsed.get("semana_corte") or 1
    return {
        **parsed,
        "available_at": stamp.isoformat(),
        "id": stamp.strftime("%Y%m%dT%H%M%SZ"),
        "digest": digest,
        "cut": (year, int(week)),
        "values": {},
        "has_case_class": source != "sala_diaria",
        "actualizacion": parsed.get("actualizacion") or parsed["fecha_corte"],
        "defects": (
            []
            if source == "sala_diaria"
            else [
                "live page capture records source and cut; district matrices still need a quality-passing UBIGEO export"
            ]
        ),
        "roster": [],
    }
