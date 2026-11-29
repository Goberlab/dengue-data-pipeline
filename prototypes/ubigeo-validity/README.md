# Ubigeo validity prototype (ticket #11)

Throwaway scripts that check the national case file's `ubigeo` against INEI's SISCONCODE code lists (2010 to 2026) and the 72 district creations from the district geography research (#7), to settle what the code means and how district splits show up.

Findings: [`docs/prototypes/ubigeo-validity.md`](../../docs/prototypes/ubigeo-validity.md).

Data stays outside git. The scripts read `data/raw/` and write `data/prototypes/ubigeo-validity/` in the main checkout; set `DENGUE_DATA` to point elsewhere. The case file is expected at `data/raw/datosabiertos-dengue-current-20261022/datos_abiertos_vigilancia_dengue_2000_2025_0.csv`.

## Scripts (PEP 723, run with `uv run`)

1. `load.py`: parses the case file and the eight SISCONCODE exports into parquet.
2. `analyze.py`: prints every table behind the findings (dictionary wording, code checks, re-keyed codes, created vs first coded, split families, pilot detail, coverage, notifying DIRESA, orphan locality codes) and writes CSVs.
3. `charts.py`: writes `docs/prototypes/ubigeo-validity/piura-split.png`.

`creations_2000_2026.csv` is the creations table from #7 in machine-readable form (small fixture, committed).
