"""Download live Observatorio and Sala Diaria workbooks into the shared archive.

    python -m worker.capture --archive /data/panel/daily-archive

Infra schedules this command at 08:30 and 13:00 America/Lima. The panel worker
does not start a browser. A capture failure is logged and exits non-zero; the
panel process stays up.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from .archive import CLASSES, NATIONAL_DEPARTMENTS
from .daily import evaluate
from .daily_archive import archive_capture
from .formato import FormatoCambiado
from .inei_roster import attach_aliases, load_roster
from .population import download as download_population
from .live_download import OBS_URL, SALA_URL, parse_observatorio, parse_sala
from .observatorio_live import is_pais_only_workbook, parse_workbook
from .sala_live import build_daily_advance, parse_casos_sem, parse_tbl_dep, parse_tbl_dis
from .shiny_session import UA, connect, download, set_inputs, set_select, wait_idle
from .weather import event

ROOT_SALA = "https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/"
OBSERVATORIO_NO_PROVINCES = frozenset({"LIMA METROPOLITANA"})
OBS_EXPORT_ATTEMPTS = 4
OBS_EXPORT_BACKOFF_SEC = (0, 8, 20, 35)
OBS_DEPT_BUDGET_SEC = 90
OBS_GEO_READY_TIMEOUT_SEC = 40
OBSERVATORIO_GEO_JS = """() => {
  const depa = Shiny.shinyapp.$inputValues['tendencias-sel_depa'] || '';
  const prov = document.getElementById('tendencias-sel_prov');
  const dist = document.getElementById('tendencias-sel_dist');
  const provKeys = prov?.selectize ? Object.keys(prov.selectize.options).sort() : [];
  const distKeys = dist?.selectize ? Object.keys(dist.selectize.options).sort() : [];
  return {depa, provKeys, distKeys, provCount: provKeys.length, distCount: distKeys.length};
}"""


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _write(folder: Path, name: str, body: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(body)
    return path


def _observatorio_wanted(department: str, case_class: str, slider: list[int]) -> dict:
    return {
        "tendencias-sel_enfermedad": "dengue",
        "tendencias-sel_tipodx": case_class,
        "tendencias-sel_depa": department,
        "tendencias-sel_ano": slider,
    }


def _observatorio_geo_snapshot(page) -> dict:
    return page.evaluate(OBSERVATORIO_GEO_JS)


def _observatorio_geo_ready(
    page,
    department: str,
    case_class: str,
    slider: list[int],
    *,
    timeout: float = OBS_GEO_READY_TIMEOUT_SEC,
) -> dict:
    """Wait until Shiny inputs hold and province options match the requested department."""
    wanted = _observatorio_wanted(department, case_class, slider)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        set_inputs(page, wanted)
        state = _observatorio_geo_snapshot(page)
        if state.get("depa") != department:
            continue
        if department in OBSERVATORIO_NO_PROVINCES:
            return state
        if state.get("provCount", 0) <= 0:
            time.sleep(0.5)
            continue
        wait_idle(page, settle=1.5)
        state = _observatorio_geo_snapshot(page)
        if state.get("depa") == department and state.get("provCount", 0) > 0:
            return state
    raise FormatoCambiado(
        "observatorio",
        f"{department}/{case_class}: province options never loaded for district export",
    )


def _download_observatorio_class(
    page,
    url: str,
    department: str,
    case_class: str,
    slider: list[int],
    cut: tuple[int, int],
) -> tuple[bytes, dict]:
    year, week = cut
    deadline = time.monotonic() + OBS_DEPT_BUDGET_SEC
    last_error: Exception | None = None
    for attempt, pause in enumerate(OBS_EXPORT_BACKOFF_SEC[:OBS_EXPORT_ATTEMPTS], start=1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if pause:
            time.sleep(min(pause, remaining))
        _observatorio_geo_ready(
            page,
            department,
            case_class,
            slider,
            timeout=min(OBS_GEO_READY_TIMEOUT_SEC, max(5, deadline - time.monotonic())),
        )
        page.evaluate("document.getElementById('tendencias-btn_zona').click()")
        wait_idle(page, settle=2.5)
        body = download(page, url)
        if is_pais_only_workbook(body):
            last_error = FormatoCambiado(
                "observatorio",
                f"{department}/{case_class}: national Pais export only; district matrix not ready "
                "(department inputs did not propagate before download)",
            )
            event(
                "observatorio-export-retry",
                department=department,
                case_class=case_class,
                attempt=attempt,
                reason="pais_only",
            )
            continue
        try:
            parsed = parse_workbook(
                body,
                department=department,
                case_class=case_class,
                cut=(year, week),
            )
        except FormatoCambiado as exc:
            last_error = exc
            event(
                "observatorio-export-retry",
                department=department,
                case_class=case_class,
                attempt=attempt,
                reason=type(exc).__name__,
            )
            continue
        return body, parsed
    if last_error is not None:
        raise last_error
    raise FormatoCambiado(
        "observatorio",
        f"{department}/{case_class}: district export never became ready within {OBS_DEPT_BUDGET_SEC}s",
    )


def _wait_sala_cut_ready(page, *, timeout: float = 120) -> dict:
    """Wait until Sala prints a stable cut with KPI totals rendered."""
    end = time.monotonic() + timeout
    stable = None
    stable_reads = 0
    last = None
    while time.monotonic() < end:
        wait_idle(page, settle=1)
        parsed = parse_sala(page.content())
        last = parsed
        if parsed.get("page_only"):
            stable = None
            stable_reads = 0
            continue
        key = (parsed.get("fecha_corte"), parsed.get("cut_at"), parsed.get("national_total"))
        if key == stable:
            stable_reads += 1
            if stable_reads >= 2:
                return parsed
        else:
            stable = key
            stable_reads = 1
    if last and not last.get("page_only"):
        return last
    raise RuntimeError(
        "Sala Diaria KPI block never rendered; #tab-kpi_row stayed empty or the cut label kept changing"
    )


def capture_observatorio(page, raw: Path, departments: list[str] | None = None) -> dict:
    cut = parse_observatorio(page.content())
    page.evaluate("document.querySelector('a[data-value=\"tendencias\"]').click()")
    wait_idle(page)
    slider = page.evaluate(
        "[...['data-min','data-max']].map(a => +document.getElementById('tendencias-sel_ano').getAttribute(a))"
    )
    page.evaluate(
        """([from, to]) => {
            $('#tendencias-sel_ano').data('ionRangeSlider').update({from, to});
            $('#tendencias-sel_ano').trigger('change');
        }""",
        slider,
    )
    wait_idle(page)
    sid = page.evaluate("Shiny.shinyapp.config.sessionId")
    url = f"{OBS_URL}session/{sid}/download/tendencias-down_climasalud?w="
    saved = []
    values = {}
    roster = set()
    year = int(cut["fecha_corte"][:4])
    week = int(cut["semana_corte"])
    cut_pair = (year, week)
    department_failures: dict[str, str] = {}
    target_departments = departments or NATIONAL_DEPARTMENTS
    for department in target_departments:
        try:
            pair = {}
            for klass in CLASSES:
                body, parsed = _download_observatorio_class(
                    page,
                    url,
                    department,
                    klass,
                    slider,
                    cut_pair,
                )
                slug = department.lower().replace(" ", "-")
                path = _write(raw, f"{slug}_{klass.lower()}.xlsx", body)
                saved.append(path.name)
                pair[klass] = parsed["values"]
                roster.update(parsed["districts"])
            if pair["CONFIRMADO"].keys() != pair["PROBABLE"].keys():
                raise FormatoCambiado(
                    "observatorio",
                    f"{department}: confirmed and probable keys differ",
                )
            for key, confirmed in pair["CONFIRMADO"].items():
                values[key] = (confirmed, pair["PROBABLE"][key])
        except Exception as exc:  # noqa: BLE001 - continue with the remaining departments
            department_failures[department] = f"{type(exc).__name__}: {exc}"
            event(
                "observatorio-department-failed",
                department=department,
                error=type(exc).__name__,
                message=str(exc),
            )
    if not values:
        detail = "; ".join(f"{dep}={msg}" for dep, msg in sorted(department_failures.items()))
        raise FormatoCambiado("observatorio", f"no department returned a district matrix; {detail}")
    payload = {
        **cut,
        "cut": (year, week),
        "values": values,
        "roster": sorted(roster),
        "has_case_class": True,
        "files": saved,
        "defects": [],
        "available_at": cut.get("actualizacion") or cut["fecha_corte"],
        "captured_at": datetime.now(UTC).isoformat(),
        "id": _stamp(),
    }
    payload["digest"] = hashlib.sha256(
        json.dumps(
            {
                "source": "observatorio",
                "id": payload["id"],
                "cut": [year, week],
                "fecha_corte": cut["fecha_corte"],
                "actualizacion": cut.get("actualizacion"),
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    if department_failures:
        payload["department_failures"] = dict(sorted(department_failures.items()))
        payload["missing_departments"] = sorted(department_failures)
    return payload


def _sala_download(page, sid: str, name: str) -> bytes:
    href = page.evaluate(
        f"() => {{ const a = document.querySelector('#tab-dl_{name}'); return a ? a.href : null }}"
    )
    url = href if href and "/download/" in href else f"{ROOT_SALA}session/{sid}/download/tab-dl_{name}?w="
    return download(page, url)


def capture_sala(page, raw: Path, roster: dict) -> dict:
    cut = _wait_sala_cut_ready(page)
    sid = page.evaluate("Shiny.shinyapp.config.sessionId")
    set_select(page, "tab-sel_dep", "TODOS")
    page.evaluate("document.querySelector('a[data-value=\"Indicadores\"]').click()")
    wait_idle(page)
    tbl_dep_body = _sala_download(page, sid, "tbl_dep")
    _write(raw, "tbl_dep.xlsx", tbl_dep_body)
    page.evaluate("document.querySelector('a[data-value=\"Por distrito\"]').click()")
    wait_idle(page)
    tbl_dis_body = _sala_download(page, sid, "tbl_dis")
    _write(raw, "tbl_dis.xlsx", tbl_dis_body)
    page.evaluate("document.querySelector('a[data-value=\"Matrices semanales\"]').click()")
    wait_idle(page)
    page.evaluate("document.querySelector('a[data-value=\"casos_sem\"]').click()")
    wait_idle(page)
    national_body = _sala_download(page, sid, "casos_sem")
    _write(raw, "casos_sem.xlsx", national_body)
    matrices = {}
    department_errors = {}
    for department in NATIONAL_DEPARTMENTS:
        try:
            set_select(page, "tab-sel_dep", department)
            if page.locator("#tab-run").count():
                page.evaluate("document.getElementById('tab-run').click()")
                wait_idle(page, settle=2)
            page.evaluate("document.querySelector('a[data-value=\"Matrices semanales\"]').click()")
            wait_idle(page)
            page.evaluate("document.querySelector('a[data-value=\"casos_sem\"]').click()")
            wait_idle(page)
            body = _sala_download(page, sid, "casos_sem")
            slug = department.lower().replace(" ", "-")
            _write(raw, f"casos_sem-{slug}.xlsx", body)
            matrices[department] = parse_casos_sem(body, department=department)
        except Exception as exc:  # noqa: BLE001 - Moquegua/Tacna can return HTTP 500
            department_errors[department] = f"{type(exc).__name__}: {exc}"
            event(
                "sala-department-failed",
                department=department,
                error=type(exc).__name__,
                message=str(exc),
            )
    national = parse_casos_sem(national_body)
    advance = build_daily_advance(
        tbl_dep=parse_tbl_dep(tbl_dep_body),
        tbl_dis=parse_tbl_dis(tbl_dis_body),
        national_matrix=national,
        department_matrices=matrices,
        roster=roster,
        cut_at=cut["cut_at"],
        fecha_corte=cut["fecha_corte"],
        cut_week=max(national["weeks"]),
        department_errors=department_errors,
    )
    advance["available_at"] = datetime.now(UTC).isoformat()
    advance["id"] = _stamp()
    advance["files"] = sorted(path.name for path in raw.glob("*.xlsx"))
    return advance


def run_capture(archive: Path, roster_path: Path) -> dict:
    from playwright.sync_api import sync_playwright

    from .daily import latest_sala_advance

    stamp = _stamp()
    raw = archive / f"raw-{stamp}"
    raw.mkdir(parents=True, exist_ok=False)
    if not roster_path.is_file():
        roster_path.parent.mkdir(parents=True, exist_ok=True)
        download_population(roster_path)
    roster = attach_aliases(load_roster(roster_path))
    sala_before = latest_sala_advance(archive)
    report = {
        "stamp": stamp,
        "status": "failed",
        "sources": {},
        "corte": None,
        "fuente": None,
        "provisional": None,
        "warnings": [],
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(user_agent=UA)
        try:
            try:
                connect(page, OBS_URL)
                observatorio = capture_observatorio(page, raw / "observatorio")
                missing = observatorio.get("missing_departments") or []
                observatorio["quality_ok"] = not missing
                archive_capture(archive, "observatorio", observatorio["fecha_corte"], stamp, observatorio)
                if missing:
                    report["sources"]["observatorio"] = {
                        "status": "partial",
                        "cut": observatorio["cut"],
                        "missing_departments": missing,
                        "department_failures": observatorio.get("department_failures"),
                    }
                else:
                    report["sources"]["observatorio"] = {"status": "ok", "cut": observatorio["cut"]}
            except Exception as exc:  # noqa: BLE001 - Observatorio drift is a warning when Sala is ok
                report["sources"]["observatorio"] = {
                    "status": "failed",
                    "error": type(exc).__name__,
                    "message": str(exc),
                }
                event(
                    "capture-source-failed",
                    source="observatorio",
                    error=type(exc).__name__,
                    message=str(exc),
                )
            try:
                connect(page, SALA_URL)
                sala = evaluate(capture_sala(page, raw / "sala_diaria", roster))
                archive_capture(archive, "sala-diaria", sala["fecha_corte"], stamp, sala)
                report["sources"]["sala_diaria"] = {
                    "status": "ok" if sala["quality_ok"] else "quality_hold",
                    "cut_at": sala["cut_at"],
                    "national_total": sala["national_total"],
                    "unmatched": len(sala["unmatched"]),
                    "sin_reporte_dia": sala.get("sin_reporte_dia") or [],
                    "keep_last_confirmed": sala.get("keep_last_confirmed") or [],
                    "department_totals": sala["department_totals"],
                }
                report["corte"] = sala["cut_at"]
                report["fuente"] = "sala_diaria"
                report["provisional"] = sala["provisional_week"]
            except Exception as exc:  # noqa: BLE001
                report["sources"]["sala_diaria"] = {
                    "status": "failed",
                    "error": type(exc).__name__,
                    "message": str(exc),
                }
                event(
                    "capture-source-failed",
                    source="sala_diaria",
                    error=type(exc).__name__,
                    message=str(exc),
                )
                report["fuente"] = "metaxenicas"
        finally:
            browser.close()
    report["status"] = classify_status(report["sources"])
    if report["status"] == "partial":
        obs = report["sources"].get("observatorio") or {}
        report["warnings"] = _observatorio_warnings(obs)
    sala_capture = None
    if sala_ok(report["sources"]):
        sala_capture = latest_sala_advance(archive)
        report["sala_stale"] = check_sala_cut_stale(sala_capture, sala_before)
    note_sala_outcome(archive, sala_ok(report["sources"]))
    (archive / f"capture-report-{stamp}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    return report


def sala_ok(sources: dict) -> bool:
    return (sources.get("sala_diaria") or {}).get("status") == "ok"


def _observatorio_warnings(obs: dict) -> list[str]:
    if obs.get("status") == "partial":
        missing = obs.get("missing_departments") or []
        return [f"observatorio missing district exports for {missing}"]
    if obs.get("status") == "failed":
        return [f"observatorio {obs.get('error')}: {obs.get('message')}"]
    return []


def classify_status(sources: dict) -> str:
    """The run status follows Sala Diaria. Observatorio errors are warnings when Sala is ok."""
    if not sala_ok(sources):
        return "failed"
    if (sources.get("observatorio") or {}).get("status") == "ok":
        return "ok"
    return "partial"


def note_sala_outcome(archive: Path, sala_succeeded: bool) -> dict:
    """Alert after two consecutive Sala failures. A partial run does not count."""
    path = archive / "capture-sala-alert.json"
    previous = {"consecutive_sala_failures": 0}
    if path.is_file():
        previous = json.loads(path.read_text())
    count = 0 if sala_succeeded else int(previous.get("consecutive_sala_failures") or 0) + 1
    state = {"consecutive_sala_failures": count, "alert": count >= 2}
    path.write_text(json.dumps(state, indent=2) + "\n")
    if state["alert"]:
        event("capture-sala-alert", consecutive_sala_failures=count)
    return state


CAPTURE_SLOTS = ("08:30", "13:00")


def capture_slot_due(now=None, last_run=None) -> bool:
    """True once a Lima capture slot has passed and that slot has not run."""
    from .runtime import lima_now

    local = lima_now(now)
    due = False
    for raw in CAPTURE_SLOTS:
        hour, minute = raw.split(":")
        slot = local.replace(hour=int(hour), minute=int(minute), second=0, microsecond=0)
        if local >= slot and (last_run is None or lima_now(last_run) < slot):
            due = True
    return due


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path(os.environ.get("DENGUE_DAILY_CAPTURES", "data/daily-archive")),
    )
    parser.add_argument(
        "--roster",
        type=Path,
        default=Path(os.environ.get("DENGUE_INEI_WORKBOOK", "/data/panel/national/inei-population.xlsx")),
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="Stay up and capture at 08:30 and 13:00 America/Lima.",
    )
    args = parser.parse_args(argv)
    if args.schedule:
        return schedule_capture(args.archive, args.roster)
    return run_once(args.archive, args.roster)


RETRY_ATTEMPTS = 3
RETRY_PAUSE = 60
# Panel refresh can hold the volume lock for more than 20 minutes.
LOCK_WAIT = 40 * 60


def run_once(archive: Path, roster: Path) -> int:
    from .runtime import LockBusy, volume_lock

    archive.mkdir(parents=True, exist_ok=True)
    event("capture-start", archive=str(archive))
    root = archive.parent if archive.name == "daily-archive" else archive
    try:
        with volume_lock(root, timeout=LOCK_WAIT):
            code = 1
            for attempt in range(1, RETRY_ATTEMPTS + 1):
                code = _capture_locked(archive, roster)
                if code == 0:
                    break
                event("capture-retry", attempt=attempt, attempts=RETRY_ATTEMPTS)
                if attempt < RETRY_ATTEMPTS:
                    import time

                    time.sleep(RETRY_PAUSE)
            if code != 0:
                event("capture-alert", reason="capture-failed", attempts=RETRY_ATTEMPTS)
            check_sala_cut_age(archive)
            return code
    except LockBusy:
        event("capture-alert", reason="lock-busy", waited_seconds=LOCK_WAIT, archive=str(archive))
        return 2


def check_sala_cut_stale(
    current: dict | None,
    previous: dict | None,
    now=None,
    *,
    stale_hours: float = 30,
) -> dict | None:
    """Alert when the latest quality Sala cut_at matches the previous archive and is old enough."""
    from .runtime import lima_now

    if current is None or not current.get("quality_ok"):
        return None
    cut_at = current.get("cut_at")
    if not cut_at or previous is None or not previous.get("cut_at"):
        return None
    if previous.get("cut_at") != cut_at:
        return None
    cut_dt = datetime.fromisoformat(str(cut_at))
    age_hours = (lima_now(now) - cut_dt).total_seconds() / 3600
    state = {
        "cut_at": cut_at,
        "fecha_corte": current.get("fecha_corte"),
        "age_hours": round(age_hours, 2),
        "previous_cut_at": previous.get("cut_at"),
    }
    if age_hours > stale_hours:
        event("sala-stale", **state)
        return state
    return None


def check_sala_cut_age(archive: Path, now=None) -> dict | None:
    """Alert when the latest quality Sala cut is more than one Lima day behind."""
    from datetime import date, timedelta

    from .daily import latest_sala_advance
    from .runtime import lima_now

    sala = latest_sala_advance(archive)
    if sala is None or not sala.get("fecha_corte"):
        return None
    today = lima_now(now).date()
    cut = date.fromisoformat(str(sala["fecha_corte"]))
    age = (today - cut).days
    # Sala updates on weekdays. A Friday cut is still current through Monday morning.
    limit = 3 if today.weekday() == 0 else 1
    if today.weekday() >= 5:
        limit = 2 if today.weekday() == 5 else 3
    state = {"fecha_corte": cut.isoformat(), "age_days": age, "limit_days": limit}
    if age > limit:
        event("capture-alert", reason="sala-cut-stale", **state)
    return state


def schedule_capture(archive: Path, roster: Path) -> int:
    import time
    from datetime import UTC, datetime

    marker = archive / "capture-schedule.json"
    last_run = None
    if marker.is_file():
        saved = json.loads(marker.read_text()).get("last_run")
        if saved:
            last_run = datetime.fromisoformat(saved)
    event("capture-schedule", slots=list(CAPTURE_SLOTS), tz="America/Lima")
    while True:
        now = datetime.now(UTC)
        if capture_slot_due(now, last_run):
            code = run_once(archive, roster)
            if code == 2:
                event("capture-slot-pending", reason="lock-busy")
            else:
                last_run = now
                marker.write_text(json.dumps({"last_run": last_run.isoformat()}) + "\n")
        time.sleep(30)
    return 0


def _capture_locked(archive: Path, roster: Path) -> int:
    try:
        report = run_capture(archive, roster)
    except Exception as exc:  # noqa: BLE001
        event("capture-failed", error=type(exc).__name__, message=str(exc))
        print(json.dumps({"status": "failed", "error": type(exc).__name__, "message": str(exc)}))
        return 1
    if report["status"] == "ok":
        event("capture-success", sources=report["sources"], corte=report.get("corte"))
    elif report["status"] == "partial":
        event(
            "capture-partial",
            sources=report["sources"],
            corte=report.get("corte"),
            warnings=report.get("warnings") or [],
        )
    else:
        event("capture-failed", sources=report["sources"])
    print(json.dumps(report, indent=2, default=str))
    return 0 if report["status"] in {"ok", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
