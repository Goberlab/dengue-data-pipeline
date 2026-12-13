# Sala diaria after the move to Shiny

On 13 December 2026 I checked the [new app](https://app7.dge.gob.pe/maps2/shiny_sala_diaria_web/?enf=dengue) for [#40](https://github.com/Goberlab/dengue-data-pipeline/issues/40). Rebuild the daily capture. Save the six national Excel exports once per printed cut. They preserve the daily case-class split, clinical forms, deaths and partial epi-week totals that the weekly releases cannot reconstruct. Leave the old releases intact.

The new app **does** show district × epi-week counts after filtering. It gives names alone, omits districts and sometimes whole epi-weeks, and does not say which event dates a case. Keep it outside the panel under [ADR-0002](../adr/0002-case-series-sources.md). Do not infer recorded zeros, difference cumulative totals or assign these counts to onset weeks.

## What changed

I downloaded all six assets of the latest static snapshot in the [private December release](https://github.com/Goberlab/dengue-data-archive/releases/tag/sala-diaria-2026-12) and checked the five payloads against the metadata hashes. Capture started at 2026-12-11 12:06:48 UTC. The page printed 10 December. Its gzipped HTML held 40 widgets, including weekly department tables and charts. Its four single-sheet workbooks held these rows, excluding headers.

| Old workbook | Rows | Equivalent in the new app |
|---|---:|---|
| indicadores_dengue_diario | 30 including TOTAL | Health directorate indicators. The old column said Departamento. |
| indicadores_dengue_diario_distrito | 599 | District indicators, now combined with clinical form |
| casos_dengue_forma_clinica | 599 | Same combined table |
| defunciones_dengue | 236 | Aggregate deaths only. No individual records with age, sex, district, diagnosis and date of death. |

The old URL now returns a 319-byte JavaScript redirect. The new page printed "Corte diario: 11-12-2026" and repeated the date with "Hora de corte (Perú) 08:00". It promises weekday updates except holidays. There is no separate publication time. A plain GET supplies both labels even without Shiny. Neither ETag nor Last-Modified was present. Record that Lima cut separately from capture completion.

## Reproducing the survey

I opened the dengue URL in headless Chromium with Playwright, waited for a connected Shiny session and let the app go idle after changing tabs or inputs. The default is Dengue, Departamento, NACIONAL. The disease switch also offers leptospirosis. Select department, then optionally province and district, or use the alternative scope for the four Lima DIRIS and Lima Región. Press Procesar. There is no year or cut selector.

The initial HTML has disabled links with empty targets. A plain request to the district download path without a session returned 404. Once the corresponding tab renders, an HTTP GET of its live `session/<id>/download/tab-dl_<name>?w=` link works. I opened each Excel response with openpyxl. I found no static export URL. The two image links returned PNGs once ready.

| View and download suffix | Contents at the national selection |
|---|---|
| Tendencias | General chart with data view and PNG, weekly totals for 2023 to 2025 and confirmed and probable for 2026. Territorial small multiples by department for 2025 and 2026, split by case class (`terr_img`, PNG). |
| Mapa, `mapa_img` | Cumulative 2026 district map with cases, incidence and deaths as layers, PNG |
| Edad y sexo, `tbl_edad_sexo` | Pyramid with image option. Two Excel exports via Casos and Defunciones. Each has five age groups and two sex rows, separate margins. Cases split by case class, deaths by attribution and investigation status. |
| Indicadores, `tbl_dep` | 28 health directorates plus TOTAL. Cumulative cases by class, incidence, deaths by status, shares and fatality. Selecting Piura changes the grouping to province. |
| Indicadores, `tbl_dis` | 598 named districts with department and province, cases with and without warning signs, severe cases, total, incidence, deaths and fatality |
| Matrices semanales, `casos_sem` and `def_sem` | Separate 2026 Excel tables by department with totals. Cases cover 24 departments and SE 1 to 49. Deaths cover 17 departments and 42 epi-weeks through SE 49, including deaths under investigation. |

The dengue page hides the daily trend switch and Hospitalizados por semana (`hosp_sem`). The sidebar links to separate weekly dashboards and a bed occupancy report. Summary cards also show estimated recoveries and cases in pregnant patients. The capture keeps the six national workbooks, excluding images, cards and filtered views. That preserves the published tables in one session without enumerating every geographic selection.

With PIURA selected, the case workbook changed to 58 district names plus Total, against 65 districts in the pilot reference. It had no province, UBIGEO or case class. Both weekly tables also showed districts at PIURA province. Selecting CASTILLA alone dropped some case columns, including SE 2, and left only SE 41 and 45 for deaths. The territorial charts also switched to districts.

## Why keep another source?

On the same survey day the [Observatorio](https://app7.dge.gob.pe/maps2/shiny_observatorio_web/) page returned 28 November (SE 47), updated 2 December. Its department workbooks carry UBIGEO, onset week and case class from 2018. [Metaxénicas](https://app7.dge.gob.pe/maps2/shiny_metaxenicas_web/) returned 5 December (SE 48), updated 11 December. It also shows clinical forms, age, sex and deaths, with weekly case-class charts for a district selected by name. See the [shared-cut comparison](observatorio-gate3.md).

Sala diaria already showed part of SE 49 on the 11 December cut. Even a weekly dashboard updated that same day showed an earlier cut. These reads establish different reporting windows. They do not measure disagreement at a common cut.

## Staging check

On 13 December, a local run without publication completed at 23:25:44 UTC for the 11 December 08:00 Lima cut. All six workbooks agreed on the applicable national totals. The next run skipped the same cut. A local copy of the private cut log retained every historical field and gained the printed Sala diaria cut on new rows. The watcher then reported the Observatorio's stale 2 December update as expected. A successful private archive run remains to be verified after deployment.
