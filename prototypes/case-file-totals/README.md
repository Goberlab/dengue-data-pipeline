# Case-file totals prototype (ticket #10)

Throwaway scripts that compare the national dengue case file's yearly totals with CDC Perú's published figures, nationally and for Piura, Tumbes and Lambayeque.

Findings and recommendations: [`docs/prototypes/case-file-totals.md`](../../docs/prototypes/case-file-totals.md).

## Files

- `official_totals.csv`: figures copied by hand from CDC bulletins, dengue reports and salas, plus WHO and OpenDengue. One row per year, geography and source. `stage` is `live` (the year's own year-end report), `closed` (a later report's prior-year column) or `secondary`. `published` is the PDF creation date, or its modification date where it has none; `date_basis` says which, and either is only a lower bound on publication. `geo_basis` says whether a pilot figure is by department or by health directorate (the bulletin tables don't say whether that is the notifying facility's directorate or the case's). `table_type` separates tables from summary charts and figure labels, which disagree with CDC's own tables and are skipped by the release check. `ref` names the table each number came from. Closed figures that CDC later revised are kept, so the release-check replay can use what was known on each date.
- `compare.py` (PEP 723, `uv run`): joins those figures to the file's row counts and prints the comparison tables, a replay of the proposed release check on all five releases (with four asserted self-tests), rows per year in each release, 2025 rows by onset week, and the `diresa` counts the doc cites.
- `charts.py`: writes `docs/prototypes/case-file-totals/live-vs-closed.png`.

Both scripts read the release parquet files written by #9's loader (`prototypes/case-file-regimes/load.py` on branch `prototype/case-file-regimes`) into `data/prototypes/case-file-regimes/`. The data folder is gitignored; from a worktree, set `DENGUE_DATA` to the checkout's `data/`. Source PDFs live outside git under `data/raw/`.
