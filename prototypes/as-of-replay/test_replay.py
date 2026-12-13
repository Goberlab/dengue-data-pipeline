"""Run after rehearse.py. Every integration assertion reads the built pilot store."""
from dataclasses import replace
from datetime import datetime, timedelta

import duckdb
import pandas as pd
import pyarrow.parquet as pq
import pytest

from frames import case_selection, cell, frame, membership, outbreak_events, scoring_truth, seasonal_week
from rehearse import live_deltas
from sources import ARCHIVE, CLOSED, DATA, LIVE, OUT, sheet
from store import AOE, PILOT, PROVENANCE, Slice, Store, WEEK, cutoff, dated, epi, week

PIN = CLOSED[-1]
FIT = week(2026, 48)
EPSILON = timedelta(microseconds=1)


@pytest.fixture(scope="module")
def store():
    return Store.load(OUT)


def test_every_accepted_slice_roundtrips_including_nulls(store):
    # Hash both key AND full nullable value after rereading change-only Parquet.
    cells = store.verify()
    assert cells["cases"] == 104751
    assert cells["unlocated_cases"] == 212
    assert cells["population"] == 3928
    assert cells["climate"] == 20068
    assert cells["case_grid"] == 760305
    assert cells["closure_state"] and cells["regime"] and cells["lineage"]
    assert set(cells) == {m.family for m in store.manifest}


def test_closed_snapshots_against_independent_raw_grouping(store):
    # Independent of the DuckDB ingest. The source includes repeated case rows.
    for pin in CLOSED:
        path = DATA / f"prototypes/case-file-regimes/release_{pin}.parquet"
        cols = ["ano", "semana", "ubigeo"]
        klass = "tipo_dx" in pq.ParquetFile(path).schema.names
        data = pq.read_table(path, columns=cols + (["tipo_dx"] if klass else [])).to_pandas()
        data.ubigeo = data.ubigeo.str.zfill(6)
        data = data[data.ubigeo.str.startswith(PILOT) | data.ubigeo.eq("999999")].copy()
        data.semana = data.semana.astype(int)
        data["remapped"] = data.ano.eq("2009") & data.semana.eq(53)
        data.loc[data.remapped, "semana"] = 1
        data["confirmed"] = data.tipo_dx.eq("C") if klass else False
        actual = {}
        for (y, u, w), g in data.groupby(["ano", "ubigeo", "semana"]).agg(
                n=("ubigeo", "size"), c=("confirmed", "sum"), remapped=("remapped", "sum")).iterrows():
            n, c, remapped = map(int, g)
            actual[int(y), u, w] = (n, c if klass else None, n-c if klass else None, remapped)
        replay = {}
        for m in store.manifest:
            if m.snapshot_id == pin and m.family in ("cases", "unlocated_cases"):
                replay.update({(m.year, *k): store.values(m, k)[0] for k in store.state(m)})
        assert actual == replay


def test_sentinel_retractions(store):
    early = [m for m in store.manifest if m.family == "unlocated_cases" and m.snapshot_id == CLOSED[0]]
    assert sum(v[0] for m in early for v in store.changes[m].values()) == 444
    late = [m for m in store.manifest if m.family == "unlocated_cases" and m.snapshot_id == CLOSED[1]]
    assert sum(len(store.changes[m]) for m in late) == 212
    assert all(v is None for m in late for v in store.changes[m].values())
    assert all(not store.state(m) for m in late)
    table = pq.read_table(OUT / "unlocated_cases.parquet").to_pandas()
    retractions = table[table.row_state == "retracted"]
    assert len(retractions) == 212
    assert retractions[["cases_total", "cases_confirmed", "cases_probable"]].isna().all().all()


