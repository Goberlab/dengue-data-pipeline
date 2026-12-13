"""Forecast, training and scoring reads. Horizons live here, outside the panel."""
from collections import Counter
from datetime import date, timedelta
from functools import cache

import pandas as pd

from store import WEEK, cutoff, epi, week

LIVE_START = week(2026, 47)
HOLDOUT = "2001"


@cache
def membership(store, issue):
    selected, _ = store.resolve("lineage", 0, cutoff(issue))
    if selected is None:
        return {}
    return {u: store.values(selected, (u, 0)) for u, _ in store.state(selected)
            if date.fromisoformat(store.values(selected, (u, 0))[0][1]) <= issue + timedelta(days=6)}


def seasonal_week(target):
    y, w = epi(target)
    try:
        return week(y - 1, w)
    except ValueError:
        return None  # A target in SE 53 has no same-number input in a 52-week year.


def cell(store, item, u, w, column=0):
    values, written = store.values(item, (u, w)) if item else (None, None)
    return (values[column] if values else None), written


def prelim_proxy_at(onset):
    # S is the Saturday ending the observation epi-week. Treat S+7 as a synthetic
    # sensitivity instant at Saturday 00:00 America/Lima (05:00Z), six days after
    # cutoff(onset), so lag-1 rainfall enters the S+7 sensitivity run; note that
    # ADR-0003's UTC-12 date-only rule would land 7 hours after cutoff(s).
    return cutoff(onset) + timedelta(days=6)


def case_selection(store, onset, s, t, role, mode, lag, measures, pin, maturity=4):
    if onset is None:
        return None, False
    y, _ = epi(onset)
    if mode == "closed_retrospective":
        if onset > s - lag * WEEK:
            return None, False
        return store.resolve("case_grid", y, None, "datosabiertos", measures=measures, pin=pin)
    issue = s if role == "inputs" else t
    if onset > issue:
        return None, False
    before = cutoff(issue)
    item, stale = store.resolve("case_grid", y, before, measures=measures)
    if item and item.cut:
        age = (item.cut - onset) // WEEK
        if role == "training_labels" and item.source != "observatorio":
            return None, False
        if age < (maturity if role == "training_labels" else 0):
            return None, False
    return item, stale


def frame(store, s, t, *, mode="strict_as_of", lag=1, pin=None, with_class=False,
          chirps_proxy=False, maturity=4):
    if t < s:
        raise ValueError("Training cutoff precedes example")
    if mode == "closed_retrospective":
        if s >= LIVE_START or lag not in (1, 2) or not any(
            m.source == "datosabiertos" and m.snapshot_id == pin for m in store.manifest
        ):
            raise ValueError("Retrospective example needs a historical issue week, lag and closed pin")
    elif mode != "strict_as_of" or pin or chirps_proxy:
        raise ValueError("Unknown mode or retrospective options on strict frame")
    retrospective = mode == "closed_retrospective"
    roster = membership(store, s)
    before = cutoff(s)
    y, w = epi(s)
    output = []
    for h in range(1, 5):
        target = s + h * WEEK

        def emit(feature, family, onset, role, selected, read, gates=(), measures="total_only"):
            item, stale = selected
            for u in roster:
                if role == "training_labels" and u.startswith(HOLDOUT):
                    continue
                value, first = read(item, u) if item else (None, None)
                proxy_at = (prelim_proxy_at(onset) if onset and "chirps_final_as_prelim_proxy" in gates
                            else None)
                provenance = first.provenance if first else None
                output.append(dict(issue_week=s, fit_week=t, horizon=h, target=target, ubigeo=u,
                    partition="held_out" if u.startswith(HOLDOUT) else "train", role=role,
                    feature=feature, family=family, onset=onset, replay_mode=mode,
                    reference_year=(2025 if feature == "census_observation" else y)
                                   if family == "population" else None,
                    relaxed_gates=",".join(f"{role}:{g}" for g in gates), closed_snapshot_pin=pin, k_lag=lag if retrospective else None,
                    number=value if isinstance(value, (float, int)) else None,
                    category=value if isinstance(value, str) else None,
                    resolved_snapshot_id=item.snapshot_id if item else None,
                    resolved_cut_week=item.cut if item else None,
                    resolved_available_at=item.available_at if item else None,
                    value_first_available_at=first.available_at if first else None,
                    source_available_at_provenance=provenance, proxy_available_at=proxy_at,
                    available_at_provenance="imputed_schedule_lag" if proxy_at else provenance,
                    available_at_imputed=(first.imputed or proxy_at is not None) if first else None,
                    surveillance_stage=item.stage if item and item.family in ("case_grid","unlocated_cases",
                                                                               "closure_state") else None,
                    measure_set=measures, class_snapshot_stale=stale))

        def cases(feature, onset, role="inputs", class_column=False):
            measures = "total_and_class" if class_column else "total_only"
            selection = case_selection(store, onset, s, t, role, mode, lag, measures, pin, maturity=maturity)
            gates = (("closed_cases", "case_class") if class_column else ("closed_cases",)) if retrospective else ()
            emit(feature, "cases", onset, role, selection,
                 lambda item, u: cell(store, item, u, epi(onset)[1], int(class_column)),
                 gates, measures)

        cases("recent_total", s - lag * WEEK)
        cases("previous_total", s - (lag + 1) * WEEK)
        cases("total_lag5", s - 5 * WEEK)
        cases("total_lag6", s - 6 * WEEK)
        cases("seasonal_naive", seasonal_week(target))
        if with_class:
            cases("recent_confirmed", s - lag * WEEK, class_column=True)
        cases("target_total", target, "training_labels")
        emit("province", "lineage", s, "inputs", store.resolve("lineage", 0, before),
             lambda item, u: cell(store, item, u, 0), measures="membership")
        for series in (("projection", "census_observation") if y >= 2025 else ("projection",)):
            emit(series, "population", None, "inputs", store.resolve("population", 2025 if series == "census_observation" else y, before, series),
                 lambda item, u: cell(store, item, u, 0), measures=series)
        emit("norm", "regime", s, "inputs", store.resolve("regime", 0, before),
             lambda item, u: cell(store, item, "pilot", 0), measures="rule")
        emit("prior_closed_probable", "closure_state", week(y-1, 1), "inputs",
             store.resolve("closure_state", y-1, before, measures="total_and_class"),
             lambda item, u: cell(store, item, u[:2], 0, 2), measures="total_and_class")
        # A national companion, repeated only for joinability. It never enters cases_total.
        onset = s - lag * WEEK
        cy, cw = epi(onset)
        emit("unlocated_total", "unlocated_cases", onset, "inputs",
             store.resolve("unlocated_cases", cy, None if retrospective else before, scope="national_sentinel", pin=pin),
             lambda item, u: cell(store, item, "999999", cw), ("closed_cases",) if retrospective else ())
        for src in ("era5_land", "chirps_v3"):
            # Most recent complete epi-week present in this small climate cache as of s.
            # Carry its actual onset so a modeler can reject an old observation.
            items = [i for i in store.manifest if i.family == "climate" and i.source == src
                     and i.ingest_status == "accepted" and week(i.year, i.period) <= s]
            gates = ()
            if chirps_proxy and src == "chirps_v3":
                items = [i for i in items if i.stage == "final/sat"
                         and prelim_proxy_at(week(i.year, i.period)) < before
                         and week(i.year, i.period) <= s - lag * WEEK]
                gates = ("chirps_final_as_prelim_proxy",)
            else:
                items = [i for i in items if i.available_at < before]
            latest = max(items, key=lambda i: (i.year, i.period, i.available_at), default=None)
            onset = week(latest.year, latest.period) if latest else None
            emit(src, "climate", onset, "inputs", (latest, False),
                 lambda item, u: cell(store, item, u, item.period), gates, measures=src)
    df = pd.DataFrame(output)
    if df.empty:
        return df
    known = df.number.notna() | df.category.notna()
    df["imputed_value"] = known & df.available_at_imputed.eq(True)
    groups = [df.role, df.horizon, df.partition]
    count = df.imputed_value.groupby(groups).transform("sum")
    denominator = known.groupby(groups).transform("sum")
    df["available_at_imputed_count"] = count
    df["available_at_imputed_share"] = count.div(denominator.where(denominator > 0))
    return df.drop(columns="imputed_value")


