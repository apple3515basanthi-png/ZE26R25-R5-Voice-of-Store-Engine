"""Reusable offline actionability classifier and taxonomy constraint."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from sklearn.preprocessing import OneHotEncoder
from sklearn.svm import LinearSVC

from preprocessing.features import make_feature_pipeline


ACTIONABLE = (0, 1)
NO_ISSUE_HISTORY = "__NO_HISTORY__"
NO_SEVERITY_HISTORY = "__NO_HISTORY__"


def _cat(values, n, fallback):
    if values is None:
        return np.repeat(fallback, n).astype(object)
    arr = np.asarray(values, dtype=object)
    if len(arr) != n:
        raise ValueError("predicted categories must align with feedback rows")
    return np.asarray([str(v) if v is not None and not pd.isna(v) and str(v).strip() else fallback
                       for v in arr], dtype=object)


def enforce_actionability_constraints(predictions, predicted_issue_type, taxonomy: pd.DataFrame):
    """Apply the sole hard rule: taxonomy non-actionable categories must be 0."""
    nonactionable = set(taxonomy.loc[pd.to_numeric(taxonomy.is_actionable_category, errors="coerce").eq(0),
                                     "issue_type_id"].astype(str))
    pred = np.asarray(predictions).astype(int).copy()
    issues = np.asarray(predicted_issue_type, dtype=object).astype(str)
    if len(pred) != len(issues):
        raise ValueError("predictions and predicted issue categories must have equal length")
    pred[np.isin(issues, list(nonactionable))] = 0
    return pred


def actionability_metrics(y_true, y_pred, predicted_severity=None, true_severity=None):
    yt, yp = np.asarray(y_true, dtype=int), np.asarray(y_pred, dtype=int)
    if len(yt) != len(yp) or not set(np.unique(yt)).issubset({0, 1}) or not set(np.unique(yp)).issubset({0, 1}):
        raise ValueError("actionability labels and predictions must be aligned binary values")
    tp = int(np.sum((yt == 1) & (yp == 1))); fp = int(np.sum((yt == 0) & (yp == 1)))
    fn = int(np.sum((yt == 1) & (yp == 0))); tn = int(np.sum((yt == 0) & (yp == 0)))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    result = {"n_records":len(yt),"positive_f1":f1,"actionable_precision":precision,
              "actionable_recall":recall,"accuracy":(tp+tn)/len(yt) if len(yt) else 0.0,
              "true_positive":tp,"false_positive":fp,"false_negative":fn,"true_negative":tn}
    if predicted_severity is not None:
        ps = np.asarray(predicted_severity, dtype=str)
        if len(ps) != len(yt): raise ValueError("predicted severity length mismatch")
        predicted_high = np.isin(ps, ["high","critical"])
        alert = (yp == 1) & predicted_high
        result["high_critical_actionable_precision"] = float(np.mean(yt[alert])) if alert.any() else 0.0
        if true_severity is not None:
            ts = np.asarray(true_severity, dtype=str)
            if len(ts) != len(yt): raise ValueError("true severity length mismatch")
            true_high_positive = (yt == 1) & np.isin(ts, ["high","critical"])
            result["high_critical_actionable_recall"] = (
                float(np.sum((yp == 1) & true_high_positive) / np.sum(true_high_positive))
                if true_high_positive.any() else 0.0)
            result["high_critical_joint_alert_recall"] = (
                float(np.sum(alert & true_high_positive) / np.sum(true_high_positive))
                if true_high_positive.any() else 0.0)
    return result, {"true_negative":tn,"false_positive":fp,"false_negative":fn,"true_positive":tp}


class ActionabilityClassifier:
    """LinearSVC interface. Confidence is a decision margin, never probability."""
    def __init__(self, C: float = 1.0, class_weight: str | None = None,
                 random_state: int = 20261217, use_stacked_features: bool = False):
        if class_weight not in {None,"balanced"}:
            raise ValueError("class_weight must be None or 'balanced'")
        self.C=float(C); self.class_weight=class_weight; self.random_state=int(random_state)
        self.use_stacked_features=bool(use_stacked_features)

    def fit(self, feedback: pd.DataFrame, y, predicted_issue_type=None, predicted_severity=None):
        self.feature_pipeline_=make_feature_pipeline(feature_set="word_char_context")
        X=self.feature_pipeline_.fit_transform(feedback)
        return self.fit_matrix(X,y,predicted_issue_type,predicted_severity)

    def fit_matrix(self,X,y,predicted_issue_type=None,predicted_severity=None):
        labels=np.asarray(y,dtype=int)
        if len(labels)!=X.shape[0] or not len(labels) or not set(np.unique(labels)).issubset({0,1}):
            raise ValueError("y must contain one binary actionable label per row")
        if self.use_stacked_features:
            if predicted_issue_type is None or predicted_severity is None:
                raise ValueError("stacked model requires predicted issue and severity categories")
            issues=_cat(predicted_issue_type,len(labels),NO_ISSUE_HISTORY).reshape(-1,1)
            severities=_cat(predicted_severity,len(labels),NO_SEVERITY_HISTORY).reshape(-1,1)
            self.issue_encoder_=OneHotEncoder(handle_unknown="ignore",sparse_output=True,dtype=np.float32)
            self.severity_encoder_=OneHotEncoder(handle_unknown="ignore",sparse_output=True,dtype=np.float32)
            X=hstack([X,self.issue_encoder_.fit_transform(issues),self.severity_encoder_.fit_transform(severities)],format="csr")
        elif predicted_issue_type is not None or predicted_severity is not None:
            raise ValueError("predicted issue/severity features require use_stacked_features=True")
        self.estimator_=LinearSVC(C=self.C,class_weight=self.class_weight,random_state=self.random_state,
                                  max_iter=5000,dual="auto")
        self.estimator_.fit(X,labels)
        self.classes_=np.asarray(self.estimator_.classes_,dtype=int)
        self.n_features_in_=X.shape[1]; self.is_fitted_=True
        return self

    def predict_matrix(self,X,predicted_issue_type=None,predicted_severity=None):
        if not getattr(self,"is_fitted_",False): raise RuntimeError("Call fit before prediction")
        if self.use_stacked_features:
            if predicted_issue_type is None or predicted_severity is None:
                raise ValueError("stacked model requires predicted issue and severity categories")
            issues=_cat(predicted_issue_type,X.shape[0],NO_ISSUE_HISTORY).reshape(-1,1)
            severities=_cat(predicted_severity,X.shape[0],NO_SEVERITY_HISTORY).reshape(-1,1)
            X=hstack([X,self.issue_encoder_.transform(issues),self.severity_encoder_.transform(severities)],format="csr")
        return self.estimator_.predict(X).astype(int)

    def predict(self,feedback:pd.DataFrame,predicted_issue_type=None,predicted_severity=None):
        if not getattr(self,"is_fitted_",False): raise RuntimeError("Call fit before prediction")
        X=self.feature_pipeline_.transform(feedback)
        return self.predict_matrix(X,predicted_issue_type,predicted_severity)

    def predict_confidence(self,feedback:pd.DataFrame,predicted_issue_type=None,predicted_severity=None):
        if not getattr(self,"is_fitted_",False): raise RuntimeError("Call fit before prediction")
        X=self.feature_pipeline_.transform(feedback)
        if self.use_stacked_features:
            issues=_cat(predicted_issue_type,X.shape[0],NO_ISSUE_HISTORY).reshape(-1,1)
            severities=_cat(predicted_severity,X.shape[0],NO_SEVERITY_HISTORY).reshape(-1,1)
            X=hstack([X,self.issue_encoder_.transform(issues),self.severity_encoder_.transform(severities)],format="csr")
        scores=np.asarray(self.estimator_.decision_function(X),dtype=float)
        return pd.DataFrame({"actionable":self.estimator_.predict(X).astype(int),
                             "confidence_type":"decision_score_not_probability",
                             "decision_score":scores,"is_calibrated":False},index=feedback.index)
