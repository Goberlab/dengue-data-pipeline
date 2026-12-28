import json
from datetime import timedelta

import pytest

from dengue_panel import FeedError, NotReady, sync
from dengue_panel.manifest import issue_cutoff
from dengue_panel.publisher import publish


def edit(folder, **overrides):
    path = folder / "release.json"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), **overrides}))


def mutate(table, **changes):
    def update(tables):
        tables[table][0].update(changes)

    return update


@pytest.mark.parametrize(
    ("table", "changes"),
    [
        ("population", {"available_at": issue_cutoff("2026-W48")}),
        ("population", {"reference_year": 2027}),
        ("population", {"population": 0}),
        ("forecast_inputs", {"cases_resolved_available_at": issue_cutoff("2026-W48")}),
        ("forecast_inputs", {"era5_resolved_available_at": issue_cutoff("2026-W48")}),
        ("forecast_inputs", {"cases_total": 0, "cases_status": "held"}),
        ("forecast_inputs", {"cases_total": 0, "cases_resolved_snapshot_id": None}),
        ("forecast_inputs", {"cases_total": None, "cases_status": "recorded"}),
        ("forecast_inputs", {"cases_total": -1}),
        ("forecast_inputs", {"tmean": float("nan")}),
        ("forecast_inputs", {"humr": None}),
        ("forecast_inputs", {"ptot_era5": -0.1}),
        ("forecast_inputs", {"epi_year": 2024, "epi_week": 53}),
        ("forecast_inputs", {"epi_year": 2026, "epi_week": 49}),
        ("forecast_inputs", {"ubigeo": "999999"}),
        ("training_labels", {"label_status": "immature", "cases_total": 1}),
        ("training_labels", {"resolved_available_at": issue_cutoff("2026-W48")}),
    ],
)
def test_invalid_export_never_replaces_head(stage, table, changes):
    original = publish(stage())
    with pytest.raises(FeedError, match="Invalid value"):
        publish(stage(2, training=True, transform=mutate(table, **changes)))
    assert sync().pin == original.pin


def test_zero_and_missing_are_distinct_across_partitions(stage):
    def split(tables):
        first = tables.pop("forecast_inputs")[0]
        tables["forecast_inputs--a"] = [dict(first, cases_total=0)]
        tables["forecast_inputs--b"] = [
            dict(first, epi_week=52, cases_status="held", cases_total=None)
        ]

    publish(stage(transform=split))
    a = sync()
    assert a.table("forecast_inputs")["cases_total"].to_pylist() == [0, None]
    batches = list(a.batches("forecast_inputs", batch_size=1, columns=["cases_total"]))
    assert [b.column(0)[0].as_py() for b in batches] == [0, None]


def test_duplicate_frame_key_across_partitions_rejected(stage):
    def double(tables):
        tables["forecast_inputs--another"] = tables["forecast_inputs"]

    with pytest.raises(FeedError, match="Duplicate key"):
        publish(stage(transform=double))


def test_stale_weather_cannot_replace_exact_week(stage):
    folder = stage(forecast=True)
    edit(folder, forecast_weeks={"cases": ["2025-W53"], "era5": ["2026-W01"]})
    with pytest.raises(FeedError, match="Incomplete weather coverage for tmean"):
        publish(folder)
    edit(folder, forecast_weeks={"cases": ["2025-W53"], "era5": ["2026-W49"]})
    with pytest.raises(FeedError, match="extends past"):
        publish(folder)


def test_approved_forecast_needs_a_full_pilot_and_requested_weeks(stage):
    def shorten(tables):
        rows = tables["forecast_inputs"]
        tables["forecast_inputs"] = rows + [dict(item, epi_week=52) for item in rows]
        tables["forecast_inputs"].pop(0)

    with pytest.raises(FeedError, match="same districts|Incomplete"):
        publish(stage(forecast=True, transform=shorten))
    folder = stage(2)
    edit(folder, forecast_ready=True)
    with pytest.raises(FeedError, match="Missing exact forecast"):
        publish(folder)


def test_shadow_cannot_silently_claim_complete_training(stage):
    folder = stage()
    edit(folder, training_mode="strict_as_of")
    with pytest.raises(FeedError, match="Incomplete training"):
        publish(folder)
    with pytest.raises(FeedError, match="No usable training labels"):
        publish(
            stage(
                2,
                training=True,
                transform=mutate("training_labels", cases_total=None, label_status="immature"),
            )
        )


