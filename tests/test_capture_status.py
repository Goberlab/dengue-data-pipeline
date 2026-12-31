"""Capture run status follows Sala Diaria. Observatorio errors are warnings."""

import json
import sys
import types

import pytest

from worker.capture import classify_status, main, note_sala_outcome
from worker.formato import FormatoCambiado


def _sources(sala: str, observatorio: str, error: str | None = None) -> dict:
    sources = {
        "sala_diaria": {"status": sala},
        "observatorio": {"status": observatorio},
    }
    if error:
        sources["observatorio"]["error"] = error
        sources["observatorio"]["message"] = error
    return sources


@pytest.mark.parametrize(
    ("sala", "observatorio", "error", "status", "exit_code", "log"),
    [
        ("ok", "ok", None, "ok", 0, "capture-success"),
        ("ok", "failed", "FormatoCambiado", "partial", 0, "capture-partial"),
        ("ok", "failed", "TimeoutError", "partial", 0, "capture-partial"),
        ("failed", "ok", None, "failed", 1, "capture-failed"),
        ("failed", "failed", "FormatoCambiado", "failed", 1, "capture-failed"),
        ("failed", "failed", "TimeoutError", "failed", 1, "capture-failed"),
    ],
)
def test_capture_status_exit_and_log(tmp_path, monkeypatch, capsys, sala, observatorio, error, status, exit_code, log):
    sources = _sources(sala, observatorio, error)

    def fake_run(archive, roster):
        report = {
            "stamp": "test",
            "status": classify_status(sources),
            "sources": sources,
            "corte": "2026-12-28T08:00:00-05:00",
            "warnings": [],
        }
        if report["status"] == "partial":
            report["warnings"] = [f"observatorio {error}"]
        note_sala_outcome(archive, sala == "ok")
        return report

    monkeypatch.setattr("worker.capture.run_capture", fake_run)
    monkeypatch.setattr("worker.capture.RETRY_PAUSE", 0)
    code = main(["--archive", str(tmp_path), "--roster", str(tmp_path / "roster.xlsx")])
    captured = capsys.readouterr().out
    assert code == exit_code
    assert f'"state": "{log}"' in captured
    start = captured.index("\n{\n")
    end = captured.index("\n}\n", start) + 3
    report = json.loads(captured[start:end])
    assert report["status"] == status
    if status == "partial":
        assert '"state": "capture-failed"' not in captured
        assert report["status"] != "failed"


def test_two_sala_failures_alert_and_partial_does_not(tmp_path, capsys):
    first = note_sala_outcome(tmp_path, False)
    assert first == {"consecutive_sala_failures": 1, "alert": False}
    partial = note_sala_outcome(tmp_path, True)
    assert partial["consecutive_sala_failures"] == 0
    assert partial["alert"] is False
    note_sala_outcome(tmp_path, False)
    second = note_sala_outcome(tmp_path, False)
    assert second["alert"] is True
    assert '"state": "capture-sala-alert"' in capsys.readouterr().out
    saved = json.loads((tmp_path / "capture-sala-alert.json").read_text())
    assert saved["consecutive_sala_failures"] == 2


def test_failed_capture_retries_then_alerts(tmp_path, monkeypatch, capsys):
    calls = {"n": 0}

    def fake_run(archive, roster):
        calls["n"] += 1
        return {
            "stamp": "test",
            "status": "failed",
            "sources": _sources("failed", "failed"),
            "corte": None,
            "warnings": [],
        }

    monkeypatch.setattr("worker.capture.run_capture", fake_run)
    monkeypatch.setattr("worker.capture.RETRY_PAUSE", 0)
    code = main(["--archive", str(tmp_path), "--roster", str(tmp_path / "roster.xlsx")])
    out = capsys.readouterr().out
    assert code == 1
    assert calls["n"] == 3
    assert '"state": "capture-alert"' in out
    assert '"reason": "capture-failed"' in out


def test_sala_cut_unchanged_for_more_than_30_hours_emits_sala_stale(tmp_path, capsys):
    from datetime import UTC, datetime

    from worker.capture import check_sala_cut_stale

    current = {
        "quality_ok": True,
        "fecha_corte": "2026-12-29",
        "cut_at": "2026-12-29T08:00:00-05:00",
    }
    previous = {"cut_at": "2026-12-29T08:00:00-05:00", "quality_ok": True}
    # 30 December 2026, 18:00 Lima = 34 hours after the 08:00 cut.
    state = check_sala_cut_stale(current, previous, datetime(2026, 12, 30, 23, 0, tzinfo=UTC))
    assert state["age_hours"] > 30
    assert '"state": "sala-stale"' in capsys.readouterr().out