def scoring_truth(store, district, onset, before, *, tier, pin=None, maturity=4):
    y, w = epi(onset)
    if tier == "closed" and pin:
        item, _ = store.resolve("case_grid", y, before, "datosabiertos", pin=pin)
        if item and item.available_at >= before:
            item = None
        definition = f"closed:{pin}"
    elif tier == "settled_live" and not pin:
        eligible = [s for s in store.manifest if s.family == "case_grid" and s.source == "observatorio"
                    and s.year == y and s.ingest_status == "accepted" and s.available_at < before
                    and maturity <= (s.cut - onset) // WEEK <= maturity + 2]
        first_cut = min((s.cut for s in eligible), default=None)
        item = max((s for s in eligible if s.cut == first_cut), key=lambda s: s.available_at, default=None)
        definition = f"settled_live:M{maturity}+2"
    else:
        raise ValueError("Select one truth tier and pin closed truth")
    value, _ = cell(store, item, district, w)
    return dict(value=value, truth_definition_id=definition, truth_snapshot_id=item.snapshot_id if item else None,
                truth_cut_week=item.cut if item else None,
                truth_maturity_weeks=(item.cut - onset) // WEEK if item and item.cut else None,
                capture_completed_at=item.available_at if item and item.cut else None)


def outbreak_events(store, pin, before, start_year=2015, end_year=2025):
    """Count starts of runs once, then check whether all four horizons can be evaluated."""
    counts = Counter()
    districts = membership(store, week(end_year, 52))
    for u in districts:
        run = 0
        start = None
        prior_known = False
        # Read the preceding season too, so a run that crosses New Year has one start.
        for y in range(start_year - 1, end_year + 1):
            last = (week(y+1, 1) - week(y, 1)) // WEEK
            for w in range(1, last + 1):
                onset = week(y, w)
                n = scoring_truth(store, u, onset, before, tier="closed", pin=pin)["value"]
                if n is None or n < 5:
                    run, start, prior_known = 0, None, n is not None
                    continue
                if run == 0 and prior_known:
                    start = onset
                run += 1
                if run != 3 or start is None or epi(start)[0] < start_year:
                    continue
                season = epi(start)[0]
                counts[season, "starts"] += 1
                for lag in (1, 2):
                    evaluable = 0
                    for h in range(1, 5):
                        s = start - h * WEEK
                        if u not in membership(store, s):
                            continue
                        inputs = (s - lag * WEEK, seasonal_week(start))
                        values = []
                        for d in inputs:
                            item, _ = case_selection(store, d, s, s, "inputs", "closed_retrospective",
                                                     lag, "total_only", pin)
                            values.append(cell(store, item, u, epi(d)[1])[0] if d else None)
                        if all(v is not None for v in values):
                            counts[season, f"k{lag}_h{h}"] += 1
                            evaluable += 1
                    if evaluable == 4:
                        counts[season, f"k{lag}_all_horizons"] += 1
    return {year: {name: counts[year, name] for name in ("starts", "k1_all_horizons", "k2_all_horizons", *(
        f"k{k}_h{h}" for k in (1, 2) for h in range(1, 5)))} for year in range(start_year, end_year+1)}
