from datetime import timedelta

import pyarrow as pa
import pytest

from dengue_panel import NotReady
from dengue_panel.manifest import issue_cutoff
from dengue_panel.publisher import publish
from examples.model_inputs import attach_population, read_for_model


def test_modeler_can_load_approved_training_with_one_call(stage):
    b = publish(stage(training=True))
    pin, observations, labels = read_for_model("training")
    assert pin == b.pin
    assert labels["cases_total"].to_pylist() == [4]
    row = observations.to_pylist()[0]
    assert row["cases_total"] == 1 and row["selected_population"] == 1000
    assert row["prior_reference_year"] and row["reference_age_years"] == 1
    assert row["same_year_population"] is None and row["days_since_available"] == 1
    assert "label_status" not in row
    with pytest.raises(NotReady):
        read_for_model("forecast")


def test_choice_uses_only_prior_publications_with_no_loss_of_rows():
    release = issue_cutoff("2024-W26")
    keys = [
        {"issue_epi_year": 2024, "issue_epi_week": w, "ubigeo": u}
        for w in [26, 27]
        for u in ["140101", "200101"]
    ]
    observations = pa.Table.from_pylist([dict(k, epi_year=2024, epi_week=12) for k in keys])
    candidates = pa.Table.from_pylist(
        [
            dict(
                k,
                reference_year=year,
                available_at=at,
                population=value,
                population_release_id=str(year),
            )
            for k in keys
            if k["ubigeo"] == "140101"
            for year, at, value in [
                (2023, release - timedelta(days=300), 1000),
                (2024, release, 1400),
                (2025, release - timedelta(days=1), 3000),
            ]
        ]
    )
    result = attach_population(observations, candidates)
    assert result.num_rows == 4
    assert result["selected_population"].to_pylist() == [1000, None, 1400, None]
    assert result["same_year_population"].to_pylist() == [None, None, 1400, None]
    assert result["reference_age_years"].to_pylist() == [1, None, 0, None]
    assert result["days_since_available"].to_pylist() == [300, None, 7, None]


def test_forecast_client_accepts_current_build_then_expires_it(stage, monkeypatch):
    from dengue_panel import client, sync

    class Clock:
        current = issue_cutoff("2026-W48")

        @classmethod
        def now(cls, zone):
            return cls.current.astimezone(zone)

    monkeypatch.setattr(client, "datetime", Clock)
    first = publish(stage(forecast=True))
    pin, inputs, labels = read_for_model("forecast")
    assert pin == first.pin and labels is None and inputs.num_rows == 116
    assert sync().receipt()["ready_for"] == ["forecast"]
    publish(stage(2))
    with pytest.raises(NotReady):
        read_for_model("forecast")
    assert sync(offline=True).pin == pin
    Clock.current += timedelta(weeks=1)
    with pytest.raises(NotReady, match="Stale"):
        read_for_model("forecast", offline=True, pin=pin)


def test_fold_labels_use_minsa_calendar_and_original_lag():
    from examples.model_inputs import labels_for_fit

    labels = pa.table(
        {
            "epi_year": [2024, 2024, 2025, 2026],
            "epi_week": [26, 27, 53, 1],
            "label_status": ["available"] * 4,
            "cases_total": [10, 20, 30, 40],
        }
    )
    with pytest.raises(ValueError, match="closed retrospective"):
        labels_for_fit(labels, 2024, 27)
    labels = labels.replace_schema_metadata(
        {b"replay_mode": b"closed_retrospective", b"k_lag": b"1"}
    )
    assert labels_for_fit(labels, 2024, 27)["cases_total"].to_pylist() == [10]
    assert labels_for_fit(labels, 2026, 1)["cases_total"].to_pylist() == [10, 20, 30]
    assert labels_for_fit(labels, 2026, 2)["cases_total"].to_pylist() == [10, 20, 30, 40]
    with pytest.raises(ValueError, match="later fit"):
        labels_for_fit(labels, 2026, 3)