def test_sala_cut_older_than_one_day_alerts(tmp_path, capsys):
    from datetime import UTC, datetime

    from worker.capture import check_sala_cut_age
    from worker.daily_archive import archive_capture

    archive_capture(
        tmp_path,
        "sala-diaria",
        "2026-12-28",
        "20261228T133000Z",
        {
            "source": "sala_diaria",
            "layer": "daily_advance",
            "quality_ok": True,
            "fecha_corte": "2026-12-28",
            "national_total": 10,
        },
    )
    # Wednesday 30 December 2026, 12:00 Lima. The 28 December cut is two days old.
    state = check_sala_cut_age(tmp_path, datetime(2026, 12, 30, 17, 0, tzinfo=UTC))
    assert state["age_days"] == 2
    assert '"reason": "sala-cut-stale"' in capsys.readouterr().out


def test_busy_panel_lock_alerts_and_does_not_succeed(tmp_path, monkeypatch, capsys):
    from worker.runtime import volume_lock

    monkeypatch.setattr("worker.capture.LOCK_WAIT", 0.2)
    root = tmp_path / "panel"
    archive = root / "daily-archive"
    archive.mkdir(parents=True)
    with volume_lock(root, timeout=1):
        code = main(["--archive", str(archive), "--roster", str(tmp_path / "roster.xlsx")])
    out = capsys.readouterr().out
    assert code == 2
    assert '"state": "capture-alert"' in out
    assert '"reason": "lock-busy"' in out


def _sala_advance(**overrides):
    departments = {
        name: 1
        for name in (
            "AMAZONAS",
            "ANCASH",
            "APURIMAC",
            "AREQUIPA",
            "AYACUCHO",
            "CAJAMARCA",
            "CALLAO",
            "CUSCO",
            "HUANCAVELICA",
            "HUANUCO",
            "ICA",
            "JUNIN",
            "LA LIBERTAD",
            "LAMBAYEQUE",
            "LIMA",
            "LORETO",
            "MADRE DE DIOS",
            "MOQUEGUA",
            "PASCO",
            "PIURA",
            "PUNO",
            "SAN MARTIN",
            "TACNA",
            "TUMBES",
            "UCAYALI",
        )
    }
    capture = {
        "source": "sala_diaria",
        "layer": "daily_advance",
        "fecha_corte": "2026-12-28",
        "cut": (2026, 52),
        "cut_at": "2026-12-28T08:00:00-05:00",
        "national_total": 25,
        "department_values": departments,
        "department_totals": departments,
        "department_status": {name: "reportado" for name in departments},
        "sin_reporte_dia": [],
        "keep_last_confirmed": [],
        "unmatched": [],
        "quality_ok": True,
        "quality_problems": [],
        "defects": [],
        "values": {},
        "provisional_week": 52,
    }
    capture.update(overrides)
    return capture


def _install_browser_capture(monkeypatch, sala):
    stamps = {"n": 0}

    class _Browser:
        def new_page(self, **kwargs):
            return object()

        def close(self):
            return None

    class _Playwright:
        chromium = type("Chromium", (), {"launch": staticmethod(lambda: _Browser())})()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_stamp():
        stamps["n"] += 1
        return f"20270110T13000{stamps['n']}Z"

    # The CI test job installs the worker extra, which does not include Playwright.
    playwright = types.ModuleType("playwright")
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: _Playwright()
    playwright.sync_api = sync_api
    monkeypatch.setitem(sys.modules, "playwright", playwright)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", sync_api)
    monkeypatch.setattr("worker.capture.connect", lambda page, url: None)
    monkeypatch.setattr("worker.capture._stamp", fake_stamp)
    monkeypatch.setattr("worker.capture.load_roster", lambda path: {})
    monkeypatch.setattr("worker.capture.attach_aliases", lambda roster: roster)
    monkeypatch.setattr(
        "worker.capture.capture_observatorio",
        lambda page, raw: {"fecha_corte": "2026-12-12", "cut": (2026, 49)},
    )
    monkeypatch.setattr("worker.capture.capture_sala", lambda page, raw, roster: dict(sala))
    monkeypatch.setattr("worker.capture.RETRY_PAUSE", 0)


