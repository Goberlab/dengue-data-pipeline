# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.1", "openpyxl==3.1.5", "pypdf==6.1.1"]
# ///
"""Snapshot CDC Perú and datosabiertos dengue sources, one source per run.

    uv run archiver/archive.py <source> [--publish REPO] [--staging DIR]

Sources: sala-diaria, observatorio, datosabiertos, sala-pdf. See archiver/README.md.
`cut-log` is not a source: it appends the Observatorio's cut week to a log and needs only
the standard library, so `python3 archiver/archive.py cut-log` runs it without uv.

Each run fetches at most what changed since the last snapshot, validates it, and
writes the files plus a meta.json into a staging folder. With --publish it uploads
them as assets of a monthly GitHub release (`<source>-YYYY-MM`) and records the
source's state in the `archive-state` release. Any failed check exits non-zero.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

LIMA = ZoneInfo("America/Lima")
REPO_URL = "https://github.com/Goberlab/dengue-data-pipeline"
# CDC Perú's servers accept a client that names itself.
UA_IDENTIFIED = f"Mozilla/5.0 (compatible; GoberlabDengueArchiver/0.1; +{REPO_URL})"
# datosabiertos.gob.pe answers HTTP 418 to any User-Agent that is not a plain browser string.
UA_BROWSER = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

SALA_DIARIA_URL = "https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue"
OBSERVATORIO_URL = "https://app7.dge.gob.pe/maps2/shiny_observatorio_web/"
OBSERVATORIO_CASE_CLASSES = ["CONFIRMADO", "PROBABLE"]
PILOT_DEPARTMENT_DISTRICT_COUNTS = {"PIURA": 65, "TUMBES": 13, "LAMBAYEQUE": 38}
DATOSABIERTOS_PACKAGE = (
    "https://www.datosabiertos.gob.pe/api/3/action/package_show?id=vigilancia-epidemiol%C3%B3gica-de-dengue"
)
SALA_PDF_URL = "https://www.dge.gob.pe/portal/docs/vigilancia/sala/{year}/SE{week}/dengue.pdf"
STATE_TAG = "archive-state"


class ArchiveError(Exception):
    """A check failed: the run must fail loudly."""


class WrongExport(ArchiveError):
    """Shiny returned the previous selection while processing new inputs."""


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise ArchiveError(msg)


# ---------------------------------------------------------------- time


def now_stamps() -> dict:
    t = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    return {
        "fetched_at_utc": t.isoformat().replace("+00:00", "Z"),
        "fetched_at_lima": t.astimezone(LIMA).isoformat(),
        "stamp": t.strftime("%Y%m%dT%H%M%SZ"),
        "month": t.strftime("%Y-%m"),
    }


def epi_week_start(year: int) -> dt.date:
    """The Sunday that starts epi-week 1 of `year`: week 1 holds 4 January."""
    jan4 = dt.date(year, 1, 4)
    return jan4 - dt.timedelta(days=(jan4.weekday() + 1) % 7)


def epi_week(day: dt.date) -> tuple[int, int]:
    """MINSA epi-week (same rule as CDC/MMWR): Sunday start, week 1 holds Jan 4."""
    year = day.year
    if day < epi_week_start(year):
        year -= 1
    elif day >= epi_week_start(year + 1):
        year += 1
    return year, (day - epi_week_start(year)).days // 7 + 1


# ---------------------------------------------------------------- http


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # urllib then raises the 3xx as an HTTPError


_NO_REDIRECT = urllib.request.build_opener(_NoRedirect)


def http(url: str, ua: str, method: str = "GET", headers: dict | None = None, timeout: int = 300,
         follow_redirects: bool = True):
    """Return (status, headers, body). 304 and 404, and 3xx when not following, come back as statuses."""
    req = urllib.request.Request(url, method=method, headers={"User-Agent": ua, **(headers or {})})
    opener = urllib.request.urlopen if follow_redirects else _NO_REDIRECT.open
    try:
        with opener(req, timeout=timeout) as r:
            return r.status, dict(r.headers.items()), r.read() if method != "HEAD" else b""
    except urllib.error.HTTPError as e:
        if e.code in (304, 404) or (not follow_redirects and 300 <= e.code < 400):
            return e.code, dict(e.headers.items()), b""
        raise ArchiveError(f"{method} {url} -> HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise ArchiveError(f"{method} {url} -> {e.reason}") from e


def header(h: dict, name: str) -> str | None:
    return next((v for k, v in h.items() if k.lower() == name.lower()), None)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def check_complete(body: bytes, h: dict, url: str) -> None:
    length = header(h, "Content-Length")
    check(len(body) > 0, f"{url}: empty body")
    if length is not None:
        check(len(body) == int(length), f"{url}: truncated, got {len(body)} of {length} bytes")


# ---------------------------------------------------------------- snapshot store


class Store:
    """Staging folder plus, when publishing, monthly releases and a state release."""

    def __init__(self, source: str, staging: Path, repo: str | None):
        self.source, self.repo = source, repo
        self.staging = staging
        self.stamps = now_stamps()
        self.dir = staging / source / self.stamps["stamp"]
        self.files: list[Path] = []
        self.records: list[dict] = []

    def add(self, name: str, payload: bytes, record: dict, compress: bool = False) -> None:
        """Stage one fetched file. `record` describes the fetch; sizes and hashes are added here."""
        self.dir.mkdir(parents=True, exist_ok=True)
        asset = f"{self.source}_{self.stamps['stamp']}_{name}" + (".gz" if compress else "")
        data = gzip.compress(payload, mtime=0) if compress else payload
        (self.dir / asset).write_bytes(data)
        self.files.append(self.dir / asset)
        self.records.append({"asset": asset, "bytes": len(payload), "sha256": sha256(payload), **record})

    def add_text(self, name: str, text: str) -> None:
        """Stage a file the archiver wrote itself (a manifest), not one it fetched."""
        self.add(name, text.encode("utf-8"), {"generated_by": "archiver"})

    def gh(self, *args: str, check_rc: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(["gh", *args, "-R", self.repo], capture_output=True, text=True)
        if check_rc and r.returncode != 0:
            raise ArchiveError(f"gh {' '.join(args[:3])}: {r.stderr.strip()}")
        return r

    def ensure_release(self, tag: str, notes: str) -> None:
        if self.gh("release", "view", tag, check_rc=False).returncode == 0:
            return
        latest = ["--latest=false"] if tag in (STATE_TAG, CUT_LOG_TAG) else []
        r = self.gh("release", "create", tag, "--title", tag, "--notes", notes, *latest, check_rc=False)
        # a parallel job may have created it first
        if r.returncode != 0 and self.gh("release", "view", tag, check_rc=False).returncode != 0:
            raise ArchiveError(f"cannot create release {tag}: {r.stderr.strip()}")

    def load_state(self, source: str | None = None) -> dict:
        source = source or self.source
        name = f"state-{source}.json"
        if not self.repo:
            p = self.staging / source / name
            return json.loads(p.read_text()) if p.exists() else {}
        r = self.gh("release", "view", STATE_TAG, "--json", "assets", check_rc=False)
        if r.returncode != 0:
            if "not found" in r.stderr.lower():
                return {}
            raise ArchiveError(f"cannot read state: {r.stderr.strip()}")
        if name not in [a["name"] for a in json.loads(r.stdout)["assets"]]:
            return {}
        with tempfile.TemporaryDirectory() as d:
            self.gh("release", "download", STATE_TAG, "-p", name, "-D", d)
            return json.loads((Path(d) / name).read_text())

    def commit(self, state: dict, summary: dict) -> None:
        """Write meta.json, upload the snapshot if there is one, then save state."""
        if self.records:
            meta = {"source": self.source, **self.stamps, "files": self.records, "summary": summary,
                    "archiver": {"commit": os.environ.get("ARCHIVER_COMMIT", os.environ.get("GITHUB_SHA")),
                                 "run": os.environ.get("GITHUB_RUN_ID")}}
            meta_path = self.dir / f"{self.source}_{self.stamps['stamp']}_meta.json"
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
            self.files.append(meta_path)
        state = {**state, "last_run_utc": self.stamps["fetched_at_utc"]}
        state_name = f"state-{self.source}.json"
        if not self.repo:
            self.dir.parent.mkdir(parents=True, exist_ok=True)
            (self.dir.parent / state_name).write_text(json.dumps(state, indent=2))
            return
        if self.files:
            tag = f"{self.source}-{self.stamps['month']}"
            self.ensure_release(tag, f"Snapshots of `{self.source}` fetched in {self.stamps['month']} (UTC). "
                                     f"Each snapshot is a set of assets sharing one timestamp plus a `_meta.json`. "
                                     f"See archiver/README.md.")
            self.gh("release", "upload", tag, *map(str, self.files))
        self.ensure_release(STATE_TAG, "Archiver bookkeeping: the last fingerprint seen per source. Not data.")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / state_name
            p.write_text(json.dumps(state, indent=2))
            self.gh("release", "upload", STATE_TAG, str(p), "--clobber")


# ---------------------------------------------------------------- sources


def _sala_cut(text: str) -> dt.datetime:
    date = _one_match(r"Corte diario: (\d{2}-\d{2}-\d{4})", text)
    check(_one_match(r"Fecha de corte (\d{2}-\d{2}-\d{4})", text) == date, "sala-diaria: conflicting cut dates")
    hour = _one_match(r"Hora de corte \(Perú\) (\d{2}:\d{2})", text)
    try:
        return dt.datetime.strptime(f"{date} {hour}", "%d-%m-%Y %H:%M").replace(tzinfo=LIMA)
    except ValueError as exc:
        raise ArchiveError(f"sala-diaria: invalid cut {date} {hour}") from exc


def _read_sala_cut(*, timeout: int = 120) -> dt.datetime:
    return _sala_cut(_page_text(SALA_DIARIA_URL, timeout=timeout))


def _validate_sala(name: str, body: bytes) -> tuple[int, dict]:
    """Return the row count and national totals for comparison across the six views."""
    import openpyxl

    try:
        with closing(openpyxl.load_workbook(io.BytesIO(body), read_only=True)) as book:
            header, *rows = book.active.values
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise ArchiveError(f"sala-diaria: invalid workbook {name}") from exc
    check(rows and all(len(row) == len(header) for row in rows), f"sala-diaria: empty or ragged {name}")

    def check_split(start, end):
        for row in rows:
            counts = row[start:end + 1]
            check(all(type(v) is int and v >= 0 for v in counts) and sum(counts[:-1]) == counts[-1],
                  f"sala-diaria: invalid counts in {name}")

    if name == "tbl_dep":
        check(header[1:5] == ("DIRIS/GERESA/DIRESA", "Confirmados", "Probables", "Total de casos")
              and header[7:10] == ("En investigación", "Relacionados a dengue", "Total de fallecidos") and rows[-1][1] == "TOTAL",
              "sala-diaria: expected national indicators")
        check_split(2, 4)
        check_split(7, 9)
        columns = {"cases": 4, "deaths": 9}
    elif name == "tbl_dis":
        check(header[:9] == ("Departamento", "Provincia", "Distrito", "Sin signos de alarma",
                             "Con signos de alarma", "Grave", "Casos**", "Incidencia** x100mil", "Fallecidos***"),
              "sala-diaria: expected district indicators and clinical forms")
        check_split(3, 6)
        columns = {"cases": 6, "deaths": 8}
    elif name in ("casos_sem", "def_sem"):
        weeks = [str(w) for w in header[1:-1]]
        check(header[0] == "Departamento" and header[-1] == "Total" and rows[-1][0] == "Total"
              and weeks and set(weeks) <= {str(n) for n in range(1, 54)}
              and len(set(weeks)) == len(weeks), f"sala-diaria: invalid weekly matrix {name}")
        check_split(1, len(header) - 1)
        columns = {"cases" if name == "casos_sem" else "deaths": -1}
    else:
        cases = name == "edad_sexo_casos"
        split = ("Confirmados", "Probables") if cases else ("Fallecido por dengue", "En investigación")
        if header[:5] != ("Dimensión", "Categoría", *split, "Total"):
            raise WrongExport(f"sala-diaria: unexpected age and sex selection for {name}")
        check({r[0] for r in rows} == {"Curso de vida", "Sexo"}, f"sala-diaria: missing dimension in {name}")
        check_split(2, 4)
        columns = {"cases" if cases else "deaths": 4}

    totals = {}
    for outcome, i in columns.items():
        check(all(type(r[i]) is int and r[i] >= 0 for r in rows), f"sala-diaria: invalid {outcome} in {name}")
        if name == "tbl_dis":
            total = sum(r[i] for r in rows)
        elif name.startswith("edad_sexo"):
            total = sum(r[i] for r in rows if r[0] == "Sexo")
            check(total == sum(r[i] for r in rows if r[0] == "Curso de vida"), f"sala-diaria: margins differ in {name}")
        else:
            total = rows[-1][i]
            check(len(rows) > 1 and total == sum(r[i] for r in rows[:-1]), f"sala-diaria: bad total in {name}")
        totals[outcome] = total
    return len(rows), totals


def _download_sala(store: Store, cut: dt.datetime) -> None:
    from playwright.sync_api import sync_playwright

    deadline = time.monotonic() + 15 * 60
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=UA_IDENTIFIED)

        def connect():
            page.goto(SALA_DIARIA_URL, wait_until="domcontentloaded", timeout=_remaining_ms(deadline, 180))
            page.wait_for_function("window.Shiny?.shinyapp?.config?.sessionId && Shiny.shinyapp.isConnected()",
                                   timeout=_remaining_ms(deadline, 180))
            _wait_idle(page, deadline=deadline)
            check(_sala_cut(_html_text(page.content())) == cut, "sala-diaria: session opened on another cut")

        _retry_shiny("sala-diaria connect", deadline, connect)
        totals = {}

        def fetch(name, tab, link):
            selector = f'a[data-value="{tab}"]' if tab else 'label[for="tab-edad_tipo2"]'
            page.click(selector, timeout=_remaining_ms(deadline, 30))
            _wait_idle(page, deadline=deadline)
            anchor = page.locator(f'#tab-dl_{link}[href*="/download/"]')
            url = anchor.evaluate("e => e.href", timeout=_remaining_ms(deadline, 90))
            response = page.request.get(url, timeout=_remaining_ms(deadline, 180))
            check(response.status == 200 and "spreadsheetml" in response.headers.get("content-type", ""),
                  f"sala-diaria: expected xlsx for {name}, HTTP {response.status}")
            body = response.body()
            rows, counts = _validate_sala(name, body)
            check(page.evaluate(JS_INPUT, "tab-sel_enf") == "DENGUE"
                  and page.evaluate(JS_INPUT, "tab-sel_ambito") == "DEP"
                  and page.evaluate(JS_INPUT, "tab-sel_dep") == "TODOS", "sala-diaria: expected national dengue")
            for key, value in counts.items():
                check(totals.setdefault(key, value) == value, f"sala-diaria: {key} disagree in {name}")
            store.add(name + ".xlsx", body, {"download": "tab-dl_" + link, "rows": rows})

        for name, tab in [("tbl_dep", "Indicadores"), ("tbl_dis", "Por distrito"),
                          ("casos_sem", "Matrices semanales"), ("def_sem", "def_sem"),
                          ("edad_sexo_casos", "Edad y sexo"), ("edad_sexo_def", None)]:
            link = "tbl_edad_sexo" if name.startswith("edad_sexo") else name
            _retry_shiny(f"sala-diaria {name}", deadline, lambda: fetch(name, tab, link))
        browser.close()


def sala_diaria(store: Store) -> dict:
    state = store.load_state()
    cut = _read_sala_cut()
    summary = {"fecha_corte": cut.date().isoformat(), "cut_at_lima": cut.isoformat()}
    if state.get("cut_at_lima") == cut.isoformat():
        store.commit(state, {})
        return {"changed": False, **summary}
    _download_sala(store, cut)
    check(_read_sala_cut() == cut, "sala-diaria: cut changed during capture")
    completed = now_stamps()["fetched_at_utc"]
    store.stamps.update(completed_at_utc=completed)
    summary.update(url=SALA_DIARIA_URL, exports=len(store.records))
    store.commit({**summary, "completed_at_utc": completed}, summary)
    return {"changed": True, **summary}


def datosabiertos(store: Store) -> dict:
    """National case file: save the package metadata and any CSV whose fingerprint changed."""
    state = store.load_state()
    status, h, body = http(DATOSABIERTOS_PACKAGE, UA_BROWSER)
    check(status == 200, f"datosabiertos package_show: HTTP {status}")
    pkg = json.loads(body)
    check(pkg.get("success") is True, "datosabiertos package_show: success is not true")
    result = pkg["result"][0] if isinstance(pkg["result"], list) else pkg["result"]
    resources = [r for r in result.get("resources", []) if str(r.get("url", "")).lower().endswith(".csv")]
    check(resources, "datosabiertos: package lists no CSV resource")

    new_state = {"package_sha256": sha256(body), "resources": dict(state.get("resources", {}))}
    if new_state["package_sha256"] != state.get("package_sha256"):
        store.add("package_show.json", body, {"url": DATOSABIERTOS_PACKAGE})

    changed = []
    for res in resources:
        url = res["url"]
        status, h, _ = http(url, UA_BROWSER, method="HEAD")
        check(status == 200, f"datosabiertos HEAD {url}: HTTP {status}")
        fp = {"content_length": header(h, "Content-Length"), "last_modified": header(h, "Last-Modified")}
        old = state.get("resources", {}).get(url, {})
        if {k: old.get(k) for k in fp} == fp:
            continue
        status, h, csv = http(url, UA_BROWSER, timeout=900)
        check(status == 200, f"datosabiertos GET {url}: HTTP {status}")
        check_complete(csv, h, url)
        head = csv[:4096].decode("utf-8-sig", errors="replace").lower()
        for col in ("ubigeo", "ano", "semana"):
            check(col in head.splitlines()[0], f"datosabiertos {url}: header lacks '{col}'")
        rows = csv.count(b"\n")
        check(rows > 100_000, f"datosabiertos {url}: only {rows} lines")
        digest = sha256(csv)
        if digest != old.get("sha256"):
            store.add(Path(url).name, csv, {"url": url, "resource_id": res.get("id"), **fp, "lines": rows},
                      compress=True)
            changed.append(Path(url).name)
        new_state["resources"][url] = {**fp, "sha256": digest}
    store.commit(new_state, {"csv_changed": changed})
    return {"changed": bool(store.records), "csv_changed": changed}


def _pdf_date(v) -> str | None:
    """PDF info date (D:YYYYMMDDHHmmSS-05'00') to ISO 8601, or None."""
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})(\d{2})?(\d{2})?(\d{2})?(Z|[+-]\d{2}'?\d{2}'?)?", str(v or ""))
    if not m:
        return None
    y, mo, d, hh, mi, ss, tz = m.groups()
    tz = "+00:00" if tz in (None, "Z") else f"{tz[:3]}:{tz[-3:-1] if tz.endswith(chr(39)) else tz[-2:]}"
    return f"{y}-{mo}-{d}T{hh or '00'}:{mi or '00'}:{ss or '00'}{tz}"


def pdf_facts(pdf: bytes) -> dict:
    """What a Sala PDF says about itself: its info dates, the epi-week it reports, any printed cut."""
    import logging

    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    r = PdfReader(io.BytesIO(pdf))
    info = r.metadata or {}
    printed_se, weeks, cuts, unreadable = None, {}, set(), 0
    for i, page in enumerate(r.pages):
        try:
            text = page.extract_text() or ""
        except Exception:  # one broken page must not lose the rest
            unreadable += 1
            continue
        if printed_se is None and (m := re.search(r"Corte\s+Hasta\s+la\s+SE\s*(\d{1,2})\b", text)):
            printed_se = int(m.group(1))
        for m in re.finditer(r"\bSE\s*(\d{1,2})\s*-\s*(20\d\d)\b", text):
            weeks[m.groups()] = weeks.get(m.groups(), 0) + 1
        for m in re.finditer(r"Corte\s+al\s+(\d{1,2})/(\d{1,2})/(20\d\d)(?:\s*H?\s*:?\s*(\d{1,2}):(\d{2}))?", text):
            d, mo, y, hh, mi = m.groups()
            cuts.add(f"{y}-{int(mo):02d}-{int(d):02d}" + (f"T{int(hh):02d}:{mi}:00-05:00" if hh else ""))
    # the reported week: the "Corte Hasta la SE" cover line, with its year from the "SE nn - yyyy" labels
    ranked = sorted(weeks.items(), key=lambda kv: -kv[1])
    if printed_se is None and ranked:
        printed_se = int(ranked[0][0][0])
    year = next((int(y) for (w, y), _ in ranked if int(w) == printed_se), None)
    return {"pages": len(r.pages), "pages_unreadable": unreadable,
            "pdf_created": _pdf_date(info.get("/CreationDate")), "pdf_modified": _pdf_date(info.get("/ModDate")),
            "printed_epi_week": f"{year}-SE{printed_se:02d}" if year and printed_se else None,
            "printed_cuts": sorted(cuts), "pdf_error": None}


def _sala_pdf_head(year: int, w: int, *, timeout: int = 300) -> tuple[str, int, dict]:
    """HEAD one week's PDF without following redirects: a missing week answers 302 to the portal home."""
    for label in dict.fromkeys([f"{w:02d}", str(w)]):  # early weeks may be SE1 or SE01
        url = SALA_PDF_URL.format(year=year, week=label)
        status, h, _ = http(url, UA_IDENTIFIED, method="HEAD", follow_redirects=False, timeout=timeout)
        if status == 200:
            return url, status, h
    if status in (301, 302, 303, 307, 308):
        # anything but the portal home could be the PDF moving house: stop and look
        loc = header(h, "Location") or ""
        check(re.fullmatch(r"https?://www\.dge\.gob\.pe/portalnuevo/?", loc) is not None,
              f"sala_pdf HEAD {url}: HTTP {status} to {loc!r}, not the portal home")
    else:
        check(status == 404, f"sala_pdf HEAD {url}: HTTP {status}")
    return url, status, h


