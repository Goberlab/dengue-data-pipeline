# Panel storage benchmark for #20

See the [approved stack decision](stack-proposal.md) for the storage layout and replay requirements.

Run `uv run prototypes/panel-storage/benchmark.py` at the repository root with
the #9 release at `data/prototypes/case-file-regimes/release_2026-10-22.parquet`.
The script checks the SHA-256 from [#17](https://github.com/Goberlab/dengue-data-pipeline/blob/prototype/as-of-replay/prototypes/as-of-replay/source_sha256.json).
It writes only temporary files.

DuckDB grouped 1,065,274 national case rows into 87,369 observed district
and onset week pairs in 77 ms on an Apple M5 with two DuckDB threads.
The projection includes total, confirmed, probable and remapped counts.
It applies the 2009 SE 53 correction. It omits slice metadata, revisions,
coverage and status resolution. No missing district-week gets a count.

PyArrow wrote Zstandard Parquet in onset epi-year, onset epi-week and
UBIGEO order with at most 65,536 rows per row group. Both layouts read
back identically, including column types. A separate round trip checks
a leading zero, UTC microseconds, null versus zero and null versus empty list.

| Local layout | Bytes | Write incl. splitting | History | 2024 | Pilot 2024 SE 10 |
|---|---:|---:|---:|---:|---:|
| One file | 236,817 | 13 ms | 1.26 ms | 0.81 ms | 1.04 ms |
| 26 yearly files, scan directory | 303,636 | 31 ms | 2.41 ms | 2.12 ms | 2.29 ms |
| Same yearly files, open 2024 directly | same | same | n/a | 0.62 ms | 0.84 ms |

Reads are medians of 20 warm queries after one warmup per query.
History and 2024 sum total and probable counts. The pilot query returns
district counts in UBIGEO order. Each result must match the in-memory query.

Keep closed cases together. Opening a known year saves about 0.2 ms on
the narrower queries. For live cases and climate the reason to split by
epi-year is to limit rewrites. This benchmark measures local reads of one
closed release. Recheck with a national weekly increment and a pinned
as-of frame before setting production time or memory budgets.
