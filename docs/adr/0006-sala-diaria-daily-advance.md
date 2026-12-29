---
status: accepted
---

# Keep Sala Diaria as a daily advance layer and never difference cumulative totals

Sala Situacional Diaria publishes a same-day national cut, department totals and named district tables. It does not publish UBIGEO, and its district-week matrix is incomplete. The district panel used to train the model therefore stays on Observatorio, the only source with a complete UBIGEO × onset-week matrix and explicit zeros.

Sala Diaria is captured as a **daily advance** layer. The page can show `Actualizado al <corte>` from that cut, and the manifest records whether Metaxénicas was the fallback. The current epi-week is marked provisional. Quality for this layer checks the cut, a national total above zero, and departments that are present or explicitly excluded. It does not require district-week cells. A later page-only read of the same cut is kept as an attempt and does not replace a capture that already passed quality.

Cumulative district or department totals are never subtracted across days. A day-to-day difference mixes newly reported cases with reclassifications, late entries and probable discards, and it can go negative. The weekly matrix `casos_sem` is downloaded from the official Shiny buttons, department by department. A missing cell stays `sin reporte` (`NULL`). A department whose download fails or is absent stays `sin_reporte_dia` with `NULL` values, even when the national `tbl_dep` total equals the sum of the departments that did download. Tacna had confirmed cases in Observatorio SE 49, so an HTTP 500 means the Sala did not count that department that day. The manifest lists those departments so the page keeps the last confirmed datum. A zero is published only when the Sala itself writes `0`.

District names are matched to the INEI roster by department, province and district after folding accents, case and spaces. Unmatched names keep their cases in a quarantine report. They are never guessed or spread across districts.

The capture run status follows Sala Diaria. If Sala succeeds and Observatorio fails, including `formato cambiado` or a network error, the run is `partial`, exits 0 and logs `capture-partial`. The Observatorio error stays in the report as a warning. If Sala fails, the run is `failed` and exits non-zero. The alert for two consecutive failures counts only real Sala failures. A `partial` run resets that count.
