"""Regression tests for monthly sources, cohort boundaries, and decision integrity."""

from contextlib import closing
import csv
from datetime import date, datetime
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from shutil import copytree
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from src.diagnose import DATA_FAILURE, INCONCLUSIVE, INSUFFICIENT, NO_ESCALATION, REVIEW_SIGNAL, DataQualityFailure, table
from src.io_utils import write_csv, write_json
from src.monthly_core import clock_kind, independent_cohorts, populate, reconcile_cohorts, sql_cohorts, stage_monthly
from src.monthly_decisions import PRIORITY, QUALITY, RECURRENT, TEMPORARY, classify_series, month_screen, verify_decisions, write_decisions
from src.monthly_scope import periods, read_monthly_scope
from src.monthly_source import count_url, grouped_counts, projection_groups, projection_url, verify_group_parity
from src.stage import FIELDS


ROOT = Path(__file__).resolve().parents[1]
SCOPE = ROOT / "config/analysis.json"
EVIDENCE = ROOT / "results"
ID = "Illegal Dumping"
MC = "Missed Collection"


def file_rows(records) -> bytes:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(FIELDS)
    writer.writerows((key, opened, closed, "DSNY", category, "STATEN ISLAND", status)
                     for key, opened, closed, category, status in records)
    return buffer.getvalue().encode("utf-8")


class MonthlyCalendarTests(unittest.TestCase):
    def setUp(self):
        self.scope = read_monthly_scope(SCOPE)

    def test_month_grid_and_leap_exposure(self):
        grid = {period.key: period for period in periods(self.scope)}
        self.assertEqual(len(grid), 24)
        self.assertEqual((grid["2023-02"].calendar_days, grid["2024-02"].calendar_days), (28, 29))
        self.assertEqual(grid["2024-12"].cutoff(30), date(2025, 1, 30))
        self.assertEqual(grid["2024-12"].cutoff(90), date(2025, 3, 31))

    def test_dst_ambiguous_nonexistent_and_unique(self):
        zone = ZoneInfo("America/New_York")
        self.assertEqual(clock_kind(datetime(2024, 3, 10, 2, 30), zone), "nonexistent")
        self.assertEqual(clock_kind(datetime(2024, 11, 3, 1, 30), zone), "ambiguous")
        self.assertEqual(clock_kind(datetime(2024, 11, 3, 3, 30), zone), "unique")

    def test_december_deadlines_unknown_and_empty_group(self):
        body = file_rows([
            ("1", "2024-12-31T09:00:00", "2025-01-07T23:00:00", ID, "Closed"),
            ("2", "2024-12-31T09:00:00", "2025-01-14T23:00:00", ID, "Closed"),
            ("3", "2024-12-31T09:00:00", "2025-01-30T23:00:00", ID, "Closed"),
            ("4", "2024-12-31T09:00:00", "2025-01-31T14:00:00", ID, "Closed"),
            ("5", "2024-12-31T09:00:00", "", ID, "In Progress"),
            ("6", "2024-12-31T09:00:00", "", ID, "Closed"),
        ])
        with closing(sqlite3.connect(":memory:")) as db:
            populate(db, stage_monthly([body], self.scope["timezone"]), self.scope)
            rows = sql_cohorts(db, self.scope)
        independent, _ = independent_cohorts([body], self.scope)
        self.assertEqual(len(reconcile_cohorts(rows, independent)), 144)
        selected = [r for r in rows if r["intake_month"] == "2024-12" and r["complaint_type"] == ID]
        self.assertEqual([r["timely"] for r in selected], [1, 2, 3])
        self.assertEqual([r["known"] for r in selected], [5, 5, 5])
        self.assertEqual([r["unknown"] for r in selected], [1, 1, 1])
        self.assertEqual(selected[-1]["recorded_after_cutoff"], 1)
        absent = next(row for row in rows if row["intake_month"] == "2024-12" and row["complaint_type"] == MC)
        self.assertEqual((absent["mature"], absent["rate_pct"]), (0, ""))

    def test_leap_day_at_exact_seven_day_deadline(self):
        body = file_rows([("1", "2024-02-29T08:00:00", "2024-03-07T22:05:00", ID, "Closed")])
        group, _ = independent_cohorts([body], self.scope)
        row = group["2024-02", ID, 7]
        self.assertEqual((row["cutoff_date"], row["timely"]), ("2024-03-07", 1))


