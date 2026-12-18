"""Generic fold-local estimator runner for later classifier comparisons.

This interface is not invoked by the baseline CLI. LogisticRegression,
LinearSVC, or any custom estimator implementing fit/predict can be supplied
through ``estimator_factory(target_name)``. Every fold creates and fits a new
feature pipeline on training feedback only.
"""
from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from preprocessing.features import make_feature_pipeline
from .metrics import classification_metrics
from .splits import build_temporal_splits


TARGETS = ["issue_type_id", "severity", "actionable"]


def run_estimator_validation(data: pd.DataFrame,
                             estimator_factory: Callable[[str], object],
                             feature_pipeline_factory: Callable[[], object] = make_feature_pipeline,
                             duplicate_purged: bool = False,
                             fold_specs: list[dict] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fit target estimators per fold and return fold summaries and OOF rows.

    ``data`` must be the joined labeled feedback table and include the three
    truth columns. For every fold, feature vocabulary/encoder/scaler objects
    are fresh. They are fit only on train rows and used with transform on
    validation rows. Estimator fitting likewise sees train labels only.
    """
    splits = build_temporal_splits(data, duplicate_purged=duplicate_purged, fold_specs=fold_specs)
    summaries, oof = [], []
    for fold in splits:
        feature_pipeline = feature_pipeline_factory()
        X_train = feature_pipeline.fit_transform(fold.train)
        X_valid = feature_pipeline.transform(fold.validation)
        pred = fold.validation[["feedback_id", "week_index", "created_at", "issue_type_id", "severity", "actionable"]].copy()
        pred = pred.rename(columns={"issue_type_id":"issue_type_id_true", "severity":"severity_true", "actionable":"actionable_true"})
        for target in TARGETS:
            estimator = estimator_factory(target)
            y_train = fold.train[target].astype(int) if target == "actionable" else fold.train[target].astype(str)
            estimator.fit(X_train, y_train)
            prediction = estimator.predict(X_valid)
            pred[{"issue_type_id":"issue_type_id_pred", "severity":"severity_pred", "actionable":"actionable_pred"}[target]] = prediction
        metrics = classification_metrics(
            pred.issue_type_id_true, pred.issue_type_id_pred,
            pred.severity_true, pred.severity_pred,
            pred.actionable_true, pred.actionable_pred,
        )
        summaries.append({"fold_id":fold.fold_id, **metrics,
                          "train_records":len(fold.train), "validation_records":len(fold.validation),
                          "purged_train_records":fold.purged_train_records})
        pred.insert(0, "fold_id", fold.fold_id)
        oof.append(pred)
    oof_frame = pd.concat(oof, ignore_index=True)
    return pd.DataFrame(summaries), oof_frame