def _sala_pdf_get(url: str, tries: int = 3) -> tuple[bytes, dict]:
    """GET and check one PDF, then read its facts. Retries: the server is slow (~175 KB/s per stream)."""
    for attempt in range(1, tries + 1):
        try:
            status, h, pdf = http(url, UA_IDENTIFIED, timeout=900, follow_redirects=False)
            check(status == 200, f"sala_pdf GET {url}: HTTP {status}")
            check_complete(pdf, h, url)
            check(pdf.startswith(b"%PDF"), f"sala_pdf {url}: not a PDF")
            break
        except ArchiveError:
            if attempt == tries:
                raise
            time.sleep(30 * attempt)
    try:
        return pdf, pdf_facts(pdf)
    except Exception as e:  # a PDF pypdf can't read is still archived, with its facts left blank
        return pdf, {k: None for k in PDF_FACTS} | {"pdf_error": f"{type(e).__name__}: {e}"[:200]}


def sala_pdf(store: Store, years: tuple[int, int] | None = None) -> dict:
    """Weekly Sala Situacional dengue PDF: fetch weeks not yet held, or whose Last-Modified moved.

    Daily, it checks the last six epi-weeks. With `years`, it walks every week of those years
    instead (a backfill, four downloads at a time) and adds a manifest of every week: held or
    missing, what the PDF says about itself, and its available_at.
    """
    state = store.load_state()
    held = state.get("weeks", {})
    today = dt.datetime.now(LIMA).date()
    if years:
        current = epi_week(today)
        weeks = [(y, w) for y in range(years[0], years[1] + 1) for w in range(1, 54) if (y, w) < current]
    else:
        weeks = sorted({epi_week(today - dt.timedelta(weeks=k)) for k in range(6)})  # crosses year ends

    def visit(yw: tuple[int, int]) -> tuple[dict, bytes | None]:
        key = f"{yw[0]}-SE{yw[1]:02d}"
        url, status, h = _sala_pdf_head(*yw)
        lm = header(h, "Last-Modified") if status == 200 else None
        row = {"epi_week": key, "url": url, "http_status": status, "last_modified": lm, "held": status == 200}
        if status != 200:
            return row, None
        if held.get(key, {}).get("last_modified") == lm:
            return {**row, "sha256": held[key].get("sha256"), "asset": "held before this run"}, None
        pdf, facts = _sala_pdf_get(url)
        time.sleep(2)
        return {**row, **facts}, pdf

    fetched, rows = [], []
    with ThreadPoolExecutor(max_workers=4 if years else 1) as pool:
        for fut in as_completed([pool.submit(visit, yw) for yw in weeks]):
            row, pdf = fut.result()
            if pdf is not None:
                store.add(f"{row['epi_week']}_dengue.pdf", pdf,
                          {k: row[k] for k in ("url", "last_modified", "epi_week", *PDF_FACTS)})
                row |= {"asset": store.records[-1]["asset"], "bytes": len(pdf), "sha256": sha256(pdf)}
                held[row["epi_week"]] = {"last_modified": row["last_modified"], "sha256": row["sha256"]}
                fetched.append(row["epi_week"])
                print(f"sala_pdf {row['epi_week']}: {row['pages']} pages, printed {row['printed_epi_week']}, "
                      f"created {row['pdf_created']}" + (f", unreadable: {row['pdf_error']}" if row["pdf_error"] else ""),
                      file=sys.stderr)
            rows.append(row)
    rows.sort(key=lambda r: r["epi_week"])
    fetched.sort()
    summary = {"fetched": fetched, "checked_through": f"{weeks[-1][0]}-SE{weeks[-1][1]:02d}"}
    if years:
        manifest, calibration = sala_pdf_manifest(rows)
        store.add_text("backfill_manifest.csv", manifest)
        summary |= {"backfill_years": list(years), "weeks_checked": len(rows),
                    "weeks_missing": [r["epi_week"] for r in rows if not r["held"]],
                    "available_at_calibration": calibration}
    store.commit({"weeks": held}, summary)
    return {"changed": bool(fetched), "fetched": fetched}


