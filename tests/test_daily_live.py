"""Live daily capture with mocked pages. No network."""

from worker.daily import run_live
from worker.live_download import parse_metaxenicas, parse_observatorio, parse_sala


SALA = """
<span>Corte diario: 28-12-2026</span>
<p>Hora de corte: 08:00</p>
"""
METAX = """
<p>Fecha de corte:</p>
<p>* 19-12-2026 (SE 50)</p>
"""
OBS = """
<small>Fecha de corte:</small>
<div>12-12-2026 (SE49)</div>
<strong>Semana de corte 49</strong>
<small>Actualización:</small>
<div>16-12-2026</div>
"""


def test_live_parsers_read_cut_labels():
    sala = parse_sala(SALA)
    assert sala["fecha_corte"] == "2026-12-28"
    assert sala["cut_at"].startswith("2026-12-28T08:00:00")
    metax = parse_metaxenicas(METAX)
    assert metax["fecha_corte"] == "2026-12-19"
    assert metax["semana_corte"] == 50
    obs = parse_observatorio(OBS)
    assert obs["fecha_corte"] == "2026-12-12"
    assert obs["semana_corte"] == 49
    assert obs["actualizacion"] == "2026-12-16"


def test_live_run_archives_all_three_sources(tmp_path):
    report = run_live(
        tmp_path,
        pages={"sala_diaria": SALA, "metaxenicas": METAX, "observatorio": OBS},
    )
    assert set(report["sources"]) == {"sala_diaria", "metaxenicas", "observatorio"}
    assert report["sources"]["sala_diaria"]["fecha_corte"] == "2026-12-28"
    assert (tmp_path / "sala-diaria-2026-12-28").is_dir()
    assert (tmp_path / "observatorio-2026-12-12").is_dir()


def test_live_run_logs_when_every_source_fails(tmp_path, monkeypatch, capsys):
    def boom(source, html=None):
        raise RuntimeError("offline")

    monkeypatch.setattr("worker.daily.capture_page", boom)
    report = run_live(tmp_path, pages={})
    assert report["primary_if_published"] == "none"
    events = [line for line in capsys.readouterr().out.splitlines() if "daily-sources-failed" in line]
    assert events
