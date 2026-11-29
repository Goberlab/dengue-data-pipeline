# Case-file regimes prototype (ticket #9)

Throwaway scripts that profile the national dengue case file (`datos_abiertos_vigilancia_dengue_2000_2025_0.csv`) and its four earlier releases, to date the changes in case class, severity coding and surveillance practice from 2000 to 2025 and to settle a duplicates policy.

Findings and recommendations: [`docs/prototypes/case-file-regimes.md`](../../docs/prototypes/case-file-regimes.md).

Derived parquet files live outside git under `data/prototypes/case-file-regimes/`.

## Scripts (PEP 723, run with `uv run`)

1. `load.py`: parses the five releases into parquet. `localidad` is free text with stray quotes, so each line is split around it.
2. `analyze.py`: prints every table behind the findings doc: per-year class and coding profile, exact duplicates against a week-shuffled baseline, the GERESA Loreto case-ID match, release-to-release revisions, week 53, the 2023 SE 19 CDC extract against the closed file, year-end bulletins against the closed file, COVID-19 in 2020, outbreak peaks.
3. `charts.py`: writes the three PNGs in `docs/prototypes/case-file-regimes/`.
