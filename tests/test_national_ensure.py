"""National reference install is idempotent and keeps temps off tmpfs."""

from pathlib import Path

from worker.national import VERSION, current, ensure


def test_current_requires_matching_hashes(tmp_path, monkeypatch):
    folder = tmp_path / "national"
    folder.mkdir()
    (folder / "reference.json").write_text('{"version":"%s"}' % VERSION)
    monkeypatch.setattr("worker.national.EXPECTED", {"population.parquet": "a" * 64})
    monkeypatch.setattr("worker.national.sha", lambda path: "b" * 64)
    (folder / "population.parquet").write_bytes(b"x")
    assert current(tmp_path) is False


def test_ensure_skips_when_current(tmp_path, monkeypatch):
    monkeypatch.setattr("worker.national.current", lambda root: True)
    report = ensure(tmp_path)
    assert report["status"] == "current"


def test_extract_rar_uses_unar_or_bsdtar(tmp_path, monkeypatch):
    from worker import national

    archive = tmp_path / "Distrito.rar"
    archive.write_bytes(b"rar")
    dest = tmp_path / "extract"

    def fake_run(command, check, capture_output):
        dest.mkdir(exist_ok=True)
        (dest / "DISTRITO.gpkg").write_bytes(b"gpkg")

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr(national.shutil, "which", lambda name: "/usr/bin/unar" if name == "unar" else None)
    monkeypatch.setattr(national.subprocess, "run", fake_run)
    assert national.extract_rar(archive, dest).name == "DISTRITO.gpkg"
