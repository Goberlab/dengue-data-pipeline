# Case-file totals prototype (ticket #10)

Throwaway scripts that compare the national dengue case file's yearly totals with CDC Perú's published figures, nationally and for Piura, Tumbes and Lambayeque.

Findings and recommendations: [`docs/prototypes/case-file-totals.md`](../../docs/prototypes/case-file-totals.md).

## Files

- `official_totals.csv`: figures copied by hand from CDC bulletins, dengue reports and salas, plus WHO and OpenDengue. One row per year, geography and source, tagged `live` (the year's own year-end report), `closed` (a later report's prior-year column) or `secondary`. The `ref` column names the table each number came from.
- `compare.py` (PEP 723, `uv run`): joins those figures to the file's row counts and prints the comparison tables, rows per year in each release, and 2025 rows by onset week.
- `charts.py`: writes `docs/prototypes/case-file-totals/live-vs-closed.png`.

Both scripts read the release parquet files written by `prototypes/case-file-regimes/load.py` (ticket #9) into `data/prototypes/case-file-regimes/`. Source PDFs live outside git under `data/raw/`.
