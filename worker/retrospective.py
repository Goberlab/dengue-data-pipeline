"""An explicit closed-case replay for the 116-district pilot. Never used for live inputs."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from dengue_panel.manifest import check, cutoff
from dengue_panel.validation import INPUT, LABEL, POPULATION, UTC

from .archive import weeks
from .history import CLOSED_AT, CLOSED_ID, FILES, PILOT, official_totals
from .weather import sha

REFERENCES = "pilot-reference-2026-12"
PROJECTIONS = "a66007feb611cf271b5c999eb7c89881b9c21f789a811ed3d43248606770a568"
DELAY = "6ebc9ab76e7ec4226fbc54c6fceb02b462884821cd524c6169b210ed7154de8d"
REVIEW = Path(__file__).with_name("closed-coverage.json")
YEARS = (2023, 2024, 2025)
FIT = (2026, 2)
# Export observations for both a 20-week history at lag 1 and at lag 2.
HISTORY = 21
LAG = 1


def approved(file=REVIEW):
    if not file.is_file():
        return False
    doc = json.loads(file.read_bytes())
    check(
        doc["source_sha256"] == FILES[-1][3]
        and doc["source"] == "datosabiertos"
        and doc["target_kind"] == "hold"
        and doc["snapshot_id"] == CLOSED_ID
        and datetime.fromisoformat(doc["effective_at"]) == CLOSED_AT
        and doc["column"] == "cases_total"
        and doc["decision"] == "clear_hold"
        and doc["stage"] == "closed"
        and set(doc["departments"]) == PILOT
        and doc["years"] == [2022, *YEARS]
        and doc["reason"].strip()
        and datetime.fromisoformat(doc["decided_at"]) >= CLOSED_AT,
        "Invalid initial coverage review",
    )
    return True


def calendar():
    return [(y, w) for y in (2022, *YEARS) for w in range(1, weeks(y) + 1)]


def complete(climate, roster):
    # The final issue's observation window ends one week before the final label.
    return all(
        (u, y, w) in climate for y, w in calendar()[weeks(2022) - HISTORY : -LAG] for u in roster
    )


def projections(checkpoint, roster):
    choices = pq.read_table(checkpoint.editions).to_pylist()
    check(len(choices) == 116 * 6, "Projection catalog incomplete")
    for y, w in calendar()[weeks(2022) :]:
        published = {}
        for row in sorted(choices, key=lambda r: r["available_at"]):
            if row["available_at"] < cutoff(y, w) and row["reference_year"] <= y:
                published[row["ubigeo"], row["reference_year"]] = row
        check({u for u, _ in published} == roster, "Projection coverage gap")
        for key in sorted(published):
            yield dict(published[key], issue_epi_year=y, issue_epi_week=w)


def cell(counts, roster, key):
    """The only implied zeros are inside the reviewed, complete closed line list."""
    u, y, w = key
    check(u in roster and y in (2022, *YEARS) and 1 <= w <= weeks(y), "Outside reviewed coverage")
    return counts.get(key, 0)


def write_frames(folder, checkpoint, roster, climate, reviewed):
    check(approved(), "No dated review of closed pilot coverage")
    check(len(roster) == 116 and complete(climate, roster), "Incomplete training window")
    counts, totals = reviewed
    timeline = calendar()
    files = {}

    def save(name, rows, schema):
        path = folder / (name + ".parquet")
        pq.write_table(
            pa.Table.from_pylist(rows, schema=pa.schema(schema)),
            path,
            row_group_size=65536,
            compression="zstd",
        )
        files[path.name] = sha(path)

    save("population--history", list(projections(checkpoint, roster)), POPULATION)
    labels = []
    inputs = []
    for idx, (y, w) in enumerate(timeline):
        if y not in YEARS:
            continue
        if w == 1:
            inputs = []
        for u in sorted(roster):
            key = (u, y, w)
            check(cutoff(y, w) <= cutoff(*FIT) - timedelta(weeks=LAG), "Immature target")
            labels.append(
                {
                    "ubigeo": u,
                    "fit_epi_year": FIT[0],
                    "fit_epi_week": FIT[1],
                    "epi_year": y,
                    "epi_week": w,
                    "cases_total": cell(counts, roster, key),
                    "label_status": "available",
                    "resolved_snapshot_id": CLOSED_ID,
                    "resolved_available_at": CLOSED_AT,
                }
            )
            for oy, ow in timeline[idx - HISTORY : idx]:
                obs = u, oy, ow
                # S+7 at the start of Saturday in Lima. Preserve the actual capture timestamp.
                proxy = cutoff(oy, ow) + timedelta(days=6)
                check(proxy < cutoff(y, w), "Ineligible weather proxy")
                inputs.append(
                    {
                        "issue_epi_year": y,
                        "issue_epi_week": w,
                        "ubigeo": u,
                        "epi_year": oy,
                        "epi_week": ow,
                        "cases_total": cell(counts, roster, obs),
                        "cases_status": "recorded",
                        "cases_resolved_snapshot_id": CLOSED_ID,
                        "cases_resolved_available_at": CLOSED_AT,
                        **climate[obs],
                        "era5_proxy_first_available_at": proxy,
                        "era5_proxy_provenance": "imputed_schedule_lag",
                    }
                )
        if w == weeks(y):
            check(len(inputs) == weeks(y) * 116 * HISTORY, "Incomplete stack")
            save(
                f"training_inputs--{y}",
                inputs,
                dict(
                    INPUT,
                    era5_proxy_first_available_at=UTC,
                    era5_proxy_provenance=pa.string(),
                    era5_source_hashes=pa.list_(pa.string()),
                ),
            )
    check(len(labels) == 18212, "Invalid label grid")
    save("training_labels", labels, LABEL)
    checks = official_totals()
    closure = []
    for y in (2022, *YEARS):
        for dep in ["00", *sorted(PILOT)]:
            stamp, n = checks[y, dep]
            at = datetime.fromisoformat(stamp + "T05:00:00Z") + timedelta(days=1)
            closure.append(
                {
                    "epi_year": y,
                    "department_code": dep,
                    "cases_total": totals[y, dep],
                    "cdc_closed_total": n,
                    "difference": totals[y, dep] - n,
                    "available_at": max(CLOSED_AT, at),
                }
            )
    save(
        "closure_state",
        closure,
        {
            "epi_year": pa.int16(),
            "department_code": pa.string(),
            "cases_total": pa.int32(),
            "cdc_closed_total": pa.int32(),
            "difference": pa.int32(),
            "available_at": UTC,
        },
    )
    shutil.copyfile(checkpoint.delay, folder / "piura_delay.parquet")
    files["piura_delay.parquet"] = DELAY
    return files


def retain_training(base, folder):
    """Advancing the strict issue must not re-vintage or drop the approved history."""
    check(
        base.release.training_mode == "closed_retrospective"
        and base.release.closed_snapshot_id == CLOSED_ID
        and base.release.k_lag == LAG,
        "Unexpected training release. Review before extending it.",
    )
    files = {}
    for a in base.release.assets:
        if a.table == "forecast_inputs" or a.name == "population.parquet":
            continue
        shutil.copyfile(a.path(base.root), folder / a.name)
        files[a.name] = a.sha256
    check("population--history.parquet" in files, "Missing historical projection partition")
    return files
