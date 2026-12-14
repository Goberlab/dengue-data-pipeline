# Dengue data pipeline

The data side of Goberlab's dengue early-warning system for Peru. It turns surveillance, climate and static sources into a versioned panel that a separate modeling effort reads, through one as-of frame helper, to train and forecast.

## Space and time

**District**:
A Peruvian distrito, identified by its 6-digit UBIGEO. It is the panel's spatial unit.
_Avoid_: municipality, locality, distrito code

**Epi-week**:
An epidemiological week in MINSA's Sunday-to-Saturday calendar (week 1 holds 4 January), identified by epi-year and week number (1 to 52 or 53). It is the panel's time unit.
_Avoid_: week (unqualified), calendar week, ISO week

**District population**:
INEI's total resident population (`Población Total`, including estimated census omission) for a district and stated reference period, either an annual mid-year projection or a census observation.
_Avoid_: census population, Población Censada, TIA denominator

**Population release**:
A single INEI publication of district population covering specific reference years, stamped with its own available_at.
_Avoid_: population table, denominator series

**Split family**:
A district created from territory of one or more existing districts, together with those parents and their own ancestors when a parent was itself created by a split.
_Avoid_: lineage group, parent-child pair

**Health directorate**:
The regional or sub-regional health authority (a DIRESA, GERESA, DISA, sub-regional directorate such as Sullana or Jaén, or Lima DIRIS) with jurisdiction over a district in a given epi-week. A district can move from one directorate to another.
_Avoid_: diresa (unqualified), notifying directorate, region

## The panel

**Panel**:
The pipeline's versioned store of the values each source observed for each district and epi-week, with the lineage, crosswalk, calendar, statics and control tables needed to replay them, every versioned value stamped with its available_at. It can hold several versions of the same value, and it holds no lags and no targets. Together with the **As-of frame helper** it is the contract between the pipeline and the modeler.
_Avoid_: training set, dataset, feature table, output table

**As-of frame helper**:
The pipeline's one read primitive, which resolves the **Panel** into a frame of values, statuses, flags and stamps for a family, replay mode, cutoff, measure set, spatial scope and role. It never builds lags, targets or holdouts.
_Avoid_: loader, feature builder, query layer

**Companion table**:
A table shipped beside the **Panel** to help the modeler handle reporting delay and stage differences, such as the closure, reconciliation and delay tables. Its values are not panel values.
_Avoid_: side table, auxiliary data

**Slice**:
One unit of eligibility cut from one or more **Snapshots**: one family, spatial scope and period with its own available_at, stage, coverage and checks. Fact revisions belong to slices.
_Avoid_: manifest entry, partition, batch

