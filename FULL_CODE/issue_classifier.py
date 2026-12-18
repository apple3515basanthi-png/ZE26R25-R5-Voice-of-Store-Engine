"""Reusable CPU issue-type classifier with explicit confidence semantics."""
from __future__ import annotations

from collections import Counter
from time import perf_counter

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC

from preprocessing.features import make_feature_pipeline
from preprocessing.text import normalize_text


VALID_ISSUE_TYPES = {f"IT{i:02d}" for i in range(1, 31)} | {"NI01", "NI02", "NI03"}


def build_exact_text_lookup(texts, labels, min_count: int = 2) -> dict[str, tuple[str, int]]:
    """Map only repeated, nonempty, unanimous normalized training texts."""
    groups: dict[str, Counter] = {}
    for text, label in zip(texts, labels):
        key = normalize_text(text)
        if not key:
            continue
        groups.setdefault(key, Counter())[str(label)] += 1
    return {
        key: (counts.most_common(1)[0][0], sum(counts.values()))
        for key, counts in groups.items()
        if sum(counts.values()) >= min_count and len(counts) == 1
    }


def apply_exact_text_lookup(predictions, texts, lookup: dict[str, tuple[str, int]]):
    """Apply unanimous exact lookup overrides; return labels and hit metadata."""
    result = np.asarray(predictions, dtype=object).copy()
    hits: list[tuple[str, int] | None] = []
    for i, text in enumerate(texts):
        found = lookup.get(normalize_text(text))
        if found is not None:
            result[i] = found[0]
        hits.append(found)
    return result, hits


class IssueTypeClassifier:
    """Scikit-learn-style fit/predict interface for the 33 issue categories.

    ``predict_confidence`` distinguishes Logistic Regression's uncalibrated
    predict_proba values from LinearSVC decision margins. Neither is calibrated
    unless a separate calibration procedure has been fitted and validated.
    """

    def __init__(self, feature_set: str = "word_char_context", model_type: str = "logistic_regression",
                 C: float = 1.0, class_weight: str | None = None, random_state: int = 42,
                 max_iter: int = 1500, enable_exact_lookup: bool = False,
                 lookup_min_count: int = 2):
        if model_type not in {"logistic_regression", "linear_svm"}:
            raise ValueError("model_type must be 'logistic_regression' or 'linear_svm'")
        if class_weight not in {None, "balanced"}:
            raise ValueError("class_weight must be None or 'balanced'")
        self.feature_set = feature_set
        self.model_type = model_type
        self.C = float(C)
        self.class_weight = class_weight
        self.random_state = int(random_state)
        self.max_iter = int(max_iter)
        self.enable_exact_lookup = bool(enable_exact_lookup)
        self.lookup_min_count = int(lookup_min_count)

    def _new_estimator(self):
        if self.model_type == "logistic_regression":
            # Scikit-learn 1.10 renamed inverse regularization C to alpha=1/C.
            return LogisticRegression(alpha=1.0/self.C, class_weight=self.class_weight,
                                     max_iter=self.max_iter, random_state=self.random_state,
                                     solver="lbfgs")
        return LinearSVC(C=self.C, class_weight=self.class_weight,
                         max_iter=max(5000, self.max_iter), random_state=self.random_state,
                         dual="auto")

    @staticmethod
    def _validate_frame(frame):
        if not isinstance(frame, pd.DataFrame) or "text" not in frame.columns:
            raise ValueError("feedback must be a DataFrame containing the original 'text' column")
        return frame

    def fit(self, feedback: pd.DataFrame, y=None):
        feedback = self._validate_frame(feedback)
        if y is None:
            if "issue_type_id" not in feedback:
                raise ValueError("Pass y or include issue_type_id in feedback")
            y = feedback.issue_type_id
        y_values = np.asarray(y)
        if len(y_values) != len(feedback):
            raise ValueError("y must contain one nonempty issue label per feedback row")
        y = pd.Series(y_values, index=feedback.index).astype(str).str.upper().str.strip()
        if y.eq("").any():
            raise ValueError("y must contain one nonempty issue label per feedback row")
        invalid = sorted(set(y) - VALID_ISSUE_TYPES)
        if invalid:
            raise ValueError(f"invalid issue_type_id value(s): {invalid[:5]}")
        started = perf_counter()
        self.feature_pipeline_ = make_feature_pipeline(feature_set=self.feature_set)
        X = self.feature_pipeline_.fit_transform(feedback)
        self.estimator_ = self._new_estimator()
        self.estimator_.fit(X, y)
        self.classes_ = np.asarray(self.estimator_.classes_, dtype=str)
        self.exact_text_lookup_ = build_exact_text_lookup(feedback.text.tolist(), y.tolist(), self.lookup_min_count) if self.enable_exact_lookup else {}
        self.fit_seconds_ = perf_counter() - started
        self.n_features_in_ = X.shape[1]
        self.is_fitted_ = True
        return self

    def _require_fitted(self):
        if not getattr(self, "is_fitted_", False):
            raise RuntimeError("Call fit before prediction")

    def _base_predict(self, feedback: pd.DataFrame):
        self._require_fitted()
        feedback = self._validate_frame(feedback)
        X = self.feature_pipeline_.transform(feedback)
        return X, self.estimator_.predict(X)

    def predict(self, feedback: pd.DataFrame) -> np.ndarray:
        _, base = self._base_predict(feedback)
        if self.enable_exact_lookup and self.exact_text_lookup_:
            result, _ = apply_exact_text_lookup(base, feedback.text.tolist(), self.exact_text_lookup_)
        else:
            result = np.asarray(base, dtype=object)
        return result.astype(str)

    def predict_confidence(self, feedback: pd.DataFrame) -> pd.DataFrame:
        """Return label and explicitly typed, non-calibrated confidence detail."""
        X, base_predictions = self._base_predict(feedback)
        if hasattr(self.estimator_, "predict_proba"):
            matrix = self.estimator_.predict_proba(X)
            confidence_type = "uncalibrated_probability"
            class_score_rows = [{str(c): float(v) for c, v in zip(self.classes_, row)} for row in matrix]
            values = matrix.max(axis=1)
        else:
            margins = np.asarray(self.estimator_.decision_function(X))
            if margins.ndim == 1:
                margins = np.column_stack([-margins, margins])
            class_score_rows = [{str(c): float(v) for c, v in zip(self.classes_, row)} for row in margins]
            ordered = np.sort(margins, axis=1)
            values = ordered[:, -1] - ordered[:, -2] if margins.shape[1] > 1 else ordered[:, -1]
            confidence_type = "decision_margin_gap"
        predictions = np.asarray(base_predictions, dtype=object)
        sources = np.repeat("model", len(feedback)).astype(object)
        confidence_types = np.repeat(confidence_type, len(feedback)).astype(object)
        values = np.asarray(values, dtype=float)
        if self.enable_exact_lookup and self.exact_text_lookup_:
            predictions, hits = apply_exact_text_lookup(predictions, feedback.text.tolist(), self.exact_text_lookup_)
            for i, hit in enumerate(hits):
                if hit is not None:
                    sources[i] = "exact_text_lookup"
                    confidence_types[i] = "lookup_support_count"
                    values[i] = float(hit[1])
                    class_score_rows[i] = {hit[0]: float(hit[1])}
        return pd.DataFrame({
            "issue_type_id": predictions.astype(str),
            "confidence_type": confidence_types,
            "confidence_value": values,
            "is_calibrated": False,
            "prediction_source": sources,
            "class_scores": class_score_rows,
        }, index=feedback.index)
