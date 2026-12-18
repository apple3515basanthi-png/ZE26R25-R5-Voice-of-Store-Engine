"""Reusable offline severity classifier and taxonomy floor enforcement."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from sklearn.preprocessing import OneHotEncoder
from sklearn.svm import LinearSVC

from preprocessing.features import make_feature_pipeline


SEVERITIES = ("low", "medium", "high", "critical")
SEVERITY_ORDER = {label: i for i, label in enumerate(SEVERITIES)}
NO_ISSUE_HISTORY = "__NO_HISTORY__"


def _issue_values(values, n):
    if values is None:
        return np.repeat(NO_ISSUE_HISTORY, n).astype(object)
    arr = np.asarray(values, dtype=object)
    if len(arr) != n:
        raise ValueError("predicted issue categories must align with feedback rows")
    return np.asarray([str(x) if x is not None and not pd.isna(x) and str(x).strip() else NO_ISSUE_HISTORY
                       for x in arr], dtype=object)


def enforce_policy_floors(predicted_severity, predicted_issue_type, taxonomy: pd.DataFrame):
    """Apply only organiser-defined taxonomy floors plus README's IT27 medium floor."""
    floors = dict(zip(taxonomy.issue_type_id.astype(str), taxonomy.policy_severity_floor.astype(str).str.lower()))
    # Keep Python objects until after mutation: NumPy fixed-width string arrays
    # can silently truncate a promoted floor (for example ``low`` -> ``hig``).
    result = np.asarray(predicted_severity, dtype=object).copy()
    issues = np.asarray(predicted_issue_type, dtype=object).astype(str)
    if len(result) != len(issues):
        raise ValueError("severity and predicted issue category lengths differ")
    for i, issue in enumerate(issues):
        if issue == NO_ISSUE_HISTORY:
            continue
        if issue not in floors:
            raise ValueError(f"Unknown predicted issue category: {issue}")
        floor = floors[issue]
        if issue == "IT27" and SEVERITY_ORDER[floor] < SEVERITY_ORDER["medium"]:
            floor = "medium"
        current = str(result[i])
        if current not in SEVERITY_ORDER:
            raise ValueError(f"Unknown severity prediction: {current}")
        if SEVERITY_ORDER[current] < SEVERITY_ORDER[floor]:
            result[i] = floor
    return np.asarray([str(value) for value in result], dtype=object)


def count_policy_floor_violations(predicted_severity, predicted_issue_type, taxonomy: pd.DataFrame) -> int:
    return int(np.sum(np.asarray(predicted_severity, dtype=str) !=
                      enforce_policy_floors(predicted_severity, predicted_issue_type, taxonomy)))


def severity_metrics(y_true, y_pred):
    """Weighted/macro F1, accuracy, class metrics, severe recall/precision and undercalls."""
    yt, yp = np.asarray(y_true, dtype=str), np.asarray(y_pred, dtype=str)
    if len(yt) != len(yp):
        raise ValueError("truth and predictions must have equal length")
    rows = []
    for label in SEVERITIES:
        tp = int(np.sum((yt == label) & (yp == label)))
        fp = int(np.sum((yt != label) & (yp == label)))
        fn = int(np.sum((yt == label) & (yp != label)))
        support = tp + fn
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
        rows.append({"severity": label, "support": support, "precision": precision, "recall": recall, "f1": f1})
    classes = pd.DataFrame(rows)
    total = len(yt)
    weighted = float(sum(r["f1"] * r["support"] for r in rows) / total) if total else 0.0
    macro = float(classes.f1.mean()) if len(classes) else 0.0
    severe_true = np.isin(yt, ["high", "critical"])
    severe_pred = np.isin(yp, ["high", "critical"])
    severe_recall = float(np.sum(severe_true & severe_pred) / np.sum(severe_true)) if severe_true.any() else 0.0
    severe_precision = float(np.sum(severe_true & severe_pred) / np.sum(severe_pred)) if severe_pred.any() else 0.0
    under = ((yt == "high") & np.isin(yp, ["low", "medium"])) | ((yt == "critical") & (yp != "critical"))
    metrics = {"n_records": total, "weighted_f1": weighted, "macro_f1": macro,
               "accuracy": float(np.mean(yt == yp)) if total else 0.0,
               "high_critical_recall": severe_recall, "high_critical_precision": severe_precision,
               "critical_recall": float(classes.loc[classes.severity.eq("critical"), "recall"].iloc[0]),
               "critical_support": int(classes.loc[classes.severity.eq("critical"), "support"].iloc[0]),
               "severe_underclassification_count": int(under.sum())}
    cm = (pd.DataFrame({"severity_true": yt, "severity_pred": yp}).value_counts()
          .rename("count").reset_index())
    return metrics, classes, cm


