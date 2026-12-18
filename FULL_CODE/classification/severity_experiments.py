"""Nested causal issue features and severity experiment metric helpers."""
from __future__ import annotations

import numpy as np
import pandas as pd

from issue_classifier import IssueTypeClassifier
from severity_classifier import NO_ISSUE_HISTORY
from validation.splits import purge_duplicate_overlap


def chronological_issue_crossfit(outer_train: pd.DataFrame, duplicate_purged: bool,
                                  min_prior_weeks: int = 3,
                                  classifier_factory=IssueTypeClassifier) -> pd.DataFrame:
    """Predict issue labels for outer-training rows using only earlier rows.

    Initial rows without at least ``min_prior_weeks`` of history get the
    explicit NO_ISSUE_HISTORY sentinel. Duplicate-purged mode also purges
    earlier training text that exactly matches the inner target week's text.
    """
    required = {"feedback_id", "week_index", "created_at", "text", "issue_type_id",
                "normalized_duplicate_group"}
    if required - set(outer_train.columns):
        raise ValueError(f"outer train missing {sorted(required-set(outer_train.columns))}")
    rows = []
    first_week = int(outer_train.week_index.min())
    for week in sorted(outer_train.week_index.astype(int).unique()):
        target = outer_train[outer_train.week_index.astype(int).eq(int(week))].copy()
        past = outer_train[outer_train.week_index.astype(int).lt(int(week))].copy()
        if duplicate_purged:
            past, purged_count = purge_duplicate_overlap(past, target)
        else:
            purged_count = 0
        sufficient = (int(week) - first_week >= min_prior_weeks and
                      past.week_index.nunique() >= min_prior_weeks and
                      past.issue_type_id.nunique() >= 2)
        if sufficient:
            if not pd.to_datetime(past.created_at).max() < pd.to_datetime(target.created_at).min():
                raise ValueError("inner issue cross-fit is not chronological")
            model = classifier_factory(feature_set="word_char_context", model_type="linear_svm",
                                       C=1.0, class_weight="balanced", random_state=20261217,
                                       max_iter=1800, enable_exact_lookup=False)
            model.fit(past, past.issue_type_id.astype(str))
            prediction = model.predict(target)
            source = "inner_temporal_model"
            train_end = int(past.week_index.max())
        else:
            prediction = np.repeat(NO_ISSUE_HISTORY, len(target))
            source = "no_sufficient_history"
            train_end = int(past.week_index.max()) if len(past) else 0
        rows.extend({"feedback_id": str(fid), "week_index": int(week),
                     "predicted_issue_type_id": str(pred), "issue_prediction_source": source,
                     "inner_train_end_week": train_end,
                     "inner_purged_records": purged_count}
                    for fid, pred in zip(target.feedback_id, prediction))
    result = pd.DataFrame(rows)
    if len(result) != len(outer_train) or result.feedback_id.duplicated().any():
        raise RuntimeError("inner issue cross-fit failed to return one prediction per outer-train row")
    return result


def fold_runtime_row(config_id, mode, fold_id, metrics, train_records, purged_records,
                     feature_fit_seconds, model_fit_seconds, predict_seconds,
                     validation_records, issue_feature_fit_seconds=0.0):
    return {"config_id": config_id, "mode": mode, "fold_id": fold_id, **metrics,
            "train_records": int(train_records), "purged_train_records": int(purged_records),
            "validation_records": int(validation_records),
            "feature_fit_seconds": float(feature_fit_seconds),
            "issue_feature_fit_seconds": float(issue_feature_fit_seconds),
            "model_fit_seconds": float(model_fit_seconds), "predict_seconds": float(predict_seconds),
            "fit_seconds": float(feature_fit_seconds + model_fit_seconds + issue_feature_fit_seconds),
            "inference_ms_per_record": 1000.0 * float(predict_seconds) / max(1, int(validation_records))}
