from datetime import timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("netCDF4")
pytest.importorskip("python_calamine")
import numpy as np

from dengue_panel import FeedError
from dengue_panel.manifest import cutoff
from worker import archive
from worker.climate import weekly_values
from worker.panel import issue_at


def test_completed_week_in_lima():
    boundary = cutoff(2025, 53)
    assert issue_at(boundary - timedelta(microseconds=1)) == "2025-W52"
    assert issue_at(boundary) == "2025-W53"
    assert issue_at(boundary + timedelta(weeks=1)) == "2026-W01"


def test_heartbeat_uses_first_publication(monkeypatch):
    before = cutoff(2026, 49)

    def captures(before):
        for idx, count in ((3, 8), (2, 8), (1, 7)):
            yield (
                "tag",
                {
                    "summary": {"slider_years": [2018, 2026], "semana_corte": 47},
                    "stamp": str(idx),
                    "count": count,
                },
                before - timedelta(days=5 - idx),
            )

    monkeypatch.setattr(archive, "read_capture", lambda a, t, m, r: m["count"])
    result = archive.latest_capture(SimpleNamespace(captures=captures), before, set())
    assert result["id"] == "2" and result["available_at"] == before - timedelta(days=3)


def test_seven_complete_lima_days_with_hourly_rain_reset():
    hours = np.zeros((169, 2, 3))
    hours[:, :, 0] = np.arange(169)[:, None] % 24
    hours[:, :, 1] = 75
    # One millimeter each hour. Accumulation resets at 01 UTC.
    hours[:, :, 2] = ((np.arange(169) + 4) % 24 + 1)[:, None]
    got = weekly_values(hours)
    for field, expected in {
        "tmean": 11.5,
        "tmin": 0,
        "tmax": 23,
        "humr": 75,
        "ptot_era5": 168,
    }.items():
        assert np.allclose(got[field], expected)
    with pytest.raises(FeedError):
        weekly_values(hours[:-1])


@pytest.mark.parametrize("denied_at", ["metadata", "content"])
def test_raw_access_denied_keeps_historical_path_alive(monkeypatch, tmp_path, stage, denied_at):
    from unittest.mock import Mock

    from dengue_panel.github import ARCHIVE_REPO, AccessDenied
    from dengue_panel.publisher import publish
    from worker import panel

    base = publish(stage())
    denied = AccessDenied(ARCHIVE_REPO, 404)
    api = Mock(repo=ARCHIVE_REPO)
    if denied_at == "metadata":
        api.verify_private.side_effect = denied
    else:
        api.api.side_effect = denied
    monkeypatch.setenv("DENGUE_PANEL_TOKEN", "test")
    monkeypatch.setenv("DENGUE_ARCHIVE_TOKEN", "test")
    monkeypatch.setattr(panel, "GitHub", lambda *args: api)
    monkeypatch.setattr(
        panel, "Checkpoint", lambda *args: SimpleNamespace(info={"roster": ["200101"]})
    )
    monkeypatch.setattr(panel, "sync", lambda *a, **kw: base)
    monkeypatch.setattr(panel, "observations", lambda *a: ({"complete": True}, {}))
    monkeypatch.setattr(panel.history, "complete", lambda *a: True)
    write = Mock()
    monkeypatch.setattr(panel, "export", write)
    pushed = Mock(return_value=base.pin)
    monkeypatch.setattr(panel, "promote", pushed)
    stale = tmp_path / ".panel-stage-orphan"
    stale.mkdir()
    panel.refresh(tmp_path, tmp_path, cutoff(2026, 49))
    assert not stale.exists()
    assert write.call_args.args[2] is None
    assert write.call_args.args[5] == base.issue_week
    assert write.call_args.kwargs["training_weather"] == {"complete": True}
    pushed.assert_called_once()
