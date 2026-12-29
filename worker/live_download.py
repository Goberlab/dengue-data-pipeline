"""Live HTTP capture of Sala Diaria, Metaxénicas and Observatorio cut metadata."""

from __future__ import annotations

import hashlib
import re
import urllib.error
import urllib.request
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
SALA_URL = "https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue"
METAX_URL = "https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/"
OBS_URL = "https://app7.dge.gob.pe/maps2/shiny_observatorio_web/"
UA = "Goberlab-dengue-data-pipeline/1"


class PageParseError(ValueError):
    """The page arrived, but a required selector was missing."""

    def __init__(self, message: str, **diagnostic):
        super().__init__(message)
        self.diagnostic = diagnostic


def fetch_page(url: str, timeout: int = 60) -> tuple[str, dict]:
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(2_000_000)
            status = getattr(response, "status", None) or response.getcode()
    except urllib.error.HTTPError as exc:
        body = exc.read(2_000_000) if exc.fp else b""
        raise PageParseError(
            f"HTTP {exc.code}",
            status=exc.code,
            bytes=len(body),
            selector=None,
            url=url,
        ) from exc
    except Exception as exc:
        raise PageParseError(
            f"{type(exc).__name__}: {exc}",
            status=None,
            bytes=0,
            selector=None,
            url=url,
        ) from exc
    text = body.decode("utf-8", "replace")
    return text, {"status": status, "bytes": len(body), "url": url}


def fetch_text(url: str, timeout: int = 60) -> str:
    text, _ = fetch_page(url, timeout=timeout)
    return text


def visible_text(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text)


def _one(pattern: str, text: str) -> str | None:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1) if match else None


def _count(raw: str | None) -> int | None:
    if not raw:
        return None
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else None


def parse_sala(html: str) -> dict:
    text = visible_text(html)
    date = _one(r"Corte diario:\s*(\d{2}-\d{2}-\d{4})", text)
    date_selector = "Corte diario"
    if not date:
        date = _one(r"Fecha de corte\s*(\d{2}-\d{2}-\d{4})", text)
        date_selector = "Fecha de corte"
    # The current sidebar writes the hour in the next span, without a colon.
    hour = _one(r"Hora de corte(?: \(Perú\))?\s*:?\s*(\d{2}:\d{2})", text)
    if not date:
        raise PageParseError(
            "Sala Diaria cut date missing",
            selector="Corte diario|Fecha de corte",
            bytes=len(html.encode()),
            kpi_empty='id="tab-kpi_row"' in html and "kpi-split-total" not in html,
        )
    cut_at = None
    if hour:
        cut_at = datetime.strptime(f"{date} {hour}", "%d-%m-%Y %H:%M").replace(tzinfo=LIMA)
    fecha = datetime.strptime(date, "%d-%m-%Y").date().isoformat()
    total = None
    confirmed = None
    probable = None
    kpi = re.search(
        r'class="kpi-split-total"[^>]*>\s*([\d\s]+)\s*<.*?Casos totales',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if kpi:
        total = _count(kpi.group(1))
        confirmed = _count(_one(r"Confirmados\s*([\d\s]+)", text))
        probable = _count(_one(r"Probables\s*([\d\s]+)", text))
    kpi_empty = total is None
    return {
        "source": "sala_diaria",
        "fecha_corte": fecha,
        "cut_at": cut_at.isoformat() if cut_at else fecha,
        "url": SALA_URL,
        "national_total": total,
        "confirmed": confirmed,
        "probable": probable,
        "page_only": kpi_empty,
        "selectors": {
            "cut": date_selector,
            "hour": "Hora de corte" if hour else None,
            "kpi": None if kpi_empty else "kpi-split-total",
            "kpi_empty": kpi_empty,
        },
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
    meta = {"status": None, "bytes": None if html is None else len(html.encode()), "url": url}
    if html is None:
        text, meta = fetch_page(url)
    else:
        text = html
    if not text.strip():
        raise PageParseError(
            f"{source} page empty",
            status=meta.get("status"),
            bytes=meta.get("bytes") or 0,
            selector="body",
            url=url,
        )
    try:
        parsed = parser(text)
    except PageParseError as exc:
        exc.diagnostic.setdefault("status", meta.get("status"))
        exc.diagnostic.setdefault("bytes", meta.get("bytes"))
        exc.diagnostic.setdefault("url", url)
        raise
    except ValueError as exc:
        raise PageParseError(
            str(exc),
            status=meta.get("status"),
            bytes=meta.get("bytes"),
            selector="cut",
            url=url,
        ) from exc
    stamp = datetime.now(UTC)
    digest = hashlib.sha256(text.encode()).hexdigest()
    year = int(parsed["fecha_corte"][:4])
    week = parsed.get("semana_corte") or 1
    page_only = source == "sala_diaria" and parsed.get("page_only", True)
    return {
        **parsed,
        "available_at": stamp.isoformat(),
        "id": stamp.strftime("%Y%m%dT%H%M%SZ"),
        "digest": digest,
        "cut": (year, int(week)),
        "values": {},
        "has_case_class": source != "sala_diaria",
        "actualizacion": parsed.get("actualizacion") or parsed["fecha_corte"],
        "layer": "page_cut" if page_only else parsed.get("layer"),
        "http_status": meta.get("status"),
        "page_bytes": meta.get("bytes"),
        "defects": (
            []
            if source == "sala_diaria"
            else [
                "live page capture records source and cut; district matrices still need a quality-passing UBIGEO export"
            ]
        ),
        "roster": [],
    }
