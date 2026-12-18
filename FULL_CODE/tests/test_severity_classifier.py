"""Severity classifier, policy-floor, and causal cross-fit tests."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from classification.severity_experiments import chronological_issue_crossfit
from severity_classifier import (NO_ISSUE_HISTORY, SeverityClassifier,
                                 count_policy_floor_violations, enforce_policy_floors,
                                 severity_metrics)


class SeverityClassifierTests(unittest.TestCase):
    def test_fit_predict_unseen_text_and_decision_confidence(self):
        texts, labels, issues = [], [], []
        for sev, cue, issue in [("low", "small delay", "IT01"),
                                ("medium", "money held", "IT27"),
                                ("high", "unsafe wiring", "IT08"),
                                ("critical", "hospital injury", "IT08")]:
            for i in range(4):
                texts.append(f"{cue} report {i} store customer details")
                labels.append(sev); issues.append(issue)
        frame = pd.DataFrame({"text": texts, "channel": "in_app", "rating": 2})
        model = SeverityClassifier(class_weight="balanced", use_issue_features=True).fit(frame, labels, issues)
        predictions = model.predict(frame.iloc[:2].assign(text="unseen novel query xyz"), ["IT01", NO_ISSUE_HISTORY])
        self.assertTrue(set(predictions).issubset({"low", "medium", "high", "critical"}))
        confidence = model.predict_confidence(frame.iloc[:2], issues[:2])
        self.assertTrue(confidence.confidence_type.eq("decision_margin_gap").all())
        self.assertFalse(confidence.is_calibrated.any())

    def test_official_floor_enforcement_uses_only_taxonomy_and_it27_rule(self):
        taxonomy = pd.DataFrame({"issue_type_id": ["IT01", "IT08", "IT27", "NI01"],
                                 "policy_severity_floor": ["low", "high", "low", "low"]})
        before = ["low", "medium", "low", "critical"]
        issues = ["IT01", "IT08", "IT27", "NI01"]
        after = enforce_policy_floors(before, issues, taxonomy)
        self.assertEqual(after.tolist(), ["low", "high", "medium", "critical"])
        self.assertEqual(count_policy_floor_violations(before, issues, taxonomy), 2)
        self.assertEqual(count_policy_floor_violations(after, issues, taxonomy), 0)

    def test_floor_promotion_does_not_truncate_numpy_string_values(self):
        taxonomy = pd.DataFrame({"issue_type_id": ["IT08"], "policy_severity_floor": ["high"]})
        promoted = enforce_policy_floors(["low"], ["IT08"], taxonomy)
        self.assertEqual(promoted.tolist(), ["high"])

    def test_metrics_report_severe_recall_critical_support_and_undercalls(self):
        metrics, classes, _ = severity_metrics(["low", "high", "critical", "critical"],
                                               ["high", "medium", "high", "critical"])
        self.assertEqual(metrics["critical_support"], 2)
        self.assertEqual(metrics["critical_recall"], 0.5)
        self.assertEqual(metrics["high_critical_recall"], 2 / 3)
        self.assertEqual(metrics["severe_underclassification_count"], 2)
        self.assertEqual(set(classes.severity), {"low", "medium", "high", "critical"})


class FakeIssuePredictor:
    fits = []

    def __init__(self, **kwargs):
        self.train_ids = []

    def fit(self, frame, y):
        self.train_ids = frame.feedback_id.astype(str).tolist()
        self.max_week = int(frame.week_index.max())
        self.fits.append((self.train_ids[:], self.max_week))
        self.label = str(pd.Series(y).mode().iloc[0])
        return self

    def predict(self, frame):
        if int(frame.week_index.min()) <= self.max_week:
            raise AssertionError("inner model predicted a nonfuture week")
        return [self.label] * len(frame)


class InnerCrossfitTests(unittest.TestCase):
    def setUp(self):
        FakeIssuePredictor.fits = []

    def _frame(self):
        rows = []
        for week in range(1, 6):
            rows.append({"feedback_id": f"id-{week}", "week_index": week,
                         "created_at": pd.Timestamp("2026-01-05") + pd.Timedelta(days=7 * (week - 1)),
                         "text": f"text {week}", "issue_type_id": "IT01" if week % 2 else "IT02",
                         "normalized_duplicate_group": "same-past" if week in (1, 4) else f"g{week}"})
        return pd.DataFrame(rows)

    def test_initial_rows_get_explicit_fallback_and_predictions_are_causal(self):
        result = chronological_issue_crossfit(self._frame(), False, classifier_factory=FakeIssuePredictor)
        self.assertEqual(result.loc[result.week_index.le(3), "predicted_issue_type_id"].tolist(), [NO_ISSUE_HISTORY] * 3)
        self.assertEqual(len(FakeIssuePredictor.fits), 2)
        self.assertEqual([fit[1] for fit in FakeIssuePredictor.fits], [3, 4])
        self.assertTrue(result.loc[result.week_index.ge(4), "issue_prediction_source"].eq("inner_temporal_model").all())

    def test_duplicate_purged_inner_fit_excludes_target_text_groups(self):
        result = chronological_issue_crossfit(self._frame(), True, min_prior_weeks=2,
                                              classifier_factory=FakeIssuePredictor)
        week4_fit_ids = FakeIssuePredictor.fits[1][0]
        self.assertNotIn("id-1", week4_fit_ids)  # week 4's matching prior text was purged
        self.assertEqual(result.loc[result.week_index.eq(4), "inner_purged_records"].iloc[0], 1)


if __name__ == "__main__":
    unittest.main()
