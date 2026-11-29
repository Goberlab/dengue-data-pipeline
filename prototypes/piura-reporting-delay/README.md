# Piura reporting-delay prototype (ticket #12)

Throwaway scripts that measure the reporting delay in DIRESA Piura's vector-borne case file (`dataset_metaxenicas_saneada020726.csv`, 2023 to June 2026), test its system-entry date against the CDC extract frozen at 2023 SE 19, and match its counts and `UBIGEO` against the national datosabiertos file.

Findings and recommendations: [`docs/prototypes/piura-reporting-delay.md`](../../docs/prototypes/piura-reporting-delay.md).

Derived parquet files and `analyze_output.txt` live outside git under `data/prototypes/piura-reporting-delay/`.

## Scripts (PEP 723, run with `uv run`)

1. `load.py`: writes the Piura file with parsed dates and MINSA epi-weeks, the national file's rows from 2022, and the epi-week calendar, all as parquet.
2. `analyze.py`: prints every table behind the findings doc. Run `uv run prototypes/piura-reporting-delay/analyze.py | tee data/prototypes/piura-reporting-delay/analyze_output.txt`.
3. `charts.py`: writes the three PNGs in `docs/prototypes/piura-reporting-delay/`.