PDF_FACTS = ("pages", "pages_unreadable", "pdf_created", "pdf_modified", "printed_epi_week", "printed_cuts",
             "pdf_error")
MANIFEST_FIELDS = ["epi_week", "held", "http_status", "url", "asset", "bytes", "sha256", "last_modified",
                   "pdf_created", "pdf_modified", "printed_epi_week", "printed_matches_path", "printed_cuts",
                   "pages", "pages_unreadable", "pdf_error", "available_at", "available_at_basis", "available_at_imputed"]


def _week_closes(key: str) -> dt.datetime:
    """The first moment after an epi-week ("2023-SE19"): Sunday 00:00 Lima."""
    year, w = int(key[:4]), int(key[-2:])
    return dt.datetime.combine(epi_week_start(year) + dt.timedelta(weeks=w), dt.time(), LIMA)


def sala_pdf_available_at(rows: list[dict]) -> tuple[dict, dict]:
    """available_at for each PDF fetched in a backfill, and the calibration behind it.

    The server's Last-Modified is the publication time only when it is trusted: no other PDF
    shares its day (bulk re-uploads do: 258 files on 2025-04-29) and it is not before the PDF's
    own CreationDate. Otherwise available_at is imputed as CreationDate (or ModDate) plus the
    largest upload lag seen among trusted PDFs, never before the reported week closes or any
    printed cut. The largest lag, not a typical one: a late available_at costs a week of
    freshness, an early one leaks a value the forecaster could not have had.
    """
    new = [r for r in rows if r.get("bytes") is not None]  # fetched in this run
    lm = {r["epi_week"]: parsedate_to_datetime(r["last_modified"]) for r in new if r.get("last_modified")}
    per_day: dict[dt.date, int] = {}
    for t in lm.values():
        per_day[t.date()] = per_day.get(t.date(), 0) + 1

    def made(r: dict) -> tuple[dt.datetime | None, str | None]:
        for k in ("pdf_created", "pdf_modified"):
            if r.get(k):
                return dt.datetime.fromisoformat(r[k]), k
        return None, None

    trusted, lags_made, lags_week = set(), [], []
    for r in new:
        t, (m, _) = lm.get(r["epi_week"]), made(r)
        if t and m and per_day[t.date()] == 1 and t >= m - dt.timedelta(hours=1):
            trusted.add(r["epi_week"])
            lags_made.append(t - m)
            lags_week.append(t - _week_closes(r.get("printed_epi_week") or r["epi_week"]))
    check(len(trusted) >= 10, f"sala_pdf backfill: only {len(trusted)} PDFs with a trusted Last-Modified")
    margin_made, margin_week = max(lags_made), max(lags_week)

    out = {}
    for r in new:
        key = r["epi_week"]
        if key in trusted:
            out[key] = (lm[key].isoformat(), "server_last_modified", False)
            continue
        floor = [_week_closes(r.get("printed_epi_week") or key)]
        floor += [dt.datetime.fromisoformat(c if "T" in c else c + "T00:00:00-05:00") for c in r.get("printed_cuts") or []]
        m, basis = made(r)
        if m:
            out[key] = (max([m + margin_made, *floor]).isoformat(), f"{basis}+max_lag", True)
        else:
            out[key] = ((max(floor) + margin_week).isoformat(), "week_close+max_lag", True)

    def hours(ds: list[dt.timedelta]) -> dict:
        h = sorted(round(d.total_seconds() / 3600, 1) for d in ds)
        return {"n": len(h), "min": h[0], "median": h[len(h) // 2], "max": h[-1]}

    calibration = {"trusted_weeks": sorted(trusted), "lag_from_pdf_date_hours": hours(lags_made),
                   "lag_from_week_close_hours": hours(lags_week)}
    return out, calibration


def sala_pdf_manifest(rows: list[dict]) -> tuple[str, dict]:
    dates, calibration = sala_pdf_available_at(rows)
    out = io.StringIO()
    w = csv.DictWriter(out, MANIFEST_FIELDS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        r = dict(r)
        if r.get("printed_epi_week"):
            r["printed_matches_path"] = r["printed_epi_week"] == r["epi_week"]
        r["printed_cuts"] = ";".join(r.get("printed_cuts") or [])
        if r["epi_week"] in dates:
            r["available_at"], r["available_at_basis"], r["available_at_imputed"] = dates[r["epi_week"]]
        w.writerow(r)
    return out.getvalue(), calibration


# Observatorio: an R Shiny app. The export only exists inside a live session, so a
# headless browser sets the inputs, presses the button, and fetches the download URL.

JS_SET_SELECT = """([id, v]) => { const el = document.getElementById(id);
  if (el.selectize) el.selectize.setValue(v); else { el.value = v; el.dispatchEvent(new Event('change')); } }"""
JS_INPUT = "id => Shiny.shinyapp.$inputValues[id]"


class ShinyTimeout(ArchiveError):
    """Shiny stayed busy past the idle timeout."""


def _remaining_ms(deadline: float, limit_seconds: int) -> int:
    remaining = int((deadline - time.monotonic()) * 1000)
    check(remaining > 0, "Shiny download time budget exhausted")
    return min(remaining, limit_seconds * 1000)


def _retry_shiny(label: str, deadline: float, operation):
    from playwright.sync_api import Error, TimeoutError as PlaywrightTimeout

    for delay in (5, 10, None):
        check(time.monotonic() < deadline, "Shiny download time budget exhausted")
        try:
            return operation()
        except (WrongExport, ShinyTimeout, ConnectionResetError, Error) as exc:
            if isinstance(exc, Error) and not isinstance(exc, PlaywrightTimeout):
                if not re.search(r"ECONNRESET|ERR_CONNECTION_RESET|Timeout \d+ms exceeded", str(exc)):
                    raise
            if delay is None or time.monotonic() + delay >= deadline:
                raise
            reason = str(exc).partition("\n")[0] or type(exc).__name__
            print(f"{label}: {reason} (retry in {delay}s)", file=sys.stderr)
            time.sleep(delay)


def _wait_idle(page, settle: float = 1.5, *, deadline: float = float("inf")) -> None:
    end = min(deadline, time.monotonic() + 180)
    calm = None
    while time.monotonic() < end:
        if page.evaluate("document.documentElement.classList.contains('shiny-busy')"):
            calm = None
        elif calm is None:
            calm = time.monotonic()
        elif time.monotonic() - calm >= settle:
            return
        time.sleep(0.25)
    raise ShinyTimeout("Shiny never went idle")


def _set_inputs(page, wanted: dict, deadline: float) -> None:
    """Set inputs and re-check until they hold: the server sometimes resets the department late."""
    for _ in range(6):
        for id_, v in wanted.items():
            if page.evaluate(JS_INPUT, id_) != v:
                if id_.endswith("sel_ano"):
                    page.evaluate("([id, v]) => { $('#' + id).data('ionRangeSlider').update({from: v[0], to: v[1]}); $('#' + id).trigger('change'); }",
                                  [id_, v])
                else:
                    page.evaluate(JS_SET_SELECT, [id_, v])
                _wait_idle(page, deadline=deadline)
        _wait_idle(page, settle=2.5, deadline=deadline)
        if all(page.evaluate(JS_INPUT, k) == v for k, v in wanted.items()):
            return
    got = {k: page.evaluate(JS_INPUT, k) for k in wanted}
    raise ArchiveError(f"observatorio: inputs would not hold: wanted {wanted}, got {got}")


@dataclass(frozen=True)
class Cut:
    fecha_corte: dt.date
    actualizacion: dt.date
    cut_epi_year: int
    cut_epi_week: int

    @property
    def week(self) -> tuple[int, int]:
        return self.cut_epi_year, self.cut_epi_week

    def metadata(self) -> dict:
        return {"semana_corte": self.cut_epi_week, "cut_epi_year": self.cut_epi_year,
                "cut_epi_week": self.cut_epi_week, "fecha_corte": self.fecha_corte.isoformat(),
                "actualizacion": self.actualizacion.isoformat(), "published_on": self.actualizacion.isoformat()}


def _html_text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def _page_text(url: str, *, timeout: int = 120) -> str:
    status, headers, body = http(url, UA_IDENTIFIED, headers={"Cache-Control": "no-cache"}, timeout=timeout)
    check(status == 200, f"{url}: HTTP {status}")
    check_complete(body, headers, url)
    return _html_text(body.decode("utf-8", errors="replace"))


def _one_match(pattern: str, text: str) -> str:
    values = set(re.findall(pattern, text))
    check(len(values) == 1, f"expected one distinct value for {pattern!r}, got {sorted(values)}")
    return values.pop()


def _parse_cut(text: str) -> Cut:
    date_pattern = r"(\d{2}-\d{2}-\d{4})"
    try:
        fecha = dt.datetime.strptime(_one_match("Fecha de corte: " + date_pattern, text), "%d-%m-%Y").date()
        updated = dt.datetime.strptime(_one_match("Actualización: " + date_pattern, text), "%d-%m-%Y").date()
    except ValueError as exc:
        raise ArchiveError(f"observatorio: invalid cut or publication date: {exc}") from exc
    year, week = epi_week(fecha)
    semana = int(_one_match(r"Semana de corte (\d{1,2})\b", text))
    paired = int(_one_match(r"Fecha de corte: [\d-]+ \(SE ?(\d{1,2})\)", text))
    check(week == semana == paired, f"observatorio: {fecha} gives {year}-SE{week}, page says {semana}/{paired}")
    return Cut(fecha, updated, year, week)


def _recent_snapshot(state: dict, cut: Cut, now: dt.datetime) -> bool:
    # Legacy state has no verified cut date. Capture once to establish its fingerprint.
    last = state.get("captured_at_utc")
    key = ("cut_epi_year", "cut_epi_week", "fecha_corte")
    return bool(last and state.get("all_departments")
                and tuple(state.get(k) for k in key) == (*cut.week, cut.fecha_corte.isoformat())
                and dt.timedelta(0) <= now - dt.datetime.fromisoformat(last) < dt.timedelta(days=7))


def _validate_observatorio(xlsx: bytes, depa: str, case_class: str, cut: Cut,
                           cells: dict | None = None) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True)
    if "Distrito" not in wb.sheetnames:
        raise WrongExport(f"observatorio {depa}/{case_class}: no Distrito sheet ({wb.sheetnames})")
    rows = wb["Distrito"].iter_rows(values_only=True)
    hdr = list(next(rows))
    for col in ("Departamento", "UBIGEO", "Ano", "Semana", "Tipo caso", "Casos"):
        check(col in hdr, f"observatorio {depa}/{case_class}: Distrito sheet lacks {col}")
    ix = {c: hdr.index(c) for c in hdr}
    per_district: dict[str, int] = {}
    years, last_reported, n = set(), None, 0
    for r in rows:
        n += 1
        ub, tipo = str(r[ix["UBIGEO"]]), r[ix["Tipo caso"]]
        check(re.fullmatch(r"\d{6}", ub) is not None, f"observatorio {depa}: bad UBIGEO {ub!r}")
        raw_year, raw_week = r[ix["Ano"]], r[ix["Semana"]]
        check(all(str(v).isdecimal() or (isinstance(v, float) and v.is_integer()) for v in (raw_year, raw_week)),
              f"observatorio {depa}: invalid Ano/Semana ({raw_year!r}, {raw_week!r}) at {ub}")
        wk = (int(raw_year), int(raw_week))
        check(1 <= wk[1] <= 53, f"observatorio {depa}: invalid Ano/Semana {wk} at {ub}")
        count = r[ix["Casos"]]
        if isinstance(count, float) and count.is_integer():
            count = int(count)
        check(type(count) is int and count >= 0, f"observatorio {depa}: invalid Casos {count!r} at {ub}/{wk}")
        blank = tipo is None or str(tipo).strip().upper() in ("", "NULL", "NONE")
        check(count == 0 or not blank, f"observatorio {depa}: positive Casos with blank Tipo caso at {ub}/{wk}")
        check(blank or wk <= cut.week, f"observatorio {depa}: Tipo caso beyond cut {cut.week} at {ub}/{wk}")
        if not blank and tipo != case_class:
            raise WrongExport(f"observatorio {depa}: Tipo caso {tipo!r} in a {case_class} export")
        if r[ix["Departamento"]] != depa:
            raise WrongExport(f"observatorio {depa}: row for {r[ix['Departamento']]!r}")
        if cells is not None and wk[0] == cut.cut_epi_year and wk <= cut.week:
            key = (ub, wk[1])
            check(key not in cells, f"observatorio {depa}/{case_class}: duplicate {key}")
            cells[key] = count
        per_district[ub] = per_district.get(ub, 0) + 1
        years.add(wk[0])
        if not blank:
            last_reported = max(last_reported or wk, wk)
    check(n > 0 and per_district, f"observatorio {depa}/{case_class}: empty Distrito sheet")
    check(len(set(per_district.values())) == 1,
          f"observatorio {depa}/{case_class}: districts have unequal week counts")
    return {"districts": len(per_district), "rows": n, "years": [min(years), max(years)],
            "last_week_with_tipo": f"{last_reported[0]}-SE{last_reported[1]:02d}" if last_reported else None}


def _compare_totals(depa: str, cells: dict, cut: Cut) -> dict:
    confirmed, probable, total = (cells[k] for k in ("CONFIRMADO", "PROBABLE", "TOTAL"))
    check(confirmed.keys() == probable.keys() == total.keys(), f"{depa}: district/epi-week keys differ")
    districts = {ub for ub, week in total}
    check(bool(districts) and len(total) == len(districts) * cut.cut_epi_week and
          all(1 <= week <= cut.cut_epi_week for ub, week in total), f"{depa}: incomplete epi-week coverage")
    if depa in PILOT_DEPARTMENT_DISTRICT_COUNTS:
        check(len(districts) == PILOT_DEPARTMENT_DISTRICT_COUNTS[depa], f"{depa}: found {len(districts)} pilot districts")
    residuals = []
    for key, count in sorted(total.items()):
        difference = count - confirmed[key] - probable[key]
        if difference:
            ub, week = key
            residuals.append({"ubigeo": ub, "epi_week": week, "total": count, "confirmed": confirmed[key],
                              "probable": probable[key], "residual": difference})
    return {"districts": len(districts), "cells": len(total), "confirmed": sum(confirmed.values()),
            "probable": sum(probable.values()), "total": sum(total.values()), "residuals": residuals}


def observatorio(store: Store, departments: list[str] | None, force: bool, *, check_total: bool = False) -> dict:
    state = store.load_state()
    cut = _parse_cut(_page_text(OBSERVATORIO_URL))
    if not check_total and not force and _recent_snapshot(state, cut, dt.datetime.now(dt.UTC)):
        store.commit(state, {})
        return {"changed": False, **cut.metadata()}

    depas, slider, exports, comparisons = _download_observatorio(store, departments, cut, check_total)
    after = _parse_cut(_page_text(OBSERVATORIO_URL))
    check(after == cut, f"observatorio: cut changed during capture: {cut} -> {after}; retry the whole capture")
    completed = now_stamps()["fetched_at_utc"]
    store.stamps.update(completed_at_utc=completed)
    summary = {**cut.metadata(), "exports": exports, "slider_years": slider}
    if check_total:
        summary["total_check"] = comparisons
        if any(result["residuals"] for result in comparisons.values()):
            store.add_text("total-check.json", json.dumps(summary, indent=2))
            raise ArchiveError(f"TOTAL differs from the case classes; see {store.files[-1]}")
        state = {**cut.metadata(), "completed_at_utc": completed}
    elif departments:
        state = {**state, "last_subset": {**summary, "completed_at_utc": completed}}
    else:
        # Keep the first national snapshot of each cut for Check B, even after a heartbeat.
        snapshots = state.get("snapshots", {})
        snapshots.setdefault(summary["fecha_corte"], store.stamps["stamp"])
        state = {**cut.metadata(), "captured_at_utc": completed, "completed_at_utc": completed,
                 "all_departments": True, "departments": depas, "snapshots": snapshots}
    store.commit(state, summary)
    return {"changed": True, **summary}


def _connect_observatorio(page, cut: Cut, deadline: float) -> None:
    def connect():
        page.goto(OBSERVATORIO_URL, wait_until="domcontentloaded", timeout=_remaining_ms(deadline, 180))
        page.wait_for_function("window.Shiny?.shinyapp?.config?.sessionId && Shiny.shinyapp.isConnected()",
                               timeout=_remaining_ms(deadline, 180))
        _wait_idle(page, deadline=deadline)
        page.evaluate("document.querySelector('a[data-value=\"tendencias\"]').click()")
        _wait_idle(page, deadline=deadline)
        check(_parse_cut(_html_text(page.content())) == cut,
              "observatorio: Shiny session opened on another cut")

    _retry_shiny("observatorio connect", deadline, connect)


def _fetch_observatorio(page, url, depa, case_class, slider, cut, check_total, deadline):
    wanted = {"tendencias-sel_enfermedad": "dengue", "tendencias-sel_tipodx": case_class,
              "tendencias-sel_depa": depa, "tendencias-sel_ano": slider}

    def fetch():
        _set_inputs(page, wanted, deadline)
        page.click("#tendencias-btn_zona", timeout=_remaining_ms(deadline, 30))
        _wait_idle(page, settle=2.5, deadline=deadline)
        r = page.request.get(url, timeout=_remaining_ms(deadline, 300))
        body = r.body()
        check(r.status == 200, f"observatorio {depa}/{case_class}: HTTP {r.status}")
        check("spreadsheetml" in (r.headers.get("content-type") or ""),
              f"observatorio {depa}/{case_class}: content-type {r.headers.get('content-type')}")
        counts = {} if check_total else None
        info = _validate_observatorio(body, depa, case_class, cut, counts)
        if info["years"] != slider or any(page.evaluate(JS_INPUT, k) != v for k, v in wanted.items()):
            raise WrongExport(f"observatorio: export does not match {wanted}: {info}")
        return body, info, counts

    return _retry_shiny(f"observatorio {depa}/{case_class}", deadline, fetch)


def _download_observatorio(store: Store, departments: list[str] | None, cut: Cut, check_total: bool):
    from playwright.sync_api import sync_playwright

    # The jobs have 60 and 30 minutes respectively, including setup and publication.
    deadline = time.monotonic() + (20 if check_total and departments else 45) * 60
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(user_agent=UA_IDENTIFIED)
        _connect_observatorio(page, cut, deadline)
        options = page.evaluate("Object.keys(document.getElementById('tendencias-sel_depa').selectize.options)")
        depas = departments or [d for d in options if d != "NACIONAL"]
        if not departments:
            check(len(set(depas) - {"LIMA REGION", "LIMA METROPOLITANA"}) == 25,
                  f"observatorio: incomplete national department list {depas}")
        if check_total and not departments:
            depas = [d for d in depas if d not in ("LIMA REGION", "LIMA METROPOLITANA")]
        check(depas and all(d in options and d != "NACIONAL" for d in depas), f"observatorio: unknown department in {depas}")
        slider = page.evaluate("[...['data-min','data-max']].map(a => +document.getElementById('tendencias-sel_ano').getAttribute(a))")
        sid = page.evaluate("Shiny.shinyapp.config.sessionId")
        if check_total:
            check(slider[0] <= cut.cut_epi_year <= slider[1], "cut epi-year outside the year slider")
            slider = [cut.cut_epi_year, cut.cut_epi_year]
        url = f"{OBSERVATORIO_URL}session/{sid}/download/tendencias-down_climasalud?w="
        comparisons = {}
        exports = 0
        max_reported_week: tuple[int, int] | None = None
        case_classes = [*OBSERVATORIO_CASE_CLASSES, "TOTAL"] if check_total else OBSERVATORIO_CASE_CLASSES
        for depa in depas:
            cells = {}
            for case_class in case_classes:
                body, info, counts = _fetch_observatorio(page, url, depa, case_class, slider, cut, check_total, deadline)
                if check_total:
                    cells[case_class] = counts
                if info["last_week_with_tipo"]:
                    y_s, w_s = info["last_week_with_tipo"].split("-SE")
                    wk_seen = (int(y_s), int(w_s))
                    max_reported_week = max(max_reported_week or wk_seen, wk_seen)
                slug = re.sub(r"[^a-z0-9]+", "-", depa.lower()).strip("-")
                store.add(f"{slug}_{case_class.lower()}.xlsx", body,
                          {"department": depa, "case_class": case_class, "semana_corte": cut.cut_epi_week, **info})
                exports += 1
                time.sleep(3)
            if check_total:
                comparisons[depa] = _compare_totals(depa, cells, cut)
        browser.close()
    if not departments and not check_total:
        check(max_reported_week == cut.week,
              f"observatorio: stale national export reached {max_reported_week}, expected cut {cut.week}")
    return depas, slider, exports, comparisons


CUT_LOG_TAG = "cut-log"
CUT_LOG_FIELDS = ["fetched_at_utc", "fetched_at_lima", "semana_corte", "fecha_corte", "fecha_corte_se",
                  "actualizacion", "actualizacion_indices", "actualizacion_tsm",
                  "sala_diaria_last_modified", "sala_diaria_etag", "sala_pdf_latest_week", "sala_pdf_last_modified",
                  "run", "sala_diaria_cut_at_lima"]


def _logged_cut(row: dict) -> Cut | None:
    """A failed read stays in the CSV, but cannot consume a change of cut."""
    try:
        day = dt.datetime.strptime(row["fecha_corte"], "%d-%m-%Y").date()
        updated = dt.datetime.strptime(row["actualizacion"], "%d-%m-%Y").date()
        year, week = epi_week(day)
        if int(row["semana_corte"]) == int(row["fecha_corte_se"]) == week:
            return Cut(day, updated, year, week)
    except (TypeError, ValueError):
        pass  # Missing dates and conflicting labels joined with "|" are diagnostic rows.
    return None


def _capture_status(store: Store, cut: Cut, history: list[dict]) -> tuple[bool, list[str]]:
    """Only a completed national capture clears the outstanding cut."""
    now = dt.datetime.fromisoformat(store.stamps["fetched_at_utc"])
    today = now.astimezone(LIMA).date()
    national = store.load_state("observatorio")
    captured = None
    if national.get("all_departments") and national.get("captured_at_utc") and national.get("fecha_corte"):
        captured = dt.date.fromisoformat(national["fecha_corte"])

    alerts = []
    due = False
    if captured is None or cut.fecha_corte > captured:
        # A later cut or an invalid read must not restart the 24-hour clock.
        first_seen = now
        for row in history:
            previous = _logged_cut(row)
            if previous is None or previous.fecha_corte > cut.fecha_corte:
                continue
            if captured is None and previous.fecha_corte != cut.fecha_corte:
                continue  # No dated baseline. Only count sightings of this cut.
            if captured is not None and previous.fecha_corte <= captured:
                continue
            first_seen = dt.datetime.fromisoformat(row["fetched_at_utc"])
            break
        if now - first_seen > dt.timedelta(hours=24):
            alerts.append(f"uncaptured for over 24h: live cut {cut.fecha_corte}, last national cut "
                          f"{captured or 'unknown'}, gap first seen {first_seen.isoformat()}, now {now.isoformat()}")

        # cut-log runs serially. Record the request separately from successful captures.
        last = store.load_state().get("requested_at_utc")
        due = not last or now - dt.datetime.fromisoformat(last) >= dt.timedelta(hours=1)
        if due:
            store.commit({"requested_at_utc": store.stamps["fetched_at_utc"]}, {})

    if today - cut.actualizacion > dt.timedelta(days=10):
        alerts.append(f"Actualización {cut.actualizacion} is over 10 days old on {today} in Lima "
                      f"(live cut {cut.fecha_corte})")
    return due, alerts


def cut_log(store: Store) -> dict:
    """Read the Observatorio's cut week from its plain HTML (no Shiny session) and append it to a log.

    The page's UI states "Semana de corte", "Fecha de corte" and "Actualización". Run every few
    hours, the log brackets when each weekly cut goes live. Record the printed Sala diaria cut
    and the newest Sala PDF alongside it. Compare the PDF's first appearance with its Last-Modified
    to check whether the server preserves the file time on upload.
    """
    text = _page_text(OBSERVATORIO_URL)

    def found(pattern: str) -> str | None:
        """All distinct matches, '|'-joined, so a page that disagrees with itself shows in the log."""
        vals = list(dict.fromkeys(re.findall(pattern, text)))
        return "|".join(vals) or None

    parse_error: ArchiveError | None = None
    cut: Cut | None = None
    try:
        cut = _parse_cut(text)
    except ArchiveError as exc:
        parse_error = exc

    # These probes help date other sources. Neither should block a new Observatorio capture.
    daily = None
    try:
        daily = _read_sala_cut(timeout=20).isoformat()
    except (ArchiveError, OSError) as exc:
        print(f"cut-log: Sala diaria unavailable: {exc}", file=sys.stderr)
    today = dt.datetime.now(LIMA).date()
    pdf_week, pdf_lm = None, None
    try:
        for k in range(4):  # newest first: this week back to three weeks ago
            year, w = epi_week(today - dt.timedelta(weeks=k))
            _, status, ph = _sala_pdf_head(year, w, timeout=20)
            if status == 200:
                pdf_week, pdf_lm = f"{year}-SE{w:02d}", header(ph, "Last-Modified")
                break
    except (ArchiveError, OSError) as exc:
        print(f"cut-log: Sala PDF unavailable: {exc}", file=sys.stderr)
    row = {"fetched_at_utc": store.stamps["fetched_at_utc"], "fetched_at_lima": store.stamps["fetched_at_lima"],
           "semana_corte": cut.cut_epi_week if cut else found(r"Semana de corte (\d{1,2})\b"),
           "fecha_corte": cut.fecha_corte.strftime("%d-%m-%Y") if cut else found(r"Fecha de corte: (\d{2}-\d{2}-\d{4})"),
           "fecha_corte_se": cut.cut_epi_week if cut else found(r"Fecha de corte: [\d-]+ \(SE ?(\d{1,2})\)"),
           "actualizacion": cut.actualizacion.strftime("%d-%m-%Y") if cut else found(r"Actualización: (\d{2}-\d{2}-\d{4})"),
           "actualizacion_indices": found(r"Actualización de Índices: (\d{2}-\d{2}-\d{4})"),
           "actualizacion_tsm": found(r"Actualización TSM: (\d{2}-\d{2}-\d{4})"),
           "sala_diaria_last_modified": None, "sala_diaria_etag": None, "sala_diaria_cut_at_lima": daily,
           "sala_pdf_latest_week": pdf_week, "sala_pdf_last_modified": pdf_lm,
           "run": os.environ.get("GITHUB_RUN_ID") or "local"}

    name = "cut-log.csv"
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / name
        if store.repo:
            store.ensure_release(CUT_LOG_TAG, "The Observatorio's cut week, read every two hours. "
                                              "One row per read. See archiver/README.md.")
            r = store.gh("release", "download", CUT_LOG_TAG, "-p", name, "-D", d, check_rc=False)
            # an empty release says "no assets to download", one without this file "no assets match"
            if r.returncode != 0 and not any(m in r.stderr.lower() for m in ("no assets match", "no assets to download")):
                raise ArchiveError(f"cut_log: cannot read {name}: {r.stderr.strip()}")
        else:
            path = store.staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
        history = []
        if path.exists():
            with path.open(newline="") as f:
                reader = csv.DictReader(f)
                # Static Sala diaria logs end at "run". Keep those rows and leave their new field blank.
                check(reader.fieldnames in (CUT_LOG_FIELDS, CUT_LOG_FIELDS[:-1]), f"cut_log: {name} has another header")
                history = list(reader)
        updated = path.with_suffix(".tmp")
        with updated.open("w", newline="") as f:
            w = csv.DictWriter(f, CUT_LOG_FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(history)
            w.writerow(row)
        updated.replace(path)
        if store.repo:
            store.gh("release", "upload", CUT_LOG_TAG, str(path), "--clobber")
    # Save the read before checking state. The workflow can dispatch even on a red run.
    due, alerts = _capture_status(store, cut, history) if cut else (False, [])
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as f:
            f.write(f"capture_due={str(due).lower()}\n")
    if parse_error is not None:
        raise parse_error
    if alerts:
        raise ArchiveError("observatorio: " + " | ".join(alerts))
    assert cut is not None
    return {"changed": True, "capture_due": due, "cut_epi_year": cut.cut_epi_year,
            "cut_epi_week": cut.cut_epi_week, **row}


# ---------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["sala-diaria", "observatorio", "datosabiertos", "sala-pdf",
                                       "cut-log", "observatorio-total-check"])
    ap.add_argument("--publish", metavar="OWNER/REPO", help="upload to this repo's releases (default: stage only)")
    ap.add_argument("--staging", type=Path, default=Path("data/archive-staging"))
    ap.add_argument("--departments", help="observatorio: comma-separated subset, e.g. PIURA,TUMBES")
    ap.add_argument("--force", action="store_true", help="observatorio: capture even if the cut week is unchanged")
    ap.add_argument("--years", metavar="FIRST-LAST",
                    help="sala-pdf: backfill every epi-week of these years, e.g. 2020-2026, with a manifest")
    a = ap.parse_args()
    years = None
    if a.years:
        m = re.fullmatch(r"(\d{4})-(\d{4})", a.years)
        if not m or a.source != "sala-pdf":
            ap.error("--years takes FIRST-LAST, e.g. 2020-2026, and only with sala-pdf")
        years = (int(m.group(1)), int(m.group(2)))
    store = Store(a.source, a.staging, a.publish)
    try:
        if a.source == "sala-diaria":
            out = sala_diaria(store)
        elif a.source == "datosabiertos":
            out = datosabiertos(store)
        elif a.source == "sala-pdf":
            out = sala_pdf(store, years)
        elif a.source == "cut-log":
            out = cut_log(store)
        elif a.source == "observatorio-total-check":
            departments = list(PILOT_DEPARTMENT_DISTRICT_COUNTS) if not a.departments else a.departments.split(",")
            out = observatorio(store, None if departments == ["all"] else departments, True, check_total=True)
        else:
            out = observatorio(store, a.departments.split(",") if a.departments else None, a.force)
    except ArchiveError as e:
        print(f"ARCHIVE FAILED [{a.source}]: {e}", file=sys.stderr)
        return 1
    print(json.dumps({"source": a.source, **store.stamps, **out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
