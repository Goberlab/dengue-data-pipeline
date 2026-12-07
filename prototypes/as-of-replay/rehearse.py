"""Build the pilot store and two separate sets of rehearsal frames."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import pandas as pd

from frames import frame, outbreak_events
from sources import ARCHIVE, CLOSED, DATA, OUT, climate, fetch, geography, ingest_cases, populations
from store import PILOT, Store, cutoff, week

ISSUES = [(2006, 14), (2006, 15), (2013, 5), (2013, 6), (2017, 18), (2023, 20),
          (2025, 52), (2025, 53), (2026, 1), (2026, 8), (2026, 42), (2026, 47), (2026, 48)]


def build():
    fetch()
    pins = json.loads(Path(__file__).with_name("source_sha256.json").read_text())
    for name, digest in pins.items():
        path = DATA / name if "/" in name else ARCHIVE / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Input differs from the rehearsal pin: {name}")
    store = Store()
    names = geography(store)
    populations(store, names)
    climate(store)
    ingest_cases(store, names)
    store.save(OUT)
    (OUT / "source_sha256.json").write_text(json.dumps(pins, indent=2, sort_keys=True) + "\n")


def live_deltas(store):
    before, after = [store.resolve("cases", 2026, cutoff(week(2026, w)))[0] for w in (47, 48)]
    results = {}
    for dep in PILOT:
        keys = [k for k in store.state(before) if k[0].startswith(dep)]
        delta = {}
        for k in keys:
            a, _ = store.values(before, k)
            b, _ = store.values(after, k)
            delta[k] = tuple(b[i]-a[i] for i in range(3))
        totals = [sum(store.values(s, k)[0][0] for k in keys if k[1] == 42) for s in (before, after)]
        results[dep] = dict(onset42=totals, changed_cells=sum(any(v) for v in delta.values()),
                            changed_total=sum(v[0] != 0 for v in delta.values()),
                            districts=len({u for (u, _), v in delta.items() if any(v)}),
                            change=[sum(v[i] for v in delta.values()) for i in range(3)])
    return results


def extracts(store):
    metrics = {}
    store_id = hashlib.sha256((OUT / "manifest.parquet").read_bytes()).hexdigest()
    for mode in ("strict_as_of", "closed_retrospective"):
        parts = []
        for y, w in ISSUES:
            s = week(y, w)
            if mode == "closed_retrospective" and s >= week(2026, 47):
                continue
            # Fit at the declared later cutoff, retaining the issue-week snapshot of inputs.
            t = week(2026, 48) if mode == "strict_as_of" else s
            for k in ((1,) if mode == "strict_as_of" else (1, 2)):
                df = frame(store, s, t, mode=mode, lag=k, with_class=True,
                           pin=CLOSED[-1] if mode == "closed_retrospective" else None)
                parts.append(df)
        result = pd.concat(parts, ignore_index=True)
        result["manifest_sha256"] = store_id
        result.to_parquet(OUT / f"{mode}.parquet", index=False)
        metrics[mode] = {"rows": len(result)}
        for role, rows in result.groupby("role"):
            gate = rows.issue_week.map(cutoff) if role == "inputs" else rows.fit_week.map(cutoff)
            released = pd.to_datetime(rows.resolved_available_at, utc=True)
            first = pd.to_datetime(rows.value_first_available_at, utc=True)
            known = rows.number.notna() | rows.category.notna()
            metrics[mode][role] = dict(known=int(known.sum()),
                imputed=int((known & rows.available_at_imputed.eq(True)).sum()),
                unexpected_leakage=int((((released >= gate) | (first >= gate)) & rows.relaxed_gates.eq("")).sum()))
    return metrics


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse", action="store_true", help="use the last built manifest and facts")
    args = parser.parse_args()
    start = time.perf_counter()
    if not args.reuse:
        build()
    store = Store.load(OUT)
    summary = dict(slices=len(store.manifest), replayed=store.verify(),
                   facts={family: sum(len(store.changes[m]) for m in store.manifest if m.family == family)
                          for family in sorted({m.family for m in store.manifest})},
                   revisions=live_deltas(store), frames=extracts(store),
                   events=outbreak_events(store, CLOSED[-1], cutoff(week(2026, 48))))
    summary["seconds"] = round(time.perf_counter() - start, 2)
    (OUT / "findings.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
