"""Minimum checks at the delivery boundary for national as-of exports.

This checks the producer's resolved frames. It cannot reconstruct coverage, split
evidence or the modeler's requested weather lookback from a resolved frame.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .manifest import FeedError, Release, check

UTC = pa.timestamp("us", tz="UTC")
ISSUE = {"issue_epi_year": pa.int16(), "issue_epi_week": pa.int8(), "ubigeo": pa.string()}
OBSERVATION = {"epi_year": pa.int16(), "epi_week": pa.int8()}
WEATHER = ("tmean", "tmin", "tmax", "humr", "ptot_era5")
INPUT = {
    **ISSUE,
    **OBSERVATION,
    "cases_total": pa.int32(),
    "cases_status": pa.string(),
    "cases_resolved_snapshot_id": pa.string(),
    "cases_resolved_available_at": UTC,
    "era5_resolved_available_at": UTC,
    **dict.fromkeys(WEATHER, pa.float64()),
}
POPULATION = {
    **ISSUE,
    "reference_year": pa.int16(),
    "population": pa.int64(),
    "population_release_id": pa.string(),
    "available_at": UTC,
}
LABEL = {
    **OBSERVATION,
    "ubigeo": pa.string(),
    "fit_epi_year": pa.int16(),
    "fit_epi_week": pa.int8(),
    "cases_total": pa.int32(),
    "label_status": pa.string(),
    "resolved_snapshot_id": pa.string(),
    "resolved_available_at": UTC,
}
SCHEMAS = {
    "forecast_inputs": INPUT,
    "training_inputs": INPUT,
    "population": POPULATION,
    "training_labels": LABEL,
}


def _check_rows(con, table: str, keys: list[str], predicate: str) -> None:
    # All identifiers and predicates here are internal constants.
    duplicates = con.sql(
        f"SELECT 1 FROM {table} GROUP BY {','.join(keys)} HAVING count(*)>1 LIMIT 1"
    )
    check(not duplicates.fetchall(), f"Duplicate key in {table}")
    null_keys = " OR ".join(f"{key} IS NULL" for key in keys)
    invalid = con.sql(f"""
        SELECT 1 FROM {table} WHERE {null_keys}
        OR NOT regexp_full_match(ubigeo, '(0[1-9]|1[0-9]|2[0-5])[0-9]{{4}}')
        OR ({predicate}) IS NOT TRUE LIMIT 1""")
    check(not invalid.fetchall(), f"Invalid value, week, status or availability in {table}")


def _validate(con, release: Release, root: Path) -> None:
    con.execute("SET TimeZone='UTC'")
    con.execute("SET threads=2")
    con.execute("""
        CREATE MACRO week1(y) AS (make_date(y,1,4) - dayofweek(make_date(y,1,4))::INTEGER);
        CREATE MACRO week_end(y,w) AS (week1(y) + 7*w::INTEGER);
        CREATE MACRO valid_week(y,w) AS (y BETWEEN 1981 AND 9998 AND w BETWEEN 1 AND 53
                                        AND week_end(y,w) <= week1(y+1));
        CREATE MACRO cutoff(y,w) AS (week_end(y,w)::TIMESTAMPTZ + INTERVAL 5 HOUR)
    """)
    year = int(release.issue_week[:4])
    week = int(release.issue_week[-2:])
    issue = "valid_week(issue_epi_year, issue_epi_week)"
    occurrence = "valid_week(epi_year, epi_week)"
    gate = "cutoff(issue_epi_year,issue_epi_week)"
    end = f"cutoff({year},{week})"
    retrospective = release.training_mode == "closed_retrospective"
    for table, fields in SCHEMAS.items():
        paths = [str(a.path(root)) for a in release.assets if a.table == table]
        if not paths:
            continue
        schema = pq.read_schema(paths[0])
        required = dict(fields)
        if table == "training_inputs" and retrospective:
            required["era5_proxy_first_available_at"] = UTC
        for key, expected in required.items():
            check(
                key in schema.names and schema.field(key).type == expected,
                f"{table}.{key} must have type {expected}",
            )
        con.read_parquet(paths, hive_partitioning=False).create_view(table)
        if "climate_late_capture" in schema.names:
            check(
                schema.field("climate_late_capture").type == pa.bool_(),
                f"{table}.climate_late_capture must have type bool",
            )
        if retrospective and table in ("training_inputs", "training_labels"):
            snapshot = (
                "cases_resolved_snapshot_id"
                if table == "training_inputs"
                else "resolved_snapshot_id"
            )
            different = con.execute(
                f"""
                SELECT 1 FROM {table} WHERE cases_total IS NOT NULL
                AND {snapshot} IS DISTINCT FROM ? LIMIT 1
            """,
                [release.closed_snapshot_id],
            ).fetchall()
            check(not different, "Retrospective case snapshot differs from the declared pin")
        if table == "population":
            _check_rows(
                con,
                table,
                [*ISSUE, "reference_year"],
                f"""
                {issue} AND {gate} <= {end} AND reference_year BETWEEN 1900 AND issue_epi_year
                AND available_at < {gate} AND length(trim(population_release_id)) > 0
                AND (population IS NULL OR population > 0)""",
            )
            continue
        if table == "training_labels":
            label_gate = "cutoff(fit_epi_year,fit_epi_week)"
            timing = (
                f"{label_gate} < cutoff(2026,47)"
                f" AND (cases_total IS NULL OR cutoff(epi_year,epi_week) + "
                f"INTERVAL {7 * release.k_lag} DAY <= {label_gate})"
                if retrospective
                else f"(resolved_available_at IS NULL OR resolved_available_at < {label_gate})"
            )
            _check_rows(
                con,
                table,
                ["fit_epi_year", "fit_epi_week", "ubigeo", *OBSERVATION],
                f"""
                {occurrence} AND valid_week(fit_epi_year,fit_epi_week)
                AND cutoff(epi_year,epi_week) <= {label_gate} AND {label_gate} <= {end}
                AND {timing} AND label_status IN ('available','immature','no_qualifying_cut',
                                                        'excluded_fallback','null_cell')
                AND ((label_status = 'available' AND cases_total >= 0 AND resolved_available_at IS NOT NULL
                      AND length(trim(resolved_snapshot_id)) > 0)
                  OR (label_status <> 'available' AND cases_total IS NULL))""",
            )
            continue

        case_gate = f"(cases_resolved_available_at IS NULL OR cases_resolved_available_at < {gate})"
        weather_gate = (
            f"(era5_resolved_available_at IS NULL OR era5_resolved_available_at < {gate})"
        )
        late_flag = "TRUE"
        issue_gate = f"{gate} <= {end}"
        missing = " AND ".join(f"{w} IS NULL" for w in WEATHER)
        present = " AND ".join(f"isfinite({w})" for w in WEATHER)
        if table == "forecast_inputs":
            issue_gate = f"{gate} = {end}"
            # Live issue only: a completed observation week, including the
            # issued week, may carry a late reanalysis capture. The stamp stays
            # the real capture time. A week after the issue cutoff stays out.
            if "climate_late_capture" in schema.names:
                check(
                    "climate_stage" in schema.names,
                    "forecast_inputs.climate_stage is required with climate_late_capture",
                )
                completed_week = f"cutoff(epi_year,epi_week) <= {gate}"
                late_ok = (
                    f"climate_late_capture IS TRUE AND era5_resolved_available_at IS NOT NULL"
                    f" AND era5_resolved_available_at >= {gate} AND {completed_week}"
                    f" AND climate_stage = 'reanalisis' AND {present}"
                )
                weather_gate = (
                    f"(era5_resolved_available_at IS NULL OR era5_resolved_available_at < {gate}"
                    f" OR ({late_ok}))"
                )
                late_flag = f"(climate_late_capture IS NOT TRUE OR ({late_ok}))"
        elif retrospective:
            case_gate = (
                f"{gate} < cutoff(2026,47) AND (cases_total IS NULL OR "
                f"cutoff(epi_year,epi_week) + INTERVAL {7 * release.k_lag} DAY <= {gate})"
            )
            weather_gate = (
                f"(era5_resolved_available_at IS NULL OR era5_proxy_first_available_at < {gate})"
            )
        if table == "training_inputs" and "climate_late_capture" in schema.names:
            late_flag = "climate_late_capture IS NOT TRUE"
        _check_rows(
            con,
            table,
            [*ISSUE, *OBSERVATION],
            f"""
            {issue} AND {occurrence} AND cutoff(epi_year,epi_week) <= {gate} AND {issue_gate}
            AND {case_gate} AND {weather_gate} AND {late_flag}
            AND cases_status IN ('recorded','held','not_covered','not_created','split_pending')
            AND ((cases_status='recorded' AND cases_total >= 0 AND cases_resolved_available_at IS NOT NULL
                  AND length(trim(cases_resolved_snapshot_id)) > 0)
              OR (cases_status<>'recorded' AND cases_total IS NULL))
            AND (({missing}) OR ({present} AND era5_resolved_available_at IS NOT NULL
               AND tmin <= tmean AND tmean <= tmax AND humr BETWEEN 0 AND 100 AND ptot_era5 >= 0))""",
        )

    if release.forecast_ready:
        # The consumer specifies lags. The delivery check never substitutes the
        # most recent available observation for the one the consumer requested.
        roster = con.sql("SELECT count(DISTINCT ubigeo) FROM forecast_inputs").fetchall()
        weather = con.sql(
            "SELECT count(DISTINCT ubigeo) FROM forecast_inputs WHERE tmean IS NOT NULL"
        ).fetchall()
        check(roster[0][0] > 0, "Forecast inputs have no districts")
        check(weather[0][0] > 0, "Forecast inputs have no ERA5-Land coverage")
        for requested in release.forecast_weeks.cases:
            result = con.execute(
                """
                SELECT count(DISTINCT ubigeo) FROM forecast_inputs
                WHERE epi_year=? AND epi_week=?
                """,
                [int(requested[:4]), int(requested[-2:])],
            ).fetchall()
            check(result == roster, f"Incomplete national coverage for cases_total in {requested}")
        for requested in release.forecast_weeks.era5:
            result = con.execute(
                """
                SELECT count(DISTINCT ubigeo) FROM forecast_inputs
                WHERE epi_year=? AND epi_week=? AND tmean IS NOT NULL
                """,
                [int(requested[:4]), int(requested[-2:])],
            ).fetchall()
            check(result == weather, f"Incomplete weather coverage for tmean in {requested}")
        shared = con.sql("""
            SELECT count(*) FROM (
                SELECT epi_year, epi_week, count(DISTINCT ubigeo) AS n
                FROM forecast_inputs GROUP BY 1, 2
            ) WHERE n <> (SELECT count(DISTINCT ubigeo) FROM forecast_inputs)
        """).fetchall()
        check(shared == [(0,)], "Forecast weeks do not share the same districts")
    # A transport receipt must never advertise an entire missing family as usable.
    for table, ready in [
        ("training_inputs", release.training_mode is not None),
        ("forecast_inputs", release.forecast_ready),
    ]:
        if not ready:
            continue
        if table == "training_inputs":
            bad = con.sql(f"""
                WITH needs AS (SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM {table}),
                known AS (SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM population
                          WHERE population IS NOT NULL)
                SELECT 1 FROM needs ANTI JOIN known USING(issue_epi_year,issue_epi_week,ubigeo) LIMIT 1""")
            check(not bad.fetchall(), f"No eligible population for a district in {table}")
            empty = con.sql(f"""SELECT 1 FROM {table} GROUP BY issue_epi_year,issue_epi_week,ubigeo
                                HAVING count(cases_total)=0 OR count(tmean)=0 LIMIT 1""")
            check(not empty.fetchall(), f"Missing case or weather history in {table}")
            continue
        missing_rows = con.sql("""
            WITH needs AS (SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM forecast_inputs),
            known AS (SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM population)
            SELECT 1 FROM needs ANTI JOIN known USING(issue_epi_year,issue_epi_week,ubigeo) LIMIT 1""")
        check(not missing_rows.fetchall(), "No population row for a forecast district")
        pop_share = con.sql("""
            WITH roster AS (SELECT count(DISTINCT ubigeo) AS n FROM forecast_inputs),
            known AS (SELECT count(DISTINCT ubigeo) AS n FROM population WHERE population IS NOT NULL)
            SELECT known.n, roster.n FROM known, roster
        """).fetchall()
        covered, total = pop_share[0]
        check(total == 0 or covered / total >= 0.99, "National population coverage below 99%")
        weather_without_population = con.sql("""
            WITH weather AS (
                SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM forecast_inputs
                WHERE tmean IS NOT NULL
            ), known AS (
                SELECT DISTINCT issue_epi_year,issue_epi_week,ubigeo FROM population
                WHERE population IS NOT NULL
            )
            SELECT 1 FROM weather ANTI JOIN known USING(issue_epi_year,issue_epi_week,ubigeo) LIMIT 1""")
        check(
            not weather_without_population.fetchall(),
            "No eligible population for a weather-covered district",
        )
        # Incomplete national ERA5 history stays null. The requested forecast
        # weather week is checked above. Training inputs still need a full series.
        weather_share = con.sql("""
            WITH roster AS (SELECT count(DISTINCT ubigeo) AS n FROM forecast_inputs),
            known AS (SELECT count(DISTINCT ubigeo) AS n FROM forecast_inputs WHERE tmean IS NOT NULL)
            SELECT known.n, roster.n FROM known, roster
        """).fetchall()
        wx_covered, wx_total = weather_share[0]
        if wx_total and wx_covered > 116 and release.forecast_weeks:
            requested = release.forecast_weeks.era5[-1]
            week_share = con.execute(
                """
                SELECT count(DISTINCT ubigeo) FROM forecast_inputs
                WHERE epi_year=? AND epi_week=? AND tmean IS NOT NULL
                """,
                [int(requested[:4]), int(requested[-2:])],
            ).fetchall()[0][0]
            check(week_share / wx_total >= 0.95, "National weather coverage below 95%")
    if release.training_mode:
        check(
            con.sql("SELECT count(cases_total) FROM training_labels").fetchall()[0][0] > 0,
            "No usable training labels",
        )


def _check_pilot_training(con):
    """The initial pilot exports all issues, including weeks without a later target."""
    bad = con.sql("""
        SELECT 1 FROM training_inputs GROUP BY issue_epi_year,issue_epi_week,ubigeo
        HAVING count(*)<>21 OR count(cases_total)<>21 OR count(tmean)<>21
           OR min(week_end(issue_epi_year,issue_epi_week)-week_end(epi_year,epi_week))<>7
           OR max(week_end(issue_epi_year,issue_epi_week)-week_end(epi_year,epi_week))<>147
        LIMIT 1""")
    check(not bad.fetchall(), "Expected each of the 21 prior observation weeks")
    # Row and uniqueness checks above ensure 116 × 157 distinct keys cover the
    # entire three-year calendar. The input and label grids must be identical.
    labels = con.sql("""
        SELECT count(*),count(DISTINCT ubigeo),count(cases_total),
               count_if(epi_year NOT BETWEEN 2023 AND 2025 OR fit_epi_year<>2026 OR fit_epi_week<>2)
        FROM training_labels""").fetchall()
    check(
        labels == [(18212, 116, 18212, 0)],
        "Expected 116 districts and 157 closed label weeks at 2026 SE 2",
    )
    mismatch = con.sql("""
        WITH issues AS (SELECT DISTINCT issue_epi_year AS y,issue_epi_week AS w,ubigeo
                        FROM training_inputs)
        SELECT 1 FROM issues i FULL JOIN training_labels l
          ON i.y=l.epi_year AND i.w=l.epi_week AND i.ubigeo=l.ubigeo
        WHERE i.ubigeo IS NULL OR l.ubigeo IS NULL LIMIT 1""")
    check(not mismatch.fetchall(), "Pilot input and label coverage differ")


def validate_frames(release: Release, root: Path, *, distribution: bool = False) -> None:
    try:
        with duckdb.connect() as con:
            _validate(con, release, root)
            if distribution and release.training_mode == "closed_retrospective":
                _check_pilot_training(con)
    except (duckdb.Error, pa.ArrowException) as exc:
        raise FeedError(f"Unable to check exported frames: {exc}") from exc
