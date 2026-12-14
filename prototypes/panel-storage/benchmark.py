# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["duckdb==2.0.1", "pyarrow==26.0.1"]
# ///
"""Compare local Parquet layouts on the national #9 release. Run from repo root."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

SOURCE = Path("data/prototypes/case-file-regimes/release_2026-10-22.parquet")
db = duckdb.connect(config={"threads": 2})
db.execute("SET TimeZone='UTC'")
assert sha256(SOURCE.read_bytes()).hexdigest() == (
    "f631eac7a79810dcdecf3306ab6ad8ecabf79805ac1bd4ca43daae58b9f82639"
)
start = perf_counter()
# Only observed groups in this release. No roster expansion or inferred zeros.
facts = db.sql("""
    SELECT ubigeo, ano::SMALLINT AS onset_epi_year,
           CASE WHEN ano='2009' AND semana::INT=53 THEN 1
                ELSE semana::INT END::TINYINT AS onset_epi_week,
           count(*)::INT AS cases_total,
           countif(tipo_dx='C')::INT AS cases_confirmed,
           countif(tipo_dx='P')::INT AS cases_probable,
           countif(ano='2009' AND semana::INT=53)::INT AS remapped_cases
    FROM read_parquet(?) WHERE ubigeo <> '999999'
    GROUP BY ALL ORDER BY onset_epi_year, onset_epi_week, ubigeo
""", params=[str(SOURCE)]).to_arrow_table()
print("grouped rows", len(facts), "seconds", perf_counter() - start)
db.register("facts", facts)
queries = {
    "history": "SELECT sum(cases_total), sum(cases_probable) FROM data",
    "year": "SELECT sum(cases_total), sum(cases_probable) FROM data WHERE onset_epi_year=2024",
    "pilot": """SELECT ubigeo, cases_total FROM data WHERE onset_epi_year=2024
                AND onset_epi_week=10 AND left(ubigeo,2) IN ('14','20','24') ORDER BY ubigeo""",
}
expected = {k: db.sql(q.replace("FROM data", "FROM facts")).fetchall() for k, q in queries.items()}

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    # Cover types absent from the projection, including null versus empty.
    probe = pa.table({
        "ubigeo": ["010101", "010101"],
        "available_at": pa.array([datetime(2026, 1, 1, 5, 0, 0, 1, timezone.utc), None],
                                 type=pa.timestamp("us", tz="UTC")),
        "counts": pa.array([None, 0], type=pa.int32()),
        "ids": pa.array([None, []], type=pa.list_(pa.string())),
    })
    pq.write_table(probe, root / "probe.parquet", compression="zstd")
    assert db.read_parquet(str(root / "probe.parquet")).to_arrow_table().equals(probe)
    years = db.sql("SELECT DISTINCT onset_epi_year FROM facts ORDER BY 1").fetchall()
    for layout in ("single", "yearly"):
        folder = root / layout
        folder.mkdir()
        start = perf_counter()
        for year, in years if layout == "yearly" else [(None,)]:
            part = facts if year is None else facts.filter(pc.equal(facts["onset_epi_year"], year))
            pq.write_table(part, folder / f"{year}.parquet", compression="zstd", row_group_size=65536)
        print(layout, "write seconds", perf_counter() - start,
              "bytes", sum(p.stat().st_size for p in folder.iterdir()))
        db.read_parquet(str(folder / "*.parquet")).create_view("data", replace=True)
        assert db.sql("SELECT * FROM data ORDER BY onset_epi_year, onset_epi_week, ubigeo").to_arrow_table().equals(facts)
        runs = list(queries.items())
        if layout == "yearly":
            db.read_parquet(str(folder / "2024.parquet")).create_view("direct")
            runs.extend((k, q.replace("FROM data", "FROM direct"))
                        for k, q in queries.items() if k != "history")
        for name, sql in runs:
            times = []
            for _ in range(21):
                start = perf_counter()
                result = db.execute(sql).fetchall()
                times.append(perf_counter() - start)
                assert result == expected[name]
            print(name, "direct" if "FROM direct" in sql else "glob", "median ms", median(times[1:]) * 1000)
