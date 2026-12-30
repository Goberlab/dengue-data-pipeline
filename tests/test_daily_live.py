"""Live daily capture with mocked pages. No network."""

from pathlib import Path

from worker.daily import run_live
from worker.live_download import PageParseError, capture_page, parse_metaxenicas, parse_observatorio, parse_sala

PAGES = Path(__file__).parent / "fixtures" / "daily"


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


def test_current_sala_shell_reads_cut_and_records_empty_kpi():
    html = (PAGES / "sala-page-2026-12-28.html").read_text()
    sala = parse_sala(html)
    assert sala["fecha_corte"] == "2026-12-28"
    assert sala["cut_at"].startswith("2026-12-28T08:00:00")
    assert sala["national_total"] is None
    assert sala["selectors"]["kpi_empty"] is True
    capture = capture_page("sala_diaria", html)
    assert capture["layer"] == "page_cut"
    assert capture["page_bytes"] == len(html.encode())


def test_rendered_sala_kpi_reads_national_total():
    html = (PAGES / "sala-page-kpi.html").read_text()
    sala = parse_sala(html)
    assert sala["fecha_corte"] == "2026-12-29"
    assert sala["cut_at"].startswith("2026-12-29T08:00:00")
    assert sala["national_total"] == 211492
    assert sala["confirmed"] == 134471
    assert sala["probable"] == 77021
    assert sala["page_only"] is False


def test_empty_sala_page_records_status_bytes_and_selector():
    try:
        capture_page("sala_diaria", "   ")
    except PageParseError as exc:
        assert exc.diagnostic["bytes"] == 3
        assert exc.diagnostic["selector"] == "body"
    else:
        raise AssertionError("empty page must fail")


def test_live_run_logs_empty_sala_diagnostic(tmp_path, capsys):
    report = run_live(
        tmp_path,
        pages={"sala_diaria": "", "metaxenicas": METAX, "observatorio": OBS},
    )
    assert report["sources"]["sala_diaria"]["quality_ok"] is False
    assert report["sources"]["sala_diaria"]["selector"] == "body"
    assert report["sources"]["sala_diaria"]["bytes"] == 0
    events = [line for line in capsys.readouterr().out.splitlines() if "daily-capture-failed" in line]
    assert events and '"selector": "body"' in events[0]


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


def test_live_run_keeps_a_quality_sala_advance(tmp_path, capsys):
    from worker.daily_archive import archive_capture
    from worker.daily import evaluate
    from tests.test_daily_ingest import _sala_advance

    archive_capture(tmp_path, "sala-diaria", "2026-12-29", "20261229T133000Z", evaluate(_sala_advance(fecha_corte="2026-12-29")))
    report = run_live(
        tmp_path,
        pages={"sala_diaria": SALA, "metaxenicas": METAX, "observatorio": OBS},
    )
    assert report["sala_advance"]["national_total"] == 25
    assert "daily-sala-advance" in capsys.readouterr().out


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
