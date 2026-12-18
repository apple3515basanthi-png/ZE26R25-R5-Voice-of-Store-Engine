from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.foundation import (add_historical_baselines, aggregate_weekly_as_of,
                                  add_causal_locality_inference,
                                  filter_as_of_week, official_evidence_store_match,
                                  week_start_for_dates)


def fixtures():
    feedback = pd.DataFrame([
        {"feedback_id":"F1", "created_at":"2026-01-05 09:00:00", "store_id":"S1", "text":"bad apples", "channel":"online_review", "rating":"1"},
        {"feedback_id":"F2", "created_at":"2026-01-05 10:00:00", "store_id":"S1", "text":" BAD   APPLES ", "channel":"in_app", "rating":"2"},
        {"feedback_id":"F3", "created_at":"2026-01-11 23:59:59", "store_id":"", "text":"Alpha stock issue", "channel":"call_centre_ticket", "rating":""},
        {"feedback_id":"F4", "created_at":"2026-01-12 00:00:00", "store_id":"S1", "text":"future feedback", "channel":"in_app", "rating":"1"},
        {"feedback_id":"F5", "created_at":"2026-01-06 09:00:00", "store_id":"", "text":"no locality mentioned", "channel":"in_app", "rating":""},
    ])
    predictions = pd.DataFrame([
        {"feedback_id":"F1", "issue_type_id":"IT15", "severity":"high", "actionable":1},
        {"feedback_id":"F2", "issue_type_id":"IT15", "severity":"high", "actionable":1},
        {"feedback_id":"F3", "issue_type_id":"IT14", "severity":"low", "actionable":1},
        {"feedback_id":"F4", "issue_type_id":"IT01", "severity":"low", "actionable":1},
        {"feedback_id":"F5", "issue_type_id":"NI02", "severity":"low", "actionable":0},
    ])
    calendar = pd.DataFrame({"week_index":[1,2,3], "week_start":["2026-01-05","2026-01-12","2026-01-19"],
                             "week_end":["2026-01-11","2026-01-18","2026-01-25"]})
    stores = pd.DataFrame({"store_id":["S1","S2"], "store_name":["Saffron Market Alpha","Saffron Express Beta"],
                           "region":["North","South"]})
    taxonomy = pd.DataFrame({"issue_type_id":["IT01","IT14","IT15","NI02"]})
    return feedback, predictions, calendar, stores, taxonomy


