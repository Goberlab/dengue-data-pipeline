import gzip
import hashlib
import json
from collections import Counter
from datetime import timedelta

import pytest

pytest.importorskip("python_calamine")

from dengue_panel import FeedError
from dengue_panel.manifest import cutoff
from worker import history, retrospective


def test_coverage_is_bound_to_named_source_years_and_column(tmp_path):
    assert retrospective.approved()
    review = tmp_path / "review.json"
    assert not retrospective.approved(review)
    original = json.loads(retrospective.REVIEW.read_text())
    for k, v in [
        ("source_sha256", "0" * 64),
        ("stage", "live"),
        ("years", [2025]),
        ("departments", ["20"]),
        ("column", "cases_confirmed"),
        ("decision", "quarantine"),
        ("source", "observatorio"),
        ("effective_at", cutoff(2026, 1).isoformat()),
    ]:
        review.write_text(json.dumps(dict(original, **{k: v})))
        with pytest.raises(FeedError):
            retrospective.approved(review)


def test_raw_cases_ignore_quoted_localities_and_keep_sentinels_national(tmp_path):
    csv = b'ano_ignore,localidad,ano,semana,tipo_dx,ubigeo\nfoo,"A,B",2024,1,C,200101\nbar,raw,2024,1,P,999999\n'
    path = tmp_path / "closed.gz"
    path.write_bytes(gzip.compress(csv))
    totals, confirmed, _ = history.inspect_release(path, hashlib.sha256(csv).hexdigest(), set())
    assert totals == Counter({(2024, "00"): 2, (2024, "20"): 1})
    assert confirmed == Counter({(2024, "20"): 1})
    with pytest.raises(FeedError, match="bytes changed"):
        history.inspect_release(path, "0" * 64, set())


def test_rejected_revisions_and_coverage_bounds():
    before = Counter({(2023, "14"): 1000})
    history.check_transition(before, Counter({(2023, "14"): 975}))
    with pytest.raises(FeedError):
        history.check_transition(before, Counter({(2023, "14"): 974}))
    with pytest.raises(FeedError):
        history.check_transition(before, Counter(), class_counts=True)
    for key in [("999999", 2025, 1), ("200101", 2026, 1), ("200101", 2024, 53)]:
        with pytest.raises(FeedError):
            retrospective.cell({}, {"200101"}, key)
    assert retrospective.cell({}, {"200101"}, ("200101", 2025, 53)) == 0


def test_earliest_lookback_and_year_crossing_are_required():
    periods = retrospective.calendar()
    history_start = periods.index((2023, 1)) - retrospective.HISTORY
    assert cutoff(*periods[history_start]) == cutoff(2023, 1) - timedelta(weeks=21)
    existing = {("200101", y, w) for y, w in periods[history_start:]}
    assert retrospective.complete(existing, {"200101"})
    assert retrospective.complete(existing - {("200101", 2025, 53)}, {"200101"})
    for missing in [("200101", *periods[history_start]), ("200101", 2025, 52)]:
        assert not retrospective.complete(existing - {missing}, {"200101"})
