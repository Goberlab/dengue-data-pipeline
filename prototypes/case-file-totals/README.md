# Case-file totals prototype (ticket #10)

Throwaway scripts that compare the national dengue case file's yearly totals with CDC Perú's published figures, nationally and for Piura, Tumbes and Lambayeque.

Findings and recommendations: [`docs/prototypes/case-file-totals.md`](../../docs/prototypes/case-file-totals.md).

## Files

- `official_totals.csv`: figures copied by hand from CDC bulletins, dengue reports and salas, plus WHO and OpenDengue. One row per year, geography and source, tagged `live` (the year's own year-end report), `closed` (a later report's prior-year column) or `secondary`. `geo_basis` says whether a pilot figure is by department or by notifying directorate. `published` is the PDF creation date, or the month where the PDF has none. The `ref` column names the table each number came from. Earlier closed figures that CDC later revised are kept, so the release-check replay can use what was known on each date.
- `compare.py` (PEP 723, `uv run`): joins those figures to the file's row counts and prints the comparison tables, rows per year in each release, and 2025 rows by onset week.
- `charts.py`: writes `docs/prototypes/case-file-totals/live-vs-closed.png`.

Both scripts read the release parquet files written by #9's loader (`prototypes/case-file-regimes/load.py` on branch `prototype/case-file-regimes`) into `data/prototypes/case-file-regimes/`. The data folder is gitignored; from a worktree, set `DENGUE_DATA` to the checkout's `data/`. Source PDFs live outside git under `data/raw/`.
