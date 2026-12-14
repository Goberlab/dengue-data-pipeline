"""Offline tests for Sala weekly coverage and the Observatorio timing report."""

import csv
import datetime as dt
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archive as a
import cut_windows


class BackfillTests(unittest.TestCase):
    def test_server_failure_on_padded_path_cannot_become_a_missing_week(self):
        with (
            patch.object(a, "http", side_effect=[(503, {}, b""), (404, {}, b"")]),
            self.assertRaisesRegex(a.ArchiveError, "SE04.*503"),
        ):
            a._sala_pdf_head(2020, 4)

    def test_imputed_even_with_unique_server_date_and_later_modification(self):
        row = {
            "held": True,
            "epi_week": "2025-SE17",
            "printed_epi_week": "2025-SE17",
            "last_modified": "Wed, 07 May 2025 14:10:24 GMT",
            "pdf_created": "2025-05-07T09:10:24-05:00",
            "pdf_modified": "2025-05-07T09:12:00-05:00",
        }
        manifest, _ = a.sala_pdf_manifest([row])
        (result,) = csv.DictReader(io.StringIO(manifest))
        self.assertEqual(result["available_at"], "2025-05-07T14:12:04+00:00")
        self.assertEqual(result["available_at_imputed"], "True")
        self.assertEqual(result["available_at_provenance"], "imputed_conservative_bound")

    def test_week_and_printed_cut_floors(self):
        row = {"printed_epi_week": "2025-SE53", "pdf_created": "2026-01-01T00:00:00Z"}
        self.assertEqual(a.sala_pdf_available_at(row)[0], "2026-01-04T05:00:00+00:00")
        row["printed_cuts"] = ["2026-01-05", "2026-01-05T16:00:00-05:00"]
        self.assertEqual(a.sala_pdf_available_at(row)[0], "2026-01-06T05:00:00+00:00")

    def test_no_availability_for_wrong_or_unknown_week(self):
        rows = [
            {"held": True, "epi_week": "2025-SE52", "printed_epi_week": "2025-SE49"},
            {"held": True, "epi_week": "2025-SE50"},
            {"held": False, "epi_week": "2025-SE51"},
        ]
        output, _ = a.sala_pdf_manifest(rows)
        manifest = list(csv.DictReader(io.StringIO(output)))
        self.assertEqual([r["week_status"] for r in manifest], ["mismatch", "unverified", "missing"])
        self.assertFalse(any(r["available_at"] for r in manifest))

    def test_cached_backfill_preserves_coverage_and_skips_invalid_week_53(self):
        def head(y, w):
            if (y, w) == (2025, 53):
                return "pdf", 200, {"Last-Modified": "Thu, 15 Jan 2026 20:01:15 GMT"}
            return "missing", 302, {}

        facts = dict.fromkeys(a.PDF_FACTS)
        facts.update(printed_epi_week="2025-SE53", pdf_modified="2026-01-15T14:57:37-05:00")
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(a, "_sala_pdf_head", head),
            patch.object(a, "_sala_pdf_get", return_value=(b"%PDF", facts)) as get,
            patch.object(a.time, "sleep"),
        ):
            for _ in range(2):
                store = a.Store("sala-pdf", Path(folder), None)
                a.sala_pdf(store, (2020, 2025))
                manifest = next(p for p in store.files if p.suffix == ".csv")
                with manifest.open(newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 314)
                self.assertEqual(
                    [r["epi_week"] for r in rows if r["epi_week"].endswith("53")], ["2020-SE53", "2025-SE53"]
                )
                self.assertEqual(rows[-1]["available_at"], "2026-01-15T19:57:41+00:00")
            get.assert_called_once_with("pdf")


def read(cut_date, timestamp):
    day = dt.date.fromisoformat(cut_date)
    week = a.epi_week(day)[1]
    return {
        "fecha_corte": day.strftime("%d-%m-%Y"),
        "actualizacion": day.strftime("%d-%m-%Y"),
        "semana_corte": week,
        "fecha_corte_se": week,
        "fetched_at_utc": timestamp,
    }


class CutWindowTests(unittest.TestCase):
    def test_skip_bad_labels_and_count_only_observed_weekly_changes(self):
        rows = [
            read("2026-11-27", "2026-12-07T21:00:00Z"),
            read("2026-11-28", "2026-12-09T04:00:00Z"),
            dict(read("2026-12-05", "2026-12-09T05:00:00Z"), semana_corte="48|49"),
            read("2026-12-12", "2026-12-16T06:00:00Z"),
        ]
        result = cut_windows.report(rows)
        self.assertIsNone(result["usual_day"])
        self.assertEqual(result["reads"], 3)
        (window,) = result["windows"]
        self.assertEqual(window["cut"], "2026-SE49")
        self.assertEqual(window["last_old_lima"], "2026-12-08T23:00:00-05:00")
        self.assertEqual(len(result["spread"]), 7)

    def test_four_changes_across_new_year_with_ambiguous_day(self):
        rows = []
        for i in range(4):
            day = dt.date(2026, 12, 12) + dt.timedelta(weeks=i)
            wed = day + dt.timedelta(days=11)
            rows.append(read(day.isoformat(), wed.isoformat() + ("T04:30:00Z" if i == 3 else "T11:00:00Z")))
            rows.append(read((day + dt.timedelta(weeks=1)).isoformat(), wed.isoformat() + "T15:00:00Z"))
        self.assertIsNone(cut_windows.report(rows[:-1])["usual_day"])
        result = cut_windows.report(rows)
        self.assertEqual(result["usual_day"], "Wednesday")
        self.assertEqual(result["spread"], {"Tuesday": (0, 1), "Wednesday": (3, 4)})
        self.assertEqual(result["windows"][-1]["cut"], "2027-SE01")

    def test_reject_cut_regression(self):
        with self.assertRaises(a.ArchiveError):
            cut_windows.report(
                [read("2026-12-05", "2026-12-11T10:00:00Z"), read("2026-11-28", "2026-12-12T10:00:00Z")]
            )
