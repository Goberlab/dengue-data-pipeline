"""Copy into the model project. This projection rule belongs to the modeler."""

from typing import Literal

import duckdb
import pyarrow as pa

from dengue_panel import sync
from dengue_panel.manifest import cutoff


def attach_population(inputs: pa.Table, projections: pa.Table) -> pa.Table:
    """Keep every input row, including districts with no eligible projection."""
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        db.register("observations", inputs)
        db.register("projections", projections)
        weeks = db.sql(
            "SELECT DISTINCT issue_epi_year, issue_epi_week FROM observations"
        ).fetchall()
        times = pa.table(
            {
                "issue_epi_year": [y for y, w in weeks],
                "issue_epi_week": [w for y, w in weeks],
                "forecast_cutoff": pa.array(
                    [cutoff(y, w) for y, w in weeks], type=pa.timestamp("us", tz="UTC")
                ),
            }
        )
        db.register("cutoffs", times)
        result = db.sql("""
            WITH eligible AS (
                SELECT * FROM projections JOIN cutoffs USING (issue_epi_year, issue_epi_week)
                WHERE available_at < forecast_cutoff AND reference_year <= issue_epi_year
            ), chosen AS (
                SELECT issue_epi_year, issue_epi_week, ubigeo, population AS selected_population,
                       CASE WHEN reference_year = issue_epi_year THEN population END AS same_year_population,
                       reference_year, issue_epi_year - reference_year AS reference_age_years,
                       reference_year < issue_epi_year AS prior_reference_year,
                       available_at AS population_available_at, population_release_id,
                       floor(epoch(forecast_cutoff - available_at)/86400)::INTEGER AS days_since_available
                FROM eligible WHERE population IS NOT NULL
                QUALIFY row_number() OVER (
                    PARTITION BY issue_epi_year, issue_epi_week, ubigeo
                    ORDER BY reference_year DESC, available_at DESC, population_release_id
                ) = 1
            )
            SELECT o.*, p.* EXCLUDE (issue_epi_year,issue_epi_week,ubigeo)
            FROM observations o LEFT JOIN chosen p USING (issue_epi_year,issue_epi_week,ubigeo)
            ORDER BY issue_epi_year, issue_epi_week, ubigeo, epi_year, epi_week
        """).to_arrow_table()
        if result.num_rows != inputs.num_rows:
            raise ValueError("Population join changed the number of input rows")
        return result.replace_schema_metadata(inputs.schema.metadata)


def read_for_model(purpose: Literal["training", "forecast"], **options):
    """One bounded pilot read. The modeler chooses lags, horizons and target joins."""
    build = sync(require=purpose, **options)
    inputs = attach_population(build.table(f"{purpose}_inputs"), build.table("population"))
    labels = build.table("training_labels") if purpose == "training" else None
    return build.pin, inputs, labels


def labels_for_fit(labels: pa.Table, year: int, week: int) -> pa.Table:
    """Filter the pilot's single-fit closed labels for an earlier walk-forward fold."""
    from datetime import timedelta

    stamps = labels.schema.metadata or {}
    if stamps.get(b"replay_mode") != b"closed_retrospective":
        raise ValueError("Only the closed retrospective export can be filtered this way")
    fit = cutoff(year, week)
    if fit > cutoff(2026, 2):
        raise ValueError("A later fit requires a new label export")
    latest = fit - timedelta(weeks=int(stamps[b"k_lag"]))
    mask = [
        status == "available" and cutoff(y, w) <= latest
        for y, w, status in zip(
            labels["epi_year"].to_pylist(),
            labels["epi_week"].to_pylist(),
            labels["label_status"].to_pylist(),
            strict=True,
        )
    ]
    return labels.filter(pa.array(mask, type=pa.bool_())).replace_schema_metadata(
        {**stamps, b"fold_fit_week": f"{year}-W{week:02}".encode()}
    )