**Slice track**:
The ordered sequence of **Slices** from one source for one family, spatial scope and series (and, for population, one release), across stages and periods. Change-only facts are diffed along a track.
_Avoid_: source track (ambiguous with ADR-0002's source-and-stage pairing), stream

**Eligibility instant**:
The moment a **Slice** can first inform a forecast: the later of its available_at and the time an override accepted it. A slice counts at a **Forecast cutoff** only when this instant is before it.
_Avoid_: accepted_at, effective date

**Slice basis**:
A **Slice** together with the earlier slices on its **Slice track** that were eligible at its own available_at. A slice is written and read against its basis only, so a later acceptance of an older slice never changes it.
_Avoid_: baseline (reserved for integrity checks), history

**Held**:
A department-year and count column inside a snapshot's **Snapshot coverage** that an integrity check withholds until its count recovers or a dated review clears it. It reads null in the selected snapshot and never falls back to an older one.
_Avoid_: blocked, suppressed, missing

**Heartbeat**:
An Observatorio capture identical to the last accepted one. It is logged for freshness and forms no **Slice**.
_Avoid_: duplicate snapshot, no-op capture

**Method input**:
A fixed dataset the pipeline uses to compute values rather than a value itself, such as a boundary file, elevation model or population-weight grid. It is stamped by edition instead of being gated by available_at.
_Avoid_: static source, auxiliary layer

**Pilot**:
Piura, Tumbes and Lambayeque, the regions where the panel must pass validation first. The spec itself is national.
_Avoid_: north coast (as a formal term), test regions

**available_at**:
The earliest moment a panel value could have been known to someone running a forecast. It stores publication time, not the time the event happened.
_Avoid_: timestamp, report date, as-of date

**Issue week**:
The epi-week in which a forecast is made, using only values whose available_at falls before that week's forecast cutoff.
_Avoid_: forecast date, origin, reference week

**Forecast cutoff**:
The fixed moment within an issue week that gates which snapshots are eligible to inform that week's forecast.
_Avoid_: cutoff date, run time, as-of time

**Horizon**:
How many epi-weeks after the issue week a forecast targets. This effort covers horizons 1 to 4.
_Avoid_: lead time, step

**Revision**:
A change in a later snapshot of the same source to a value already published for a district and epi-week, including count updates, case-class changes and retractions.
_Avoid_: update, correction, diff

**Quarantined snapshot**:
A captured snapshot kept in the archive but withheld from the panel because it failed an ingest or monotonicity check.
_Avoid_: rejected snapshot, bad capture

**Scoring truth**:
The designated published count against which forecasts are evaluated, separated into two non-mixable tiers: closed truth (from a named closed snapshot) and settled live truth (from a live Observatorio snapshot at a fixed maturity after the target onset week).
_Avoid_: ground truth, actuals, final counts

**Truth maturity**:
The number of MINSA epi-weeks from a target onset week to the cut week of the live snapshot used as settled live truth.
_Avoid_: lag, delay, age

**As-of replay**:
Reconstructing what was known before an issue week's forecast cutoff, enforcing `available_at` across every source so no post-cutoff data enters inputs or training labels.
_Avoid_: point-in-time query, backtest (unqualified)

**Closed retrospective**:
An explicit, opt-in historical evaluation mode that substitutes a named closed case release up to a declared epi-week lag where contemporaneous live snapshots do not exist, never pooled with as-of replay.
_Avoid_: simulated live, historical replay, backfilled snapshots

## Surveillance

**Reported dengue case**:
A confirmed or probable dengue case in a given snapshot, counted by onset week across all ages and sexes (one row in historical line lists, or the published count in live exports). Hospitalizations and deaths are separate outcomes, though a hospitalized or fatal patient is still counted once as a reported case.
_Avoid_: notification, encounter, admission

**Onset week**:
The epi-week in which a case's symptoms began. Both the historical national case file and the live Observatorio export date cases this way.
_Avoid_: case week, report week

**Notification week**:
The epi-week in which a health facility reported a case to surveillance. It falls on or after the onset week, and the gap between them is the reporting delay.
_Avoid_: report week, registration week

**Surveillance district**:
The district recorded against a case in NotiWeb (`ubigeo`). CDC Perú's dictionary calls it probable place of infection and DIRESA Piura's calls it residence, and public files cannot verify which meaning holds.
_Avoid_: case location, residence, LPI

**Place of infection**:
The epidemiological concept of the district where a case most likely caught dengue, distinct from the patient's residence. No public surveillance field is confirmed to measure it.
_Avoid_: LPI, residence

**Unlocated case**:
A reported case whose surveillance district is recorded as a documented unknown-place sentinel (such as `999999`) rather than a valid district code.
_Avoid_: invalid district, unknown district

**Case class**:
A case's surveillance status at a given snapshot: confirmed or probable. Live releases include probables that annual closure later resolves or discards, and some historical releases omit the split while still reporting a total.
_Avoid_: tipo_dx, diagnosis type

**Snapshot**:
A timestamped copy of a source exactly as it was published at one moment. A run of snapshots shows what was known on each past date.
_Avoid_: vintage, version, dump

**Cut week**:
The latest onset week covered by a live surveillance snapshot's reporting window (`Semana de corte`).
_Avoid_: latest week, current week, report week

**Surveillance stage**:
Whether a snapshot's counts for a given epi-year come from CDC Perú's closed annual database (closed) or from a source that may still revise that year (live).
_Avoid_: status, final, preliminary

**Snapshot coverage**:
The district-weeks and count columns a snapshot speaks for, meaning the districts in its declared geography, in the onset weeks the panel admits from it up to its cut week, for the count columns it carries, and only where its integrity checks passed. A national line list's geography is every district, a matrix export's is the cells it publishes, and a regional file's is its own department. Outside its coverage a snapshot gives no value, even where its file prints a zero.
_Avoid_: padding, completeness

**Recorded zero**:
A covered count of 0 for a district-week with no reported dengue case of that count's class assigned to that district, where the district either existed and is not split pending or has a case of another class that week. It says the surveillance system recorded none, not that no infection occurred or that every facility reported.
_Avoid_: true zero, observed zero, structural zero

**Split pending**:
A child district's week in which an ancestor in its split family has a case while, on some lineage path between them, neither the child nor any district in between has a reported case of its own at or before that week, judged from values known by the cell's available_at. Each district's case is read from the snapshot being coded wherever it covers that district-week, as the version known by the cell's available_at. Where CDC filed a parent's cases under its child, as with La Peca under Bagua, the parent takes the child's place once that filing is known. The child's count is unknown because the ancestor's cases may include the child's.
_Avoid_: absorbed, zero

**Potential absorption window**:
A stretch of weeks in which a parent's reported cases may include cases that belong to a child in its split family, as judged from one snapshot's evidence. It can outlast the child's first reported case.
_Avoid_: split artefact
