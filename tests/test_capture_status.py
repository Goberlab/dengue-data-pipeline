"""Capture run status follows Sala Diaria. Observatorio errors are warnings."""

import json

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


def test_formato_cambiado_is_an_observatorio_warning():
    error = FormatoCambiado("observatorio", "expected sheet Distrito, got ['Pais']")
    sources = _sources("ok", "failed", type(error).__name__)
    assert classify_status(sources) == "partial"
