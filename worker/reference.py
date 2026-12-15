"""Prepare the small pilot reference inputs for the private archive, outside Git."""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from dengue_panel.manifest import check, json_bytes

from .weather import sha

INPUTS = {
    "delivery-review/population-as-of.parquet": "21438838454d20aa614127eb2d37e44d776bc8d2a34b718a6b17a9dc2710b4a4",
    "prototypes/piura-reporting-delay/piura.parquet": "475151c898151386f9af0c502271e4f6321a7e7df361abc78367a82400a118e2",
    "prototypes/ubigeo-validity/sisconcode.parquet": "77b7d3afcd38465a04b9e8fbd7b2736a3a45f44658ee4db6b41868f1ade7899b",
}


def prepare(data: Path, directory: Path):
    """Keep projection vintages and diagnostic aggregates, never individual reports."""
    sources = [data / p for p in INPUTS]
    for path, expected in zip(sources, INPUTS.values(), strict=True):
        check(sha(path) == expected, "Research input has changed. Recheck the source edition.")
    directory.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        for name, path in zip(("selections", "regional", "districts"), sources, strict=True):
            db.read_parquet(str(path)).create_view(name)
        db.execute("""CREATE TEMP VIEW roster AS SELECT DISTINCT ubigeo
            FROM districts WHERE version=9 AND left(ubigeo,2) IN ('14','20','24')""")
        check(db.sql("SELECT count(*) FROM roster").fetchall() == [(116,)], "Pilot changed")
        # Recover each verified publication's distinct reference-year values. No issue-week
        # carry-forward, population age or model features are stored in the source catalog.
        editions = db.sql("""
            SELECT DISTINCT s.ubigeo, reference_year, selected_population AS population,
                   population_release AS population_release_id, available_at,
                   available_at_provenance, available_at_imputed
            FROM selections s JOIN roster USING(ubigeo)
            ORDER BY available_at,ubigeo
        """).to_arrow_table()
        check(editions.num_rows == 116 * 6, "Expected six checked projection editions")
        # 20801 is 020801 (Casma, Áncash). Restore the missing leading zero before
        # testing the department, then require membership in the exact roster.
        delay = db.sql("""
            WITH coded AS (
                SELECT * REPLACE (lpad(ubigeo,6,'0') AS ubigeo) FROM regional
                WHERE regexp_full_match(ubigeo,'[0-9]{5,6}')
            )
            SELECT ubigeo, onset_year::SMALLINT AS onset_epi_year,
                   onset_week::TINYINT AS onset_epi_week, entered AS entry_day, cut AS cut_date,
                   entered<onset AS entry_before_onset, count(*)::INTEGER AS reported_cases,
                   TIMESTAMPTZ '2026-07-03 05:00:00+00' AS available_at,
                   CASE WHEN onset_year=2026 THEN 'C+P at the 2026-07-01 cut'
                        ELSE 'C+P at the regional cut' END AS basis
            FROM coded JOIN roster USING(ubigeo)
            WHERE DIAGNOSTIC LIKE 'A97%' AND ubigeo LIKE '20%' AND TIPO_DX IN ('C','P')
            GROUP BY ALL ORDER BY ubigeo,onset_epi_year,onset_epi_week,entry_day,cut_date,entry_before_onset
        """).to_arrow_table()
        check(sum(delay["reported_cases"].to_pylist()) == 117999, "Piura total changed")
        files = {}
        for name, table in (("projection_editions", editions), ("piura_delay", delay)):
            dest = directory / (name + ".parquet")
            pq.write_table(table, dest, compression="zstd")
            files[dest.name] = sha(dest)
    (directory / "sources.json").write_bytes(json_bytes({"sources": INPUTS, "exports": files}))
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default=Path("data"), type=Path)
    parser.add_argument("--output", default=Path("data/pilot-reference"), type=Path)
    args = parser.parse_args()
    print(prepare(args.data, args.output))