class SourceRouteTests(unittest.TestCase):
    def setUp(self):
        self.scope = read_monthly_scope(SCOPE)

    def test_projection_keeps_exact_privacy_fields_and_order(self):
        params = parse_qs(urlsplit(projection_url(self.scope, 4293, 10000)).query)
        self.assertEqual(params["$select"], [",".join(FIELDS)])
        self.assertEqual(params["$order"], ["created_date ASC, unique_key ASC"])
        self.assertIn("created_date < '2025-01-01T00:00:00'", params["$where"][0])
        self.assertEqual(params["$offset"], ["10000"])
        self.assertEqual(parse_qs(urlsplit(count_url(self.scope)).query)["$group"],
                         ["date_trunc_ym(created_date), complaint_type"])

    def test_duplicate_key_across_pages_is_rejected(self):
        page = file_rows([("1", "2024-02-29T08:00:00", "", ID, "Open")])
        with self.assertRaisesRegex(ValueError, "unique ID"):
            projection_groups([page, page], self.scope)

    def test_out_of_order_page_is_rejected(self):
        first = file_rows([("2", "2024-02-29T08:00:00", "", ID, "Open")])
        second = file_rows([("1", "2024-02-28T08:00:00", "", ID, "Open")])
        with self.assertRaisesRegex(ValueError, "order"):
            projection_groups([first, second], self.scope)

    def test_non_observed_count_groups_are_zero_and_changes_are_held(self):
        observed = grouped_counts(json.dumps([{"intake_month": "2024-02-01T00:00:00",
                                               "complaint_type": ID, "records": "15"}]).encode(), self.scope)
        self.assertEqual(len(observed), 48)
        self.assertEqual(sum(observed.values()), 15)
        self.assertEqual(observed["2024-02", MC], 0)
        with self.assertRaisesRegex(ValueError, "publisher"):
            verify_group_parity(observed, {("2024-02", ID): 14})


class ReviewIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "results"
        copytree(EVIDENCE, self.path)
        self.scope = read_monthly_scope(SCOPE)

    def change_window(self, days):
        path = self.path / "window_pairs.csv"
        rows = table(path)
        item = next(row for row in rows if int(row["window_days"]) == days)
        item["current_rate_pct"] = "82.000000"
        write_csv(path, rows)

    def test_tampered_primary_comparison_is_rejected(self):
        self.change_window(14)
        with self.assertRaisesRegex(DataQualityFailure, "window_pairs.csv"):
            verify_decisions(self.path, self.scope)

    def test_tampered_seven_day_comparison_is_rejected(self):
        self.change_window(7)
        with self.assertRaisesRegex(DataQualityFailure, "window_pairs.csv"):
            verify_decisions(self.path, self.scope)

    def test_tampered_month_intake_used_by_figures_is_rejected(self):
        path = self.path / "intake_months.csv"
        rows = table(path)
        rows[0]["recorded_intake"] = "0"
        write_csv(path, rows)
        with self.assertRaisesRegex(DataQualityFailure, "artifact changed"):
            verify_decisions(self.path, self.scope)

    def test_changing_the_monthly_cohort_contract_holds(self):
        self.scope["start"] = "2023-02-01"
        with self.assertRaises(DataQualityFailure):
            write_decisions(self.path, self.scope)
        decision = json.loads((self.path / "decision.json").read_text(encoding="utf-8"))
        self.assertEqual(decision["state"], DATA_FAILURE)
        self.assertNotIn("categories", decision)

    def test_minimum_1000_cannot_return_continue_monitoring(self):
        self.scope["policy"]["minimum_known"] = 1000
        decision = write_decisions(self.path, self.scope)
        self.assertEqual(decision["state"], INSUFFICIENT)
        self.assertNotEqual(decision["action"], "continue_monitoring")
        self.assertEqual(verify_decisions(self.path, self.scope)[0], decision)

    def test_approved_two_point_sensitivity_is_separate(self):
        decision, tables = verify_decisions(self.path, self.scope)
        self.assertEqual(decision["state"], NO_ESCALATION)
        variant = next(row for row in tables["threshold_sensitivity.csv"] if row["complaint_type"] == MC
                       and row["decline_pp"] == 2 and row["minimum_known"] == 50 and row["recurrent_months_required"] == 3)
        self.assertEqual((variant["classification"], variant["supported_months"]), (PRIORITY, "1 2 11"))


class DecisionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.policy = read_monthly_scope(SCOPE)["policy"]

    def test_recurrence_requires_two_quarters_and_additional_late_counts(self):
        pairs = {1: {"late_change": 3}, 2: {"late_change": 3}, 3: {"late_change": 3}, 4: {"late_change": 3}}
        first = classify_series({1: REVIEW_SIGNAL, 2: REVIEW_SIGNAL, 3: REVIEW_SIGNAL, 4: NO_ESCALATION},
                                pairs, self.policy, 3)
        self.assertEqual(first["state"], TEMPORARY)
        second = classify_series({1: REVIEW_SIGNAL, 2: REVIEW_SIGNAL, 3: NO_ESCALATION, 4: REVIEW_SIGNAL},
                                 pairs, self.policy, 3)
        self.assertEqual(second["state"], PRIORITY)
        partial = classify_series({1: REVIEW_SIGNAL, 2: REVIEW_SIGNAL, 4: REVIEW_SIGNAL},
                                  {month: {"late_change": -1} for month in (1, 2, 4)}, self.policy, 3)
        self.assertEqual(partial["state"], RECURRENT)

    def test_ambiguous_and_quality_states_are_explicit(self):
        pair = {"prior": {"mature": 100, "unknown": 1}, "current": {"mature": 100, "unknown": 2},
                "minimum_known": 98, "low_delta": Fraction(-6), "high_delta": Fraction(-4)}
        self.assertEqual(month_screen(pair, self.policy, 5, 50), INCONCLUSIVE)
        pair["current"]["unknown"] = 20
        self.assertEqual(month_screen(pair, self.policy, 5, 50), QUALITY)
