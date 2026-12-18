"""Synthetic tests for temporal splitting, metrics and fold-local fitting."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from validation.metrics import classification_metrics, issue_macro_f1, severity_weighted_f1
from validation.runner import run_estimator_validation
from validation.splits import (
    FOLD_SPECS,
    TemporalLeakageError,
    build_temporal_splits,
    purge_duplicate_overlap,
)
from classification.experiments import build_feature_cache


def temporal_frame(weeks=13):
    start = pd.Timestamp("2026-03-30")
    rows = []
    for week in range(1, weeks + 1):
        for j in range(2):
            rows.append({
                "feedback_id":f"W{week}-R{j}",
                "week_index":week,
                "created_at":start + pd.Timedelta(weeks=week-1, days=j),
                "normalized_duplicate_group":f"G-{week}-{j}",
                "text":f"week {week} comment {j}",
                "channel":"in_app", "rating":"", "issue_type_id":"IT01" if j==0 else "IT02",
                "severity":"low" if j==0 else "high", "actionable":str(j),
            })
    return pd.DataFrame(rows)


class SplitTests(unittest.TestCase):
    def test_expanding_folds_have_required_counts_and_strict_date_order(self):
        frame = temporal_frame()
        folds = build_temporal_splits(frame)
        self.assertEqual(len(folds), 4)
        self.assertEqual([(len(x.train), len(x.validation)) for x in folds], [(12,4),(16,4),(20,2),(22,4)])
        for fold in folds:
            self.assertLess(pd.to_datetime(fold.train.created_at).max(), pd.to_datetime(fold.validation.created_at).min())
        self.assertEqual([x.fold_id for x in folds], [s["fold_id"] for s in FOLD_SPECS])

    def test_bad_timestamp_order_raises_leakage_error(self):
        frame = temporal_frame(3)
        frame.loc[frame.week_index.eq(1), "created_at"] = pd.Timestamp("2026-05-01")
        with self.assertRaises(TemporalLeakageError):
            build_temporal_splits(frame, fold_specs=[{"fold_id":"bad", "train_end_week":1, "valid_start_week":2, "valid_end_week":3}])

    def test_duplicate_purge_removes_only_overlapping_training_groups(self):
        train = pd.DataFrame({"feedback_id":["a","b","c"], "normalized_duplicate_group":["X","Y","Z"]})
        valid = pd.DataFrame({"feedback_id":["d","e"], "normalized_duplicate_group":["X","Q"]})
        kept, count = purge_duplicate_overlap(train, valid)
        self.assertEqual(count, 1)
        self.assertEqual(set(kept.feedback_id), {"b","c"})

    def test_duplicate_purged_fold_has_no_shared_text_groups(self):
        frame = temporal_frame(4)
        frame.loc[frame.feedback_id.eq("W2-R0"), "normalized_duplicate_group"] = "OVERLAP"
        frame.loc[frame.feedback_id.eq("W3-R0"), "normalized_duplicate_group"] = "OVERLAP"
        fold = build_temporal_splits(frame, duplicate_purged=True,
                fold_specs=[{"fold_id":"one", "train_end_week":2, "valid_start_week":3, "valid_end_week":4}])[0]
        self.assertEqual(fold.purged_train_records, 1)
        self.assertFalse(set(fold.train.normalized_duplicate_group) & set(fold.validation.normalized_duplicate_group))


class MetricTests(unittest.TestCase):
    def test_metrics_match_official_weights_and_precision_definitions(self):
        result = classification_metrics(
            ["A","A","B","B"], ["A","B","B","B"],
            ["low","low","high","critical"], ["low","high","high","low"],
            [1,0,1,1], [1,1,1,0],
        )
        self.assertAlmostEqual(result["issue_type_macro_f1"], (2/3 + 4/5)/2)
        self.assertAlmostEqual(result["severity_weighted_f1"], 5/12)
        self.assertAlmostEqual(result["actionable_f1"], 2/3)
        self.assertAlmostEqual(result["classification_score"], 0.5*((2/3+4/5)/2)+0.25*(5/12)+0.25*(2/3))
        self.assertAlmostEqual(result["actionable_precision"], 2/3)
        self.assertAlmostEqual(result["high_critical_actionable_precision"], 0.5)
        self.assertAlmostEqual(result["high_critical_severity_recall"], 0.5)

    def test_absent_classes_and_zero_division_are_explicit(self):
        self.assertAlmostEqual(issue_macro_f1(["A","A"], ["A","UNSEEN"]), 2/3)
        self.assertEqual(severity_weighted_f1([], []), 0.0)
        result = classification_metrics(["A"], ["B"], ["low"], ["low"], [0], [0])
        self.assertEqual(result["issue_type_macro_f1"], 0.0)
        self.assertEqual(result["actionable_f1"], 0.0)
        self.assertEqual(result["actionable_precision"], 0.0)
        self.assertEqual(result["high_critical_actionable_precision"], 0.0)
        self.assertEqual(result["high_critical_severity_recall"], 0.0)


class _SpyFeaturePipeline:
    def __init__(self):
        self.fit_ids = []
        self.transform_ids = []

    def fit_transform(self, frame):
        self.fit_ids = frame.feedback_id.tolist()
        return np.ones((len(frame), 1), dtype=float)

    def transform(self, frame):
        self.transform_ids = frame.feedback_id.tolist()
        return np.ones((len(frame), 1), dtype=float)


class _SyntheticEstimator:
    """Test double only; not an RT-05 classifier."""
    def fit(self, matrix, target):
        self.value = pd.Series(target).mode().iloc[0]
        return self

    def predict(self, matrix):
        return np.repeat(self.value, matrix.shape[0])


class LeakagePreventionTests(unittest.TestCase):
    def test_runner_fits_feature_pipeline_on_train_only_and_transforms_valid_only(self):
        frame = temporal_frame(3)
        spies = []
        def feature_factory():
            spy = _SpyFeaturePipeline()
            spies.append(spy)
            return spy
        summaries, oof = run_estimator_validation(
            frame, estimator_factory=lambda target: _SyntheticEstimator(),
            feature_pipeline_factory=feature_factory,
            fold_specs=[{"fold_id":"one", "train_end_week":2, "valid_start_week":3, "valid_end_week":3}],
        )
        self.assertEqual(len(spies), 1)
        self.assertEqual(set(spies[0].fit_ids), set(frame.loc[frame.week_index.le(2),"feedback_id"]))
        self.assertEqual(set(spies[0].transform_ids), set(frame.loc[frame.week_index.eq(3),"feedback_id"]))
        self.assertFalse(set(spies[0].fit_ids) & set(spies[0].transform_ids))
        self.assertEqual(len(oof), 2)
        self.assertEqual(summaries.iloc[0].validation_records, 2)

    def test_superset_feature_cache_slices_are_fold_local_and_shape_aligned(self):
        frame=temporal_frame(2)
        cache=build_feature_cache(frame,[{"fold_id":"one","train_end_week":1,"valid_start_week":2,"valid_end_week":2}])
        word=cache[("temporal","one","word")]
        char=cache[("temporal","one","char")]
        combined=cache[("temporal","one","word_char")]
        contextual=cache[("temporal","one","word_char_context")]
        self.assertEqual(word["X_train"].shape[0],2)
        self.assertEqual(word["X_valid"].shape[0],2)
        self.assertEqual(combined["X_train"].shape[1],word["X_train"].shape[1]+char["X_train"].shape[1])
        self.assertGreater(contextual["X_train"].shape[1],combined["X_train"].shape[1])
        self.assertEqual(word["train_ids"],frame.loc[frame.week_index.eq(1),"feedback_id"].tolist())
        self.assertEqual(word["validation_ids"],frame.loc[frame.week_index.eq(2),"feedback_id"].tolist())


if __name__ == "__main__":
    unittest.main()
