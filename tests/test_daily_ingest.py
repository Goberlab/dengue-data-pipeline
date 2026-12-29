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