def test_classless_regression_masks_every_cell(store):
    before = cutoff(week(2025, 52))
    total, _ = store.resolve("cases", 2023, before)
    split, stale = store.resolve("cases", 2023, before, measures="total_and_class")
    assert total.snapshot_id == CLOSED[2] and split.snapshot_id == CLOSED[1] and stale
    assert all(v[1:3] == (None, None) for v, _ in store.state(total).values())
    assert all(store.values(total, k)[0][1:3] == (None, None) for k in store.state(total))
    assert all(sum(v[1:3]) == v[0] for v, _ in store.state(split).values())
    restored, stale = store.resolve("cases", 2023, cutoff(FIT), measures="total_and_class")
    assert restored.snapshot_id == PIN and not stale
    before_class = dated(CLOSED[1])
    assert store.resolve("cases", 2017, before_class, measures="total_and_class")[0] is None
    assert store.resolve("cases", 2017, before_class)[0].provenance == "imputed_historical_proxy"
    assert store.resolve("cases", 2017, before_class + EPSILON, measures="total_and_class")[0]


def test_calendar_and_source_week_53(store):
    assert cutoff(week(2026, 47)) == datetime.fromisoformat("2026-11-29T05:00:00Z")
    assert cutoff(week(2026, 48)) == datetime.fromisoformat("2026-12-06T05:00:00Z")
    assert dated("2026-11-28") == cutoff(week(2026, 47))
    assert dated("2026-11-28", AOE).hour == 12
    assert (week(2026, 3) - week(2025, 52)) // WEEK == 4
    assert epi(week(2025, 53) + WEEK) == (2026, 1)
    assert seasonal_week(week(2025, 53)) is None
    with pytest.raises(ValueError):
        week(2009, 53)
    m, _ = store.resolve("cases", 2009, cutoff(FIT))
    assert sum(v[3] for (u, w), (v, _) in store.state(m).items() if w == 1) == 9
    m, _ = store.resolve("cases", 2025, cutoff(FIT))
    assert sum(v[0] for (u, w), (v, _) in store.state(m).items() if w == 53) == 9
    path = str(DATA / f"prototypes/case-file-regimes/release_{PIN}.parquet")
    assert duckdb.sql("""select ano, count(*) from read_parquet(?) where semana::int=53
                         and ano in ('2009','2025') group by ano order by ano""",
                      params=[path]).fetchall() == [("2009", 81), ("2025", 337)]


def test_live_revisions_absent_cut_and_heartbeat(store):
    a, b = [store.resolve("cases", 2026, cutoff(week(2026, w)))[0] for w in (47, 48)]
    assert [(epi(m.cut), m.available_at) for m in (a, b)] == [
        ((2026, w), datetime.fromisoformat(LIVE[m.snapshot_id][1])) for m, w in ((a, 45), (b, 47))]
    assert store.resolve("cases", 2026, b.available_at)[0] == a
    assert store.resolve("cases", 2026, b.available_at + EPSILON)[0] == b
    assert {epi(m.cut)[1] for m in store.manifest if m.cut} == {45, 47}
    assert not any(w == 46 for u, w in store.state(a))
    assert sum(w == 46 for u, w in store.state(b)) == 116
    assert len([s for s in store.manifest if s.ingest_status == "heartbeat"]) == 1
    assert any(first == a for _, first in store.state(b).values())
    delta = live_deltas(store)
    assert [delta[d]["onset42"] for d in PILOT] == [[1739, 1807], [1480, 1041], [224, 154]]
    assert sum(v["changed_cells"] for v in delta.values()) == 582
    assert sum(v["changed_total"] for v in delta.values()) == 525


