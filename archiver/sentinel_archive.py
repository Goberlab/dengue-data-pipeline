# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.64.1", "openpyxl==3.1.5"]
# ///
"""Archive the six Metaxénicas charts and run Gate 3 Check B on shared cuts."""
import argparse
import datetime as dt
import json
import os
import subprocess
from pathlib import Path

import check_sentinels as cs
from archive import Store, check, epi_week, now_stamps

ARCHIVE = "Goberlab/dengue-data-archive"
MET = "metaxenicas"
CHECK = "sentinel-check"


def next_pair(store, snapshots, state):
    # A failed issue post needs only the saved report, even if the sources have moved on.
    if state.get("pending"):
        return state["pairs"][state["pending"]]
    national = store.load_state("observatorio").get("snapshots", {})
    unchecked = (national.keys() & snapshots.keys()) - state.get("pairs", {}).keys()
    if unchecked:
        date = min(unchecked)
        return {"fecha_corte": date, "observatorio": national[date], MET: snapshots[date]}


def output(name, due):
    line = f"{name}={str(due).lower()}"
    print(line)
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a") as f:
            print(line, file=f)


def probe(store):
    snapshots = store.load_state().get("snapshots", {})
    # A live outage must not block a comparison of two completed snapshots.
    output("check_due", bool(next_pair(store, snapshots, store.load_state(CHECK))))
    cut = cs.read_cut()
    print(json.dumps(cut))
    output("sentinels_due", cut["fecha_corte"] not in snapshots)


def capture(store):
    snapshots = store.load_state().get("snapshots", {})
    cut = cs.read_cut(retry=True)
    date = cut["fecha_corte"]
    if date in snapshots:
        print(f"Already captured Metaxénicas for {date}")
        return
    charts, counts = cs.fetch_charts(cut)
    for ub, chart in charts.items():
        store.add(f"{ub}.json", json.dumps(chart, ensure_ascii=False).encode(),
                  {"url": cs.METAXENICAS_URL, "ubigeo": ub, "filters": cs.SENTINELS[ub]})
    completed = now_stamps()["fetched_at_utc"]
    store.stamps["completed_at_utc"] = completed
    snapshots[date] = store.stamps["stamp"]
    store.commit({**cut, "completed_at_utc": completed, "snapshots": snapshots}, cut)
    print(f"Captured {len(charts)} charts and {len(counts)} cells for {date}")


def read_snapshot(store, source, pair):
    stamp = pair[source]
    month = dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").strftime("%Y-%m")
    tag = f"{source}-{month}"
    root = store.staging / source / stamp
    path = root / f"{source}_{stamp}_meta.json"
    if store.repo:
        store.gh("release", "download", tag, "-D", str(root), "-p", path.name, "--clobber")
    meta = json.loads(path.read_text())
    check(meta["source"] == source and meta["stamp"] == stamp and meta.get("completed_at_utc"),
          f"expected completed {source} snapshot {stamp}")
    cut = meta["summary"]
    date = pair["fecha_corte"]
    check(cut["fecha_corte"] == date and epi_week(dt.date.fromisoformat(date)) ==
          (cut["cut_epi_year"], cut["cut_epi_week"]), f"{path.name}: wrong cut for {date}")
    records = cs.pilot_workbooks(meta) if source == "observatorio" else meta["files"]
    check(len(records) == 6, f"{path.name}: expected six assets for Check B")
    if store.repo:
        patterns = [arg for f in records for arg in ("-p", f["asset"])]
        store.gh("release", "download", tag, "-D", str(root), *patterns, "--clobber")
    return path, meta


def compare_snapshots(store, pair):
    met_path, met = read_snapshot(store, MET, pair)
    charts = {f["ubigeo"]: json.loads(cs.verified_asset(met_path, f).read_text()) for f in met["files"]}
    counts = cs.chart_counts(charts, met["summary"])
    obs_path, obs = read_snapshot(store, "observatorio", pair)
    result = cs.compare(obs_path, obs, met["summary"], counts, store.stamps["fetched_at_utc"])
    result["metaxenicas_meta"] = met_path.name
    store.stamps["completed_at_utc"] = result["completed_at_utc"]
    store.add_text("comparison.json", json.dumps(result, indent=2))
    return {**pair, "cells": len(counts), "mismatches": result["mismatches"],
            "observatorio_actualizacion": result["observatorio_actualizacion"],
            "metaxenicas_actualizacion": met["summary"]["actualizacion"],
            "release": f"{CHECK}-{store.stamps['month']}", "asset": store.files[-1].name}


def report(store, summary):
    date = summary["fecha_corte"]
    year, week = epi_week(dt.date.fromisoformat(date))
    status = "Mismatch" if summary["mismatches"] else "Pass"
    title = f"Gate 3 Check B for {date}"
    obs, met = summary["observatorio_actualizacion"], summary["metaxenicas_actualizacion"]
    body = (f"**{status}**. Across the six sentinel districts through {year} SE {week:02d}, "
            f"{summary['mismatches']} of {summary['cells']} counts differ.\n\n"
            f"Observatorio updated {obs}. Metaxénicas updated {met}.")
    if obs != met:
        body += " Review publication lag before deciding on production ingest or fallback."
    if store.repo:
        url = f"https://github.com/{store.repo}/releases/download/{summary['release']}/{summary['asset']}"
        body += f"\n\n[Download the comparison]({url})"
    print(title, body, sep="\n")
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a") as f:
            print(f"## {title}\n\n{body}\n", file=f)
    if store.repo:
        # A previous run might have posted the issue before its final state upload failed.
        issues = store.gh("issue", "list", "--state", "all", "--json", "title", "--limit", "100")
        if not any(i["title"] == title for i in json.loads(issues.stdout)):
            store.gh("issue", "create", "--title", title, "--body", body)


def run_check(store):
    state = store.load_state()
    pair = next_pair(store, store.load_state(MET).get("snapshots", {}), state)
    if not pair:
        print("No unchecked shared cut")
        return 0
    if "pending" not in state:
        summary = compare_snapshots(store, pair)
        state["pending"] = pair["fecha_corte"]
        state.setdefault("pairs", {})[pair["fecha_corte"]] = summary
        store.commit(state, summary)
    summary = state["pairs"][state.pop("pending")]
    report(store, summary)
    # Save only the notification status. A fresh Store has no assets to upload again.
    Store(CHECK, store.staging, store.repo).commit(state, {})
    return int(summary["mismatches"] > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("probe", "capture", "check"))
    parser.add_argument("--staging", type=Path, default=Path("data/archive-staging"))
    parser.add_argument("--publish", choices=[ARCHIVE])
    args = parser.parse_args()
    store = Store(CHECK if args.action == "check" else MET, args.staging, args.publish)
    if args.publish:
        private = subprocess.check_output(
            ["gh", "repo", "view", ARCHIVE, "--json", "isPrivate", "--jq", ".isPrivate"], text=True)
        check(private.strip() == "true", "Check B requires a private archive")
    if args.action == "probe":
        probe(store)
    elif args.action == "capture":
        capture(store)
    else:
        return run_check(store)


if __name__ == "__main__":
    raise SystemExit(main())
