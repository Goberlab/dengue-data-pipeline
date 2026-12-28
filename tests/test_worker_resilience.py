"""National and daily failures must not stop the worker loop."""

from worker.panel import prepare_national, run_daily


def test_national_failure_is_logged_and_returns_false(tmp_path, monkeypatch, capsys):
    def boom(root):
        raise RuntimeError("download failed")

    monkeypatch.setattr("worker.panel.ensure_national", boom)
    assert prepare_national(tmp_path) is False
    logged = capsys.readouterr().out
    assert "national-reference-failed" in logged
    assert "download failed" in logged
    assert "Traceback" in logged


def test_daily_failure_is_logged_and_returns_none(tmp_path, monkeypatch, capsys):
    def boom(archive, pages=None):
        raise RuntimeError("all sources down")

    monkeypatch.setenv("DENGUE_DAILY_CAPTURES", str(tmp_path / "daily"))
    monkeypatch.setattr("worker.panel.run_live", boom)
    assert run_daily(tmp_path) is None
    assert "daily-run-failed" in capsys.readouterr().out