def test_all_strict_frame_cells_at_both_cutoffs(store):
    df = pd.read_parquet(OUT / "strict_as_of.parquet")
    assert set(df.replay_mode) == {"strict_as_of"} and not df.relaxed_gates.any()
    assert set(df.horizon) == {1, 2, 3, 4}
    assert set(df.family) == {"cases", "unlocated_cases", "regime", "closure_state", "climate",
                              "population", "lineage"}
    for role, part in df.groupby("role"):
        gate = (part.issue_week if role == "inputs" else part.fit_week).map(cutoff)
        for key in ("resolved_available_at", "value_first_available_at"):
            assert (part[key].isna() | (part[key] < gate)).all()
    assert (pd.to_datetime(df.target) == pd.to_datetime(df.issue_week) + pd.to_timedelta(df.horizon * 7, unit="D")).all()
    assert set(df.available_at_provenance.dropna()) <= PROVENANCE
    for _, g in df.groupby(["issue_week", "fit_week", "horizon", "role", "partition"]):
        known = g.number.notna() | g.category.notna()
        n = (known & g.available_at_imputed.eq(True)).sum()
        assert (g.available_at_imputed_count == n).all()
        if known.any():
            assert (g.available_at_imputed_share == n / known.sum()).all()
        else:
            assert g.available_at_imputed_share.isna().all()
    assert df[df.feature == "seasonal_naive"].number.count() > 0
    for src, part in df[df.feature == "seasonal_naive"].dropna(subset=["number"]).groupby("issue_week"):
        for r in part.itertuples():
            assert r.onset == seasonal_week(r.target)
            item = store.resolve("case_grid", epi(r.onset)[0], cutoff(src))[0]
            assert r.number == cell(store, item, r.ubigeo, epi(r.onset)[1])[0]
    # Same example, different fit cutoffs. Immature and unavailable live labels stay NULL.
    s = week(2026, 40)
    early = frame(store, s, week(2026, 46))
    later = frame(store, s, week(2026, 47))
    assert early[early.role == "training_labels"].number.isna().all()
    labels = later[later.role == "training_labels"]
    assert labels[labels.horizon == 1].number.notna().all()
    assert labels[labels.horizon > 1].number.isna().all()


def test_held_out_province_geography_and_population(store):
    df = pd.read_parquet(OUT / "strict_as_of.parquet")
    assert not df[df.role == "training_labels"].ubigeo.str.startswith("2001").any()
    assert (df.ubigeo.str.startswith("2001") == df.partition.eq("held_out")).all()
    old, new = [membership(store, week(2013, n)) for n in (5, 6)]
    assert new.keys() - old.keys() == {"200115"}
    assert [sum(u.startswith("2001") for u in roster) for roster in (old, new)] == [9, 10]
    assert membership(store, week(2006, 15)).keys() - membership(store, week(2006, 14)).keys() == {"240203"}
    projection = df[(df.feature == "projection") & (df.issue_week == week(2013, 6))]
    assert projection[projection.ubigeo == "200115"].number.isna().all()
    assert set(projection[projection.ubigeo == "200101"].number) == {292784}
    census = df[df.feature == "census_observation"]
    assert census[census.issue_week < week(2026, 47)].number.isna().all()
    assert set(census[(census.ubigeo == "200101") & (census.issue_week == FIT)].number) == {155566}
    assert set(census.reference_year) == {2025}
    for y in (2016, 2017, 2023):
        assert store.resolve("population", y, cutoff(week(y, 20)), "projection")[0] is None
    assert set(df[(df.feature == "projection") & (df.ubigeo == "200101") & (df.issue_week == FIT)].number) == {197373}


def test_empty_district_week_rules(store):
    # Before its first own case the child can have both recorded zeros and split-pending weeks.
    m = store.resolve("case_grid", 2013, cutoff(FIT))[0]
    cells = [store.values(m, ("200115", w))[0] for w in range(1, 53)]
    assert all(v[0] is None and v[4] == "not_created" for v in cells[:5])
    assert any(v[4] == "split_pending" for v in cells)
    for w, v in enumerate(cells[5:], 6):
        parent = store.values(m, ("200101", w))[0]
        if parent[0] > 0:
            assert parent[-1] and v[0] is None and v[4] == "split_pending"
        else:
            assert v[0] == 0 and v[4] == "recorded"
    live = store.resolve("case_grid", 2026, cutoff(FIT))[0]
    assert cell(store, live, "200115", 48) == (None, None)