class SeverityClassifier:
    """LinearSVC severity model; decision margins are not calibrated probabilities."""
    def __init__(self, C: float = 1.0, class_weight: str | None = None,
                 random_state: int = 20261217, use_issue_features: bool = False):
        if class_weight not in {None, "balanced"}:
            raise ValueError("class_weight must be None or 'balanced'")
        self.C = float(C)
        self.class_weight = class_weight
        self.random_state = int(random_state)
        self.use_issue_features = bool(use_issue_features)

    def fit(self, feedback: pd.DataFrame, y, predicted_issue_type=None):
        self.feature_pipeline_ = make_feature_pipeline(feature_set="word_char_context")
        X = self.feature_pipeline_.fit_transform(feedback)
        return self.fit_matrix(X, y, predicted_issue_type)

    def fit_matrix(self, X, y, predicted_issue_type=None):
        labels = np.asarray(y, dtype=str)
        invalid = sorted(set(labels) - set(SEVERITIES))
        if invalid or not len(labels) or len(labels) != X.shape[0]:
            raise ValueError(f"invalid severity labels or row count mismatch: {invalid}")
        if self.use_issue_features:
            issue = _issue_values(predicted_issue_type, len(labels)).reshape(-1, 1)
            self.issue_encoder_ = OneHotEncoder(handle_unknown="ignore", sparse_output=True, dtype=np.float32)
            X = hstack([X, self.issue_encoder_.fit_transform(issue)], format="csr")
        elif predicted_issue_type is not None:
            raise ValueError("predicted_issue_type requires use_issue_features=True")
        self.estimator_ = LinearSVC(C=self.C, class_weight=self.class_weight,
                                    random_state=self.random_state, max_iter=5000, dual="auto")
        self.estimator_.fit(X, labels)
        self.classes_ = np.asarray(self.estimator_.classes_, dtype=str)
        self.n_features_in_ = X.shape[1]
        self.is_fitted_ = True
        return self

    def _matrix(self, feedback, predicted_issue_type=None):
        if not getattr(self, "is_fitted_", False):
            raise RuntimeError("Call fit before prediction")
        X = self.feature_pipeline_.transform(feedback)
        if self.use_issue_features:
            issue = _issue_values(predicted_issue_type, len(feedback)).reshape(-1, 1)
            X = hstack([X, self.issue_encoder_.transform(issue)], format="csr")
        return X

    def predict_matrix(self, X, predicted_issue_type=None, taxonomy=None, enforce_floors=False):
        if not getattr(self, "is_fitted_", False):
            raise RuntimeError("Call fit before prediction")
        if self.use_issue_features:
            issue = _issue_values(predicted_issue_type, X.shape[0]).reshape(-1, 1)
            X = hstack([X, self.issue_encoder_.transform(issue)], format="csr")
        pred = self.estimator_.predict(X).astype(str)
        if enforce_floors:
            if taxonomy is None or predicted_issue_type is None:
                raise ValueError("taxonomy and predicted issue categories are required for floor enforcement")
            pred = enforce_policy_floors(pred, predicted_issue_type, taxonomy)
        return pred

    def predict(self, feedback, predicted_issue_type=None, taxonomy=None, enforce_floors=False):
        X = self.feature_pipeline_.transform(feedback)
        return self.predict_matrix(X, predicted_issue_type, taxonomy, enforce_floors)

    def predict_confidence(self, feedback, predicted_issue_type=None):
        X = self._matrix(feedback, predicted_issue_type)
        margins = np.asarray(self.estimator_.decision_function(X))
        if margins.ndim == 1:
            margins = np.column_stack([-margins, margins])
        ordered = np.sort(margins, axis=1)
        gaps = ordered[:, -1] - ordered[:, -2] if margins.shape[1] > 1 else ordered[:, -1]
        return pd.DataFrame({"severity": self.estimator_.predict(X).astype(str),
                             "confidence_type": "decision_margin_gap",
                             "confidence_value": gaps.astype(float), "is_calibrated": False},
                            index=feedback.index)
