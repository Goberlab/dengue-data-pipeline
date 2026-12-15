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
        return result


def read_for_model(purpose: Literal["training", "forecast"], **options):
    """One bounded pilot read. The modeler chooses lags, horizons and target joins."""
    build = sync(require=purpose, **options)
    inputs = attach_population(build.table(f"{purpose}_inputs"), build.table("population"))
    labels = build.table("training_labels") if purpose == "training" else None
    return build.pin, inputs, labels