def test_chirps_prelim_final_and_era_archive_bound(store):
    entries = [s for s in store.manifest if s.family == "climate" and s.source == "chirps_v3"
               and s.year == 2026 and s.period == 7]
    a, b = entries
    assert (a.stage, b.stage) == ("prelim/sat", "final/sat")
    assert b.available_at == dated("2026-11-18", AOE)
    assert store.resolve("climate", 2023, cutoff(week(2023, 20)), "chirps_v3", 10)[0] is None
    assert store.resolve("climate", 2026, b.available_at, "chirps_v3", 7)[0] == a
    assert store.resolve("climate", 2026, b.available_at + EPSILON, "chirps_v3", 7)[0] == b
    assert any(store.values(a, k)[0] != store.values(b, k)[0] for k in store.state(a))
    era = [s for s in store.manifest if s.source == "era5_land"][0]
    assert store.resolve("climate", era.year, era.available_at, era.source, era.period)[0] is None
    assert store.resolve("climate", era.year, era.available_at + EPSILON, era.source, era.period)[0] == era
    # Real-data equality-at-cutoff: the 2022 historical proxy sits exactly on cutoff(2023 SE 52).
    proxy_2022 = store.resolve("cases", 2022, cutoff(week(2024, 1)))[0]
    assert proxy_2022.available_at == cutoff(week(2023, 52))
    assert store.resolve("cases", 2022, cutoff(week(2023, 52)))[0] is None
    # Frame-level climate filter excludes slices whose available_at equals cutoff(s).
    st = Store()
    s_eq = week(2026, 47)
    st.add(Slice("lineage", "inei", 0, 0, "lin", cutoff(s_eq) - WEEK, "observed_publication_date", "static",
                 geography="20"), {("200101", 0): ("2001", "2000-01-01")})
    st.add(Slice("climate", "era5_land", 2026, 46, "era_eq", cutoff(s_eq), "observed_publication_utc", "final",
                 geography="20"), {("200101", 46): (12.5,)})
    eq_df = frame(st, s_eq, s_eq)
    assert eq_df[eq_df.feature == "era5_land"].number.isna().all()


def test_retrospective_gates_by_role_and_example(store):
    df = pd.read_parquet(OUT / "closed_retrospective.parquet")
    assert set(df.replay_mode) == {"closed_retrospective"}
    assert set(df.closed_snapshot_pin) == {PIN}
    assert set(df.k_lag) == {1, 2}
    for role, rows in df.groupby("role"):
        for feature, part in rows.groupby("feature"):
            if feature in ("recent_total", "previous_total", "total_lag5", "total_lag6", "seasonal_naive", "target_total",
                           "recent_confirmed", "unlocated_total"):
                gates = (f"{role}:closed_cases,{role}:case_class" if feature == "recent_confirmed"
                         else f"{role}:closed_cases")
                assert set(part.relaxed_gates) == {gates}
                used = part.dropna(subset=["number"])
                assert set(used.resolved_snapshot_id) <= {PIN}
                assert (pd.to_datetime(used.onset) <= pd.to_datetime(used.issue_week) - pd.to_timedelta(used.k_lag * 7, unit="D")).all()
            else:
                assert set(part.relaxed_gates) == {""}
                assert (part.resolved_available_at.isna() |
                        (part.resolved_available_at < part.issue_week.map(cutoff))).all()
        if role == "training_labels":
            assert rows.number.isna().all()
    s = week(2023, 13)
    for k in (1, 2):
        for role in ("inputs", "training_labels"):
            def see(onset):
                return case_selection(store, onset, s, FIT, role, "closed_retrospective", k,
                                      "total_only", PIN)[0]
            assert see(s - k * WEEK).snapshot_id == PIN
            assert see(s - (k-1) * WEEK) is None
    proxy = frame(store, s, s, mode="closed_retrospective", pin=PIN, chirps_proxy=True)
    rain = proxy[proxy.feature == "chirps_v3"]
    assert rain.number.notna().any()
    assert set(rain.relaxed_gates) == {"inputs:chirps_final_as_prelim_proxy"}
    assert all(cutoff(d) + timedelta(days=6) < cutoff(s) for d in rain.onset)
    assert (rain.resolved_available_at > cutoff(s)).all()
    assert (rain.proxy_available_at < cutoff(s)).all()
    assert set(rain.available_at_provenance) == {"imputed_schedule_lag"}
    with pytest.raises(ValueError):
        frame(store, FIT, FIT, mode="closed_retrospective", pin=PIN)
    with pytest.raises(ValueError):
        frame(store, s, FIT, chirps_proxy=True)


