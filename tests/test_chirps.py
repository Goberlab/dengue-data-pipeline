import io
import json
from datetime import date

import pytest

from dengue_panel import FeedError
from dengue_panel.storage import writing
from worker import chirps


def test_distinct_preliminary_and_final_revisions(monkeypatch, tmp_path):
    url = "https://example.test/source.tif"
    data = b"II*\x00fixture"

    def response(url):
        result = io.BytesIO(data)
        result.headers = {"Content-Length": str(len(data))}
        return result

    monkeypatch.setattr(chirps, "get", response)
    day = date(2026, 12, 10)
    with writing(tmp_path):
        assert chirps.save(tmp_path, "prelim", day, url, "a")
        assert not chirps.save(tmp_path, "prelim", day, url, "a")
        data = b"II*\x00revised"
        assert chirps.save(tmp_path, "prelim", day, url, "b")
        assert chirps.save(tmp_path, "final", day, url, "c")
    assert len(list(tmp_path.glob("prelim/*/*.tif"))) == 2
    assert len(list(tmp_path.glob("final/*/*.tif"))) == 1
    meta = json.loads(next(tmp_path.glob("prelim/*/latest.json")).read_bytes())
    assert meta["stage"] == "prelim/sat" and meta["listing_version"] == "b"
    data = b"error response"
    with writing(tmp_path), pytest.raises(FeedError):
        chirps.save(tmp_path, "prelim", day, url, "d")
    assert json.loads(next(tmp_path.glob("prelim/*/latest.json")).read_bytes()) == meta


def test_only_matching_source_and_date_are_admitted():
    html = '<a href="chirps-v3.0.prelim.2026.12.10.tif"></a><td class="date">2026-Dec-14 21:19</td>'
    [(day, _, version)] = chirps.listing("prelim", 2026, html)
    assert day == date(2026, 12, 10) and version == "2026-Dec-14 21:19"
