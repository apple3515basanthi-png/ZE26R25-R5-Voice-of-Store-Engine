"""Optional inference wrapper for a small critical-class SVM margin shift."""
from __future__ import annotations

import numpy as np
import pandas as pd

from severity_classifier import SeverityClassifier, enforce_policy_floors


class CriticalMarginSeverity:
    """Wrap a fitted text-only SeverityClassifier without changing its checkpoint.

    The delta is added to LinearSVC's critical one-vs-rest decision score before
    argmax. It is a decision-score adjustment, not a probability threshold.
    Policy floors are then applied using caller-supplied predicted issue types.
    """
    def __init__(self, base_model: SeverityClassifier, critical_margin_delta: float = 0.10):
        if not isinstance(base_model, SeverityClassifier) or not getattr(base_model, "is_fitted_", False):
            raise ValueError("base_model must be a fitted SeverityClassifier")
        if base_model.use_issue_features:
            raise ValueError("critical margin wrapper expects the selected text-only severity model")
        if critical_margin_delta < 0:
            raise ValueError("critical_margin_delta must be nonnegative")
        if "critical" not in set(base_model.classes_.astype(str)):
            raise ValueError("base model has no critical class")
        self.base_model = base_model
        self.critical_margin_delta = float(critical_margin_delta)
        self.classes_ = np.asarray(base_model.classes_, dtype=str)

    def predict_raw(self, feedback: pd.DataFrame) -> np.ndarray:
        X = self.base_model.feature_pipeline_.transform(feedback)
        scores = np.asarray(self.base_model.estimator_.decision_function(X), dtype=float)
        if scores.ndim == 1:
            raise ValueError("expected multiclass one-vs-rest decision scores")
        critical_index = int(np.flatnonzero(self.classes_ == "critical")[0])
        scores[:, critical_index] += self.critical_margin_delta
        return self.classes_[np.argmax(scores, axis=1)].astype(str)

    def predict(self, feedback: pd.DataFrame, predicted_issue_type,
                taxonomy: pd.DataFrame, enforce_floors: bool = True) -> np.ndarray:
        raw = self.predict_raw(feedback)
        if enforce_floors:
            return enforce_policy_floors(raw, predicted_issue_type, taxonomy)
        return raw