def test_pinned_truth_tiers_and_outbreak_counts(store):
    u, before = "200101", cutoff(FIT)
    # SE 41 is mature in both captures. The earliest eligible cut wins.
    settled = scoring_truth(store, u, week(2026, 41), before, tier="settled_live")
    assert settled["truth_cut_week"] == week(2026, 45) and settled["truth_maturity_weeks"] == 4
    assert settled["value"] is not None
    assert scoring_truth(store, u, week(2026, 46), before, tier="settled_live")["value"] is None
    for s in (week(2026, 47), FIT):
        assert all(scoring_truth(store, district, s + h * WEEK, before, tier="settled_live")["value"] is None
                   for h in range(1, 5) for district in membership(store, s))
    closed = scoring_truth(store, u, week(2025, 1), before, tier="closed", pin=PIN)
    assert closed["truth_snapshot_id"] == PIN and closed["truth_cut_week"] is None
    assert scoring_truth(store, u, week(2025, 1), dated(PIN), tier="closed", pin=PIN)["value"] is None
    events = outbreak_events(store, PIN, before)
    assert [events[y]["starts"] for y in range(2015, 2026)] == [58, 44, 53, 2, 6, 19, 33, 44, 125, 68, 12]
    for lag in (1, 2):
        for y, row in events.items():
            assert row[f"k{lag}_all_horizons"] == row[f"k{lag}_h1"]
        for h in range(1, 5):
            col = f"k{lag}_h{h}"
            assert (events[2017][col], events[2023][col]) == (53, 125)
            assert sum(v[col] for y, v in events.items() if y not in (2017, 2023)) == 284


def test_manifest_precedence_partial_coverage_and_quarantine():
    # Small counterexamples to detect per-cell blending and out-of-scope tombstones.
    s = Store()
    a = Slice("cases", "observatorio", 2026, 0, "live", dated("2026-11-20"),
              "observed_publication_utc", "live", has_class=True, cut=week(2026, 45), geography="14,20")
    piura, lambayeque = ("200101", 1), ("140101", 1)
    s.add(a, {piura: (1, 0, 1, 0), lambayeque: (7, 7, 0, 0)})
    b = replace(a, source="datosabiertos", stage="closed", has_class=False, cut=None,
                available_at=a.available_at+WEEK, snapshot_id="closed")
    s.add(b, {piura: (2, None, None, 0)})
    assert s.resolve("cases", 2026, cutoff(FIT))[0] == b
    assert s.values(b, lambayeque) == (None, None)
    assert s.resolve("cases", 2026, cutoff(FIT), measures="total_and_class") == (a, True)
    c = replace(a, snapshot_id="same_cut", available_at=a.available_at+WEEK, geography="20")
    s.add(c, {piura: (2, 0, 2, 0)})
    assert lambayeque not in s.changes[c] and lambayeque not in s.state(c)
    d = replace(c, snapshot_id="bad_cut", available_at=c.available_at+WEEK, cut=week(2026, 44))
    s.add(d, {})
    assert s.manifest[-1].ingest_status == "quarantined"
    assert s.resolve("cases", 2026, d.available_at + WEEK, "observatorio")[0] == c
    e = replace(c, snapshot_id="restored_scope", available_at=d.available_at+WEEK, geography="14,20")
    s.add(e, {piura: (2, 0, 2, 0), lambayeque: (7, 7, 0, 0)})
    assert s.values(e, lambayeque)[1] == a
    assert len(PROVENANCE) == 6
    with pytest.raises(ValueError):
        s.add(replace(e, provenance="unknown"), {})