def test_cutoff_excludes_equality_and_allows_previous_microsecond(stage):
    last = issue_cutoff("2026-W48") - timedelta(microseconds=1)
    publish(stage(transform=mutate("forecast_inputs", cases_resolved_available_at=last)))
    assert sync().table("forecast_inputs").num_rows == 1


def retrospective(stage, *, lag=1, fit=2, issue=52, target=1):
    """SE 52 of 2025, target SE 1 of 2026. The intervening week is SE 53."""
    import hashlib

    import pyarrow as pa
    import pyarrow.parquet as pq

    from dengue_panel.validation import INPUT, LABEL, POPULATION, UTC

    folder = stage(training=True)
    meta = json.loads((folder / "release.json").read_bytes())
    meta.update(
        schema_version=2,
        training_mode="closed_retrospective",
        closed_snapshot_id="example-snapshot",
        k_lag=lag,
    )
    for name, fields in [
        ("training_inputs", dict(INPUT, era5_proxy_first_available_at=UTC)),
        ("training_labels", LABEL),
        ("population", POPULATION),
    ]:
        path = folder / f"{name}.parquet"
        row = pq.read_table(path).to_pylist()[0]
        if name == "training_labels":
            row.update(fit_epi_year=2026, fit_epi_week=fit, epi_week=target)
        else:
            row.update(issue_epi_year=2025, issue_epi_week=issue)
            before = issue_cutoff(f"2025-W{issue:02}") - timedelta(hours=12)
            if name == "training_inputs":
                row.update(epi_week=50, era5_proxy_first_available_at=before)
            else:
                row.update(available_at=before)
        pq.write_table(pa.Table.from_pylist([row], schema=pa.schema(fields)), path)
        meta["files"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (folder / "release.json").write_text(json.dumps(meta))
    return folder


def test_retrospective_future_label_uses_fit_week_not_example_week(stage):
    folder = retrospective(stage)
    publish(folder)
    with pytest.raises(NotReady, match="explicit"):
        sync(require="training")
    assert "training_labels" not in sync().receipt()["tables"]
    with pytest.raises(NotReady):
        sync().table("training_inputs")
    b = sync(require="training", replay_mode="closed_retrospective")
    assert "training" in b.receipt()["ready_for"]
    assert "inputs:era5_final_as_t_proxy" in b.receipt()["relaxed_gates"]
    assert b.table("training_inputs").schema.metadata[b"replay_mode"] == b"closed_retrospective"
    assert b.table("population").schema.metadata[b"replay_mode"] == b"strict_as_of"
    assert next(b.batches("training_labels")).schema.metadata[b"k_lag"] == b"1"
    assert b.table("training_labels")["cases_total"].to_pylist() == [4]
    assert b.receipt()["k_lag"] == 1
    assert b.receipt()["training_mode"] == "closed_retrospective"
    assert b.receipt()["closed_snapshot_id"] == "example-snapshot"


@pytest.mark.parametrize("args", [{"fit": 1}, {"lag": 2}, {"fit": 47}, {"issue": 50}])
def test_retrospective_immaturity_or_live_fit_week_block_promotion(stage, args):
    with pytest.raises(FeedError, match="Invalid value"):
        publish(retrospective(stage, **args))


def test_retrospective_rejects_mixed_snapshots(stage):
    path = retrospective(stage)
    edit(path, closed_snapshot_id="different")
    with pytest.raises(FeedError, match="declared pin"):
        publish(path)


def test_retrospective_opt_in_works_on_cli_and_model_project(stage):
    import subprocess

    from examples.model_inputs import read_for_model

    publish(retrospective(stage))
    command = ["dengue", "sync", "--require", "training"]
    denied = subprocess.run(command, capture_output=True, check=False)
    assert not denied.stdout and denied.returncode == 3
    result = subprocess.run(
        [*command, "--replay-mode", "closed_retrospective"], capture_output=True, check=True
    )
    receipt = json.loads(result.stdout)
    assert (
        receipt["ready_for"] == ["training"] and receipt["training_mode"] == "closed_retrospective"
    )
    with pytest.raises(NotReady):
        read_for_model("training")
    pin, inputs, labels = read_for_model("training", replay_mode="closed_retrospective")
    for table in (inputs, labels):
        assert table.schema.metadata[b"pin"].decode() == pin
        assert table.schema.metadata[b"replay_mode"] == b"closed_retrospective"
        assert json.loads(table.schema.metadata[b"relaxed_gates"]) == receipt["relaxed_gates"]


def test_partial_retrospective_export_never_reaches_github(stage):
    from dengue_panel.github import distribute

    partial = publish(retrospective(stage))
    with pytest.raises(FeedError, match="21 prior"):
        distribute(partial.root, partial.pin)