def test_browser_capture_keeps_sin_reporte_dia(tmp_path, monkeypatch):
    from worker.daily import latest_sala_advance
    from worker.capture import run_capture

    sala = _sala_advance()
    sala["department_status"] = dict(sala["department_status"])
    sala["department_values"] = dict(sala["department_values"])
    sala["department_status"]["TACNA"] = "sin_reporte_dia"
    sala["department_values"]["TACNA"] = None
    sala["sin_reporte_dia"] = ["TACNA"]
    sala["keep_last_confirmed"] = ["TACNA"]
    roster = tmp_path / "roster.xlsx"
    roster.write_bytes(b"roster")
    _install_browser_capture(monkeypatch, sala)
    report = run_capture(tmp_path, roster)
    kept = latest_sala_advance(tmp_path)
    assert report["sources"]["sala_diaria"]["status"] == "ok"
    assert kept["quality_ok"] is True
    assert kept["department_status"]["TACNA"] == "sin_reporte_dia"
    assert kept["department_values"]["TACNA"] is None


def test_browser_capture_rejects_late_zero_and_alerts(tmp_path, monkeypatch, capsys):
    from worker.daily import latest_sala_advance

    sala = _sala_advance(
        fecha_corte="2027-01-10",
        cut=(2027, 2),
        cut_at="2027-01-10T08:00:00-05:00",
        national_total=0,
        provisional_week=2,
        quality_ok=True,
    )
    sala["department_values"] = {name: 0 for name in sala["department_values"]}
    sala["department_totals"] = dict(sala["department_values"])
    roster = tmp_path / "roster.xlsx"
    roster.write_bytes(b"roster")
    _install_browser_capture(monkeypatch, sala)
    code = main(["--archive", str(tmp_path), "--roster", str(roster)])
    out = capsys.readouterr().out
    stored = list(tmp_path.glob("sala-diaria-2027-01-10/*/meta.json"))
    assert code == 1
    assert len(stored) == 3
    assert all(json.loads(path.read_text())["quality_ok"] is False for path in stored)
    assert latest_sala_advance(tmp_path) is None
    assert '"status": "quality_hold"' in out
    assert out.count('"state": "capture-retry"') == 3
    assert '"state": "capture-alert"' in out
    assert '"reason": "capture-failed"' in out


def test_formato_cambiado_is_an_observatorio_warning():
    error = FormatoCambiado("observatorio", "expected sheet Distrito, got ['Pais']")
    sources = _sources("ok", "failed", type(error).__name__)
    assert classify_status(sources) == "partial"


def test_observatorio_partial_source_keeps_capture_partial():
    sources = _sources("ok", "partial")
    sources["observatorio"] = {
        "status": "partial",
        "missing_departments": ["ANCASH"],
    }
    assert classify_status(sources) == "partial"


def test_observatorio_warnings_describe_missing_departments():
    from worker.capture import _observatorio_warnings

    warnings = _observatorio_warnings({"status": "partial", "missing_departments": ["ANCASH", "PIURA"]})
    assert "ANCASH" in warnings[0]
    assert "PIURA" in warnings[0]


def test_wait_sala_cut_ready_waits_for_rendered_kpi(monkeypatch):
    from worker.capture import _wait_sala_cut_ready

    monkeypatch.setattr("worker.capture.wait_idle", lambda page, **kwargs: None)
    pages = [
        '<div>Corte diario: 29-12-2026</div><div id="tab-kpi_row"></div>',
        (
            '<div>Corte diario: 30-12-2026</div><p>Hora de corte: 08:00</p>'
            '<span class="kpi-split-total">216741</span><div>Casos totales</div>'
        ),
        (
            '<div>Corte diario: 30-12-2026</div><p>Hora de corte: 08:00</p>'
            '<span class="kpi-split-total">216741</span><div>Casos totales</div>'
        ),
    ]

    class _Page:
        def __init__(self):
            self.index = 0

        def content(self):
            html = pages[min(self.index, len(pages) - 1)]
            self.index += 1
            return html

    cut = _wait_sala_cut_ready(_Page())
    assert cut["fecha_corte"] == "2026-12-30"
    assert cut["national_total"] == 216741
