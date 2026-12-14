"""Bound weekly Observatorio changes using consecutive valid reads of cut-log.csv."""

import argparse
import calendar
import csv
import datetime as dt
from collections import Counter
from pathlib import Path

import archive as a


def report(rows) -> dict:
    previous = None
    reads = 0
    windows = []
    certain, possible = Counter(), Counter()
    for row in rows:
        cut = a._logged_cut(row)
        if cut is None:
            continue
        stamp = dt.datetime.fromisoformat(row["fetched_at_utc"])
        a.check(stamp.tzinfo is not None, "Missing UTC offset")
        now = stamp.astimezone(a.LIMA)
        reads += 1
        if previous:
            last, old = previous
            a.check(now >= last, "Out-of-order cut log")
            a.check(cut.fecha_corte >= old.fecha_corte, f"Cut regressed at {now}")
            if cut.week != old.week:
                # A jump across multiple epi-weeks gives just one observed change.
                days = {
                    calendar.day_name[(last.weekday() + i) % 7]
                    for i in range(min(7, (now.date() - last.date()).days + 1))
                }
                possible.update(days)
                if len(days) == 1:
                    certain.update(days)
                windows.append(
                    {
                        "cut": f"{cut.cut_epi_year}-SE{cut.cut_epi_week:02d}",
                        "last_old_lima": last.isoformat(),
                        "first_new_lima": now.isoformat(),
                        "actualizacion": cut.actualizacion.isoformat(),
                    }
                )
        previous = now, cut

    # Report a mode only when no allocation of cross-midnight windows could tie or beat it.
    usual = None
    if len(windows) >= 4:
        for day, count in certain.items():
            if all(count > possible[other] for other in calendar.day_name if other != day):
                usual = day
    return {
        "reads": reads,
        "windows": windows,
        "usual_day": usual,
        "spread": {d: (certain[d], possible[d]) for d in calendar.day_name if possible[d]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    with parser.parse_args().log.open(newline="") as f:
        result = report(csv.DictReader(f))
    print(f"{result['reads']} valid reads, {len(result['windows'])} weekly changes")
    for window in result["windows"]:
        print("{cut}  ({last_old_lima}, {first_new_lima}]  Actualización {actualizacion}".format(**window))
    for day, (low, high) in result["spread"].items():
        print(f"{day}  {low} to {high} changes")
    print("Usual day in Lima", result["usual_day"] or "undetermined")
