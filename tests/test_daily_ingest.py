"""Daily source fallback, archive append-only rules and recorded zeros."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dengue_panel.manifest import FeedError
from worker.daily import run_fixtures
from worker.daily_archive import archive_capture
from worker.live_sources import select_live_capture
from worker.metaxenicas import capture_from_fixture as metaxenicas_capture
from worker.quality import failures
from worker.sala_diaria import capture_from_fixture as sala_capture
from worker.sala_diaria import load_crosswalk

FIXTURES = Path(__file__).parent / "fixtures" / "daily"


def test_sala_diaria_fixture_fails_quality_without_ubigeo_coverage():
    capture = sala_capture(FIXTURES / "sala_diaria.json", load_crosswalk(FIXTURES / "crosswalk.json"))
    problems = capture["defects"] + failures(capture)
    assert any("omitted departments" in item for item in problems)
    assert any("MOQUEGUA" in item for item in problems)
    assert capture["has_case_class"] is False
    assert not any("district-week cells" in item for item in failures(capture))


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
        "national_total": 25,
        "department_values": departments,
        "department_status": {name: "reportado" for name in departments},
        "values": {},
    }
    capture.update(overrides)
    return capture


def test_sala_quality_accepts_aggregate_advance_without_district_cells():
    assert failures(_sala_advance()) == []


def test_sala_quality_rejects_missing_cut_zero_total_and_unexcluded_department():
    assert any("national total" in item for item in failures(_sala_advance(national_total=0)))
    reset = _sala_advance(national_total=0, fecha_corte="2027-01-03", cut=(2027, 1))
    reset["department_values"] = {name: 0 for name in reset["department_values"]}
    assert failures(reset) == []
    later = _sala_advance(national_total=0, fecha_corte="2027-01-10", cut=(2027, 2))
    later["department_values"] = {name: 0 for name in later["department_values"]}
    assert any("national total" in item for item in failures(later))
    missing_reset = _sala_advance(national_total=0, fecha_corte="2027-01-03", cut=(2027, 1))
    missing_reset["department_values"] = dict(missing_reset["department_values"])
    missing_reset["department_status"] = dict(missing_reset["department_status"])
    del missing_reset["department_values"]["TACNA"]
    del missing_reset["department_status"]["TACNA"]
    assert any("TACNA" in item for item in failures(missing_reset))
    missing = _sala_advance()
    missing["department_values"] = dict(missing["department_values"])
    missing["department_status"] = dict(missing["department_status"])
    del missing["department_values"]["TACNA"]
    del missing["department_status"]["TACNA"]
    assert any("TACNA" in item for item in failures(missing))
    excluded = _sala_advance()
    excluded["department_values"] = dict(excluded["department_values"])
    excluded["department_status"] = dict(excluded["department_status"])
    excluded["department_status"]["TACNA"] = "sin_reporte_dia"
    excluded["department_values"]["TACNA"] = None
    assert failures(excluded) == []


def test_page_capture_does_not_replace_quality_sala_record(tmp_path):
    from worker.daily import evaluate, run_live
    from worker.daily_archive import archive_capture, latest_accepted

    good = evaluate(_sala_advance())
    assert good["quality_ok"] is True
    archive_capture(tmp_path, "sala-diaria", "2026-12-28", "20261228T130000Z", good)
    report = run_live(
        tmp_path,
        pages={
            "sala_diaria": "<span>Corte diario: 28-12-2026</span><p>Hora de corte: 08:00</p>",
            "metaxenicas": "<p>Fecha de corte:</p><p>* 19-12-2026 (SE 50)</p>",
            "observatorio": (
                "<small>Fecha de corte:</small><div>12-12-2026 (SE49)</div>"
                "<strong>Semana de corte 49</strong><small>Actualización:</small><div>16-12-2026</div>"
            ),
        },
    )
    kept = latest_accepted(tmp_path, "sala_diaria")
    assert kept["quality_ok"] is True
    assert kept["national_total"] == 25
    assert (tmp_path / "sala-diaria-2026-12-28" / "attempts").is_dir()
    assert report["sources"]["sala_diaria"]["quality_ok"] is False
    assert any("page cut only" in item for item in report["sources"]["sala_diaria"]["problems"])
    assert not any(
        "national total must be > 0" in item for item in report["sources"]["sala_diaria"]["problems"]
    )


def test_metaxenicas_fixture_is_not_a_district_matrix():
    capture = metaxenicas_capture(FIXTURES / "metaxenicas.json")
    problems = capture["defects"] + failures(capture)
    assert problems
    assert capture["source"] == "metaxenicas"
    assert capture["cut"] == (2026, 50)


def test_daily_archive_never_overwrites(tmp_path):
    payload = {"source": "sala_diaria", "cut": [2026, 52]}
    archive_capture(tmp_path, "sala-diaria", "2026-12-28", "20261228T120000Z", payload)
    with pytest.raises(FeedError, match="overwrite"):
        archive_capture(tmp_path, "sala-diaria", "2026-12-28", "20261228T120000Z", payload)
    archive_capture(tmp_path, "sala-diaria", "2026-12-28", "20261228T180000Z", {"revision": 2})
    assert (tmp_path / "sala-diaria-2026-12-28" / "20261228T120000Z" / "meta.json").is_file()


def test_fallback_uses_observatorio_when_daily_sources_fail(tmp_path, monkeypatch):
    run_fixtures(FIXTURES, tmp_path)
    observatorio = {
        "source": "observatorio",
        "cut": (2026, 49),
        "values": {
            (f"{code}0101", 2026, week): (0, 0) if code in {"09", "18"} else (1, 0)
            for code in [f"{n:02d}" for n in range(1, 26)]
            for week in range(1, 50)
        },
        "available_at": datetime(2026, 12, 16, 19, 8, 15, tzinfo=UTC),
        "id": "obs",
        "digest": "c" * 64,
        "fecha_corte": "2026-12-12",
        "actualizacion": "2026-12-16",
        "has_case_class": True,
    }
    monkeypatch.setattr("worker.live_sources.latest_capture", lambda archive, before: observatorio)
    chosen = select_live_capture(object(), datetime(2026, 12, 28, tzinfo=UTC), root=tmp_path)
    assert chosen["source"] == "observatorio"
    assert chosen["cut"] == (2026, 49)
    assert {item["source"] for item in chosen["fallback_reasons"]} == {
        "observatorio",
        "sala_diaria",
        "metaxenicas",
    }
    zeros = [
        pair
        for (ubigeo, year, week), pair in chosen["values"].items()
        if ubigeo.startswith(("09", "18"))
    ]
    assert zeros and all(pair == (0, 0) for pair in zeros)


def test_quality_rejects_negative_counts():
    capture = {
        "source": "observatorio",
        "cut": (2026, 1),
        "values": {("090101", 2026, 1): (-1, 0)},
        "roster": ["090101"],
    }
    assert any("negative" in item for item in failures(capture))


def test_daily_fixture_run_records_fallback(tmp_path):
    report = run_fixtures(FIXTURES, tmp_path)
    assert report["sources"]["sala_diaria"]["quality_ok"] is False
    assert report["sources"]["metaxenicas"]["quality_ok"] is False
    assert report["primary_if_published"] == "observatorio"
    saved = json.loads(next(tmp_path.glob("daily-report-*.json")).read_text())
    assert saved["primary_if_published"] == "observatorio"