def test_fallback_interval_is_pilot_only_and_training_labels_exclude_it():
    st = Store()
    s = week(2026, 47)
    at = cutoff(s)
    obs = Slice("case_grid", "observatorio", 2026, 0, "a", at-WEEK, "observed_capture_utc", "live",
                cut=week(2026, 42), has_class=True, geography="20")
    rows = {("200101", 1): (1, 1, 0, 0, "recorded", False)}
    st.add(obs, rows)
    fb = replace(obs, source="metaxenicas", snapshot_id="b", cut=week(2026, 45), available_at=at)
    st.add(fb, rows)
    with pytest.raises(ValueError):
        st.activate_fallback(at, skipped=2, outage_days=10)
    st.activate_fallback(at, skipped=3)
    assert st.resolve("case_grid", 2026, at)[0] == obs
    assert st.resolve("case_grid", 2026, at+EPSILON)[0] == fb
    assert st.resolve("case_grid", 2026, at+EPSILON, scope="national")[0] is None
    assert case_selection(st, week(2026, 1), s, s+WEEK, "training_labels", "strict_as_of", 1,
                          "total_only", None)[0] is None
    with pytest.raises(ValueError):
        st.deactivate_fallback(obs)
    resumed = replace(obs, snapshot_id="c", cut=fb.cut, available_at=at+WEEK)
    st.add(resumed, rows)
    st.deactivate_fallback(resumed)
    assert st.resolve("case_grid", 2026, resumed.available_at)[0] == fb
    assert st.resolve("case_grid", 2026, resumed.available_at+EPSILON)[0] == resumed


def test_live_cells_against_both_archived_workbooks_and_saved_frames(store):
    df = pd.read_parquet(OUT / "strict_as_of.parquet")
    for issue, lag, expected in ((47, 5, 1480), (48, 6, 1041)):
        s = week(2026, issue)
        m, _ = store.resolve("cases", 2026, cutoff(s))
        values = {k: store.values(m, k)[0] for k in store.state(m)}
        for case_class, column in (("confirmado", 1), ("probable", 2)):
            observed = {}
            for path in sorted(ARCHIVE.glob(f"observatorio_{m.snapshot_id}_*_{case_class}.xlsx")):
                header, *rows = sheet(path, "Distrito")
                for r in pd.DataFrame(rows, columns=header).query("Ano == 2026").itertuples():
                    if r.Semana <= epi(m.cut)[1]:
                        observed[r.UBIGEO, int(r.Semana)] = int(r.Casos)
            assert observed == {k: v[column] for k, v in values.items()}
        in_frame = df[(df.issue_week == s) & (df.horizon == 1) & (df.feature == f"total_lag{lag}")
                      & df.ubigeo.str.startswith("20")]
        assert len(in_frame) == 65 and set(in_frame.onset) == {week(2026, 42)}
        assert in_frame.number.sum() == expected


def test_truth_maturity_crosses_week_53_and_uses_latest_same_cut_capture():
    st = Store()
    target = week(2025, 52)
    a = Slice("case_grid", "observatorio", 2025, 0, "first", cutoff(week(2026, 3)),
              "observed_capture_utc", "live", cut=week(2026, 3), has_class=True, geography="20")
    key = "200101", 52
    st.add(a, {key: (8, 8, 0, 0, "recorded", False)})
    b = replace(a, available_at=a.available_at+timedelta(days=1), snapshot_id="republished")
    st.add(b, {key: (7, 7, 0, 0, "recorded", False)})
    later = replace(b, available_at=b.available_at+WEEK, cut=week(2026, 4), snapshot_id="later_cut")
    st.add(later, {key: (5, 5, 0, 0, "recorded", False)})
    truth = scoring_truth(st, key[0], target, later.available_at + EPSILON, tier="settled_live")
    assert (truth["truth_snapshot_id"], truth["value"], truth["truth_maturity_weeks"]) == ("republished", 7, 4)
    assert scoring_truth(st, key[0], target, b.available_at, tier="settled_live")["value"] == 8
