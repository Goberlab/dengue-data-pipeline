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
    code = main(["--archive", str(tmp_path), "--roster", str(tmp_path / "roster.xlsx")])
    captured = capsys.readouterr().out
    assert code == exit_code
    assert f'"state": "{log}"' in captured
    report = json.loads(captured[captured.rindex("\n{") + 1 :])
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


def test_formato_cambiado_is_an_observatorio_warning():
    error = FormatoCambiado("observatorio", "expected sheet Distrito, got ['Pais']")
    sources = _sources("ok", "failed", type(error).__name__)
    assert classify_status(sources) == "partial"
