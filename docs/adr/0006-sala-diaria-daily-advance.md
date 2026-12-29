---
status: accepted
---

# Keep Sala Diaria as a daily advance layer and never difference cumulative totals

Sala Situacional Diaria publishes a same-day national cut, department totals and named district tables. It does not publish UBIGEO, and its district-week matrix is incomplete. The district panel used to train the model therefore stays on Observatorio, the only source with a complete UBIGEO × onset-week matrix and explicit zeros.

Sala Diaria is captured as a **daily advance** layer. The page can show `Actualizado al <corte>` from that cut, and the manifest records whether Metaxénicas was the fallback. The current epi-week is marked provisional.

Cumulative district or department totals are never subtracted across days. A day-to-day difference mixes newly reported cases with reclassifications, late entries and probable discards, and it can go negative. The weekly matrix `casos_sem` is downloaded from the official Shiny buttons, department by department. A missing cell stays `sin reporte` (`NULL`). An absent department is recorded as zero only when the national `tbl_dep` total equals the sum of the departments that did download.

District names are matched to the INEI roster by department, province and district after folding accents, case and spaces. Unmatched names keep their cases in a quarantine report. They are never guessed or spread across districts.