class DetectionFoundationTests(unittest.TestCase):
    def setUp(self):
        self.feedback, self.predictions, self.calendar, self.stores, self.taxonomy = fixtures()

    def test_future_feedback_excluded_and_week_boundaries(self):
        filtered = filter_as_of_week(self.feedback, "2026-01-05")
        self.assertEqual(set(filtered.feedback_id), {"F1","F2","F3","F5"})
        starts = week_start_for_dates(pd.Series(["2026-01-11 23:59:59","2026-01-12 00:00:00"]))
        self.assertEqual(starts.dt.strftime("%Y-%m-%d").tolist(), ["2026-01-05","2026-01-12"])
        weekly, _ = aggregate_weekly_as_of(self.feedback, self.predictions, self.calendar,
                                            self.stores, self.taxonomy, "2026-01-05")
        changed_future = self.feedback.copy()
        changed_future.loc[changed_future.feedback_id.eq("F4"), "text"] = "a future record with a new issue"
        changed_pred = self.predictions.copy()
        changed_pred.loc[changed_pred.feedback_id.eq("F4"), "issue_type_id"] = "NI02"
        weekly2, _ = aggregate_weekly_as_of(changed_future, changed_pred, self.calendar,
                                             self.stores, self.taxonomy, "2026-01-05")
        pd.testing.assert_frame_equal(weekly, weekly2)

    def test_duplicate_handling_keeps_raw_volume_and_deduplicates_statistics(self):
        weekly, quality = aggregate_weekly_as_of(self.feedback, self.predictions, self.calendar,
                                                  self.stores, self.taxonomy, "2026-01-05")
        row = weekly[(weekly.store_id.eq("S1")) & weekly.issue_type_id.eq("IT15") & weekly.week_start.eq(pd.Timestamp("2026-01-05"))].iloc[0]
        self.assertEqual(row.raw_issue_feedback_count, 2)
        self.assertEqual(row.issue_feedback_count, 1)
        self.assertEqual(row.unique_normalized_feedback_count, 1)
        self.assertEqual(row.supporting_feedback_ids, "F1")
        self.assertEqual(quality["duplicate_rows_collapsed_for_issue_statistics"], 1)

    def test_duplicate_group_is_not_counted_under_two_predicted_categories(self):
        predictions = self.predictions.copy()
        predictions.loc[predictions.feedback_id.eq("F2"), "issue_type_id"] = "IT14"
        weekly, _ = aggregate_weekly_as_of(self.feedback, predictions, self.calendar,
                                            self.stores, self.taxonomy, "2026-01-05")
        it15 = weekly[(weekly.store_id.eq("S1")) & weekly.issue_type_id.eq("IT15") & weekly.week_start.eq(pd.Timestamp("2026-01-05"))].iloc[0]
        it14 = weekly[(weekly.store_id.eq("S1")) & weekly.issue_type_id.eq("IT14") & weekly.week_start.eq(pd.Timestamp("2026-01-05"))].iloc[0]
        self.assertEqual(it15.issue_feedback_count, 1)
        self.assertEqual(it15.raw_issue_feedback_count, 1)
        self.assertEqual(it14.issue_feedback_count, 1)
        self.assertEqual(it14.raw_issue_feedback_count, 2)
        self.assertEqual(it14.supporting_feedback_ids, "F3")

    def test_missing_store_inference_and_evidence_provenance(self):
        weekly, quality = aggregate_weekly_as_of(self.feedback, self.predictions, self.calendar,
                                                  self.stores, self.taxonomy, "2026-01-05")
        self.assertEqual(quality["exact_locality_inferred"], 1)
        self.assertEqual(quality["feedback_rows_without_resolved_store"], 1)
        missing_row = self.feedback.loc[self.feedback.feedback_id.eq("F3")].iloc[0]
        self.assertEqual(official_evidence_store_match(missing_row, "S1", self.stores),
                         (True, "missing_store_id_locality_match"))
        no_match = self.feedback.loc[self.feedback.feedback_id.eq("F5")].iloc[0]
        self.assertFalse(official_evidence_store_match(no_match, "S1", self.stores)[0])
        row = weekly[(weekly.store_id.eq("S1")) & weekly.issue_type_id.eq("IT14")].iloc[0]
        self.assertEqual(row.supporting_feedback_ids, "F3")

    def test_future_store_metadata_does_not_resolve_earlier_text(self):
        records = pd.DataFrame({"feedback_id":["A","B"],
            "created_at":["2026-01-05 12:00:00","2026-01-19 12:00:00"],
            "store_id":["", ""], "text":["Delta store issue", "Delta store issue"]})
        stores = pd.DataFrame({"store_id":["S3"], "store_name":["Saffron Market Delta"],
                               "opened_date":["2026-01-19"], "region":["West"]})
        resolved = add_causal_locality_inference(records, stores)
        self.assertTrue(pd.isna(resolved.loc[0,"store_id_inferred"]))
        self.assertEqual(resolved.loc[0,"store_id_provenance"], "no_locality_match")
        self.assertEqual(resolved.loc[1,"store_id_inferred"], "S3")

    def test_zero_volume_sparse_store_and_prior_only_baseline(self):
        weekly, _ = aggregate_weekly_as_of(self.feedback, self.predictions, self.calendar,
                                            self.stores, self.taxonomy)
        zero = weekly[(weekly.store_id.eq("S2")) & weekly.issue_type_id.eq("IT01")].iloc[0]
        self.assertEqual(zero.total_store_feedback_volume, 0)
        self.assertEqual(zero.complaint_rate, 0.0)
        hist = pd.DataFrame({"store_id":["S1"]*3, "issue_type_id":["IT01"]*3,
                             "week_start":pd.to_datetime(["2026-01-05","2026-01-12","2026-01-19"]),
                             "issue_feedback_count":[2,0,5], "actionable_issue_count":[1,0,3],
                             "high_severity_count":[1,0,2], "critical_severity_count":[0,0,1],
                             "complaint_rate":[.5,0,.7]})
        baseline = add_historical_baselines(hist, window_weeks=2)
        self.assertTrue(pd.isna(baseline.loc[0,"prior_issue_feedback_count_mean_2w"]))
        self.assertEqual(baseline.loc[1,"prior_issue_feedback_count_mean_2w"], 2.0)
        self.assertEqual(baseline.loc[2,"prior_issue_feedback_count_mean_2w"], 1.0)
        self.assertEqual(baseline.loc[2,"prior_issue_feedback_count_std_2w"], 1.0)

    def test_future_week_counts_cannot_change_prior_baselines(self):
        frame = pd.DataFrame({"store_id":["S1"]*3, "issue_type_id":["IT01"]*3,
            "week_start":pd.to_datetime(["2026-01-05","2026-01-12","2026-01-19"]),
            "issue_feedback_count":[2,4,6], "actionable_issue_count":[1,2,3],
            "high_severity_count":[0,1,1], "critical_severity_count":[0,0,1],
            "complaint_rate":[.2,.4,.6]})
        original = add_historical_baselines(frame, window_weeks=2)
        altered = frame.copy()
        altered.loc[2,"issue_feedback_count"] = 999
        altered.loc[2,"actionable_issue_count"] = 999
        later = add_historical_baselines(altered, window_weeks=2)
        cols = ["prior_issue_feedback_count_mean_2w", "prior_issue_feedback_count_std_2w"]
        pd.testing.assert_frame_equal(original.loc[:1,cols], later.loc[:1,cols])


if __name__ == "__main__":
    unittest.main()
