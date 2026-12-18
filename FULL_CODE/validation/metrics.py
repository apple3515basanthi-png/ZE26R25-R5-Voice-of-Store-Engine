"""Metric functions matching the RT-05 public evaluator conventions."""
from __future__ import annotations

import numpy as np
import pandas as pd


def f1_per_class(y_true, y_pred, labels=None) -> dict:
    """Per-label F1; zero-division gives 0. Labels default to truth classes."""
    yt = np.asarray(y_true)
    yp = np.asarray(y_pred)
    if len(yt) != len(yp):
        raise ValueError("y_true and y_pred lengths differ")
    if labels is None:
        labels = sorted(pd.unique(yt).tolist())
    out = {}
    for label in labels:
        tp = int(np.sum((yt == label) & (yp == label)))
        fp = int(np.sum((yt != label) & (yp == label)))
        fn = int(np.sum((yt == label) & (yp != label)))
        denominator = 2 * tp + fp + fn
        out[label] = 2 * tp / denominator if denominator else 0.0
    return out


def issue_macro_f1(y_true, y_pred) -> float:
    """Unweighted mean over issue labels present in the truth, like evaluate.py."""
    yt = np.asarray(y_true, dtype=str)
    yp = np.asarray(y_pred, dtype=str)
    labels = sorted(set(yt.tolist()))
    if not labels:
        return 0.0
    scores = f1_per_class(yt, yp, labels)
    return float(np.mean([scores[label] for label in labels]))


def severity_weighted_f1(y_true, y_pred) -> float:
    """Truth-support-weighted F1 over severity labels present in truth."""
    yt = np.asarray(y_true, dtype=str)
    yp = np.asarray(y_pred, dtype=str)
    labels = sorted(set(yt.tolist()))
    if not labels:
        return 0.0
    scores = f1_per_class(yt, yp, labels)
    supports = {label: int(np.sum(yt == label)) for label in labels}
    total = sum(supports.values())
    return float(sum(supports[k] * scores[k] for k in labels) / total) if total else 0.0


def actionable_positive_f1(y_true, y_pred) -> float:
    yt = np.asarray(pd.to_numeric(pd.Series(y_true), errors="coerce").fillna(0).astype(int))
    yp = np.asarray(pd.to_numeric(pd.Series(y_pred), errors="coerce").fillna(0).astype(int))
    return float(f1_per_class(yt, yp, labels=[1])[1])


def _precision(y_true, selected) -> float:
    selected = np.asarray(selected, dtype=bool)
    return float(np.mean(np.asarray(y_true)[selected] == 1)) if selected.any() else 0.0


def classification_metrics(y_true_issue, y_pred_issue, y_true_severity, y_pred_severity,
                           y_true_actionable, y_pred_actionable) -> dict:
    """Official classification and requested precision/recall statements.

    Missing truth classes are omitted from the F1 denominator, matching the
    official scorer (which averages over labels present in the validation truth).
    A class present in truth but never predicted gets F1=0. Empty selected sets
    and empty high/critical truth sets return 0 rather than NaN.
    """
    issue = issue_macro_f1(y_true_issue, y_pred_issue)
    severity = severity_weighted_f1(y_true_severity, y_pred_severity)
    actionable = actionable_positive_f1(y_true_actionable, y_pred_actionable)
    classification = 0.50 * issue + 0.25 * severity + 0.25 * actionable
    yta = np.asarray(pd.to_numeric(pd.Series(y_true_actionable), errors="coerce").fillna(0).astype(int))
    ypa = np.asarray(pd.to_numeric(pd.Series(y_pred_actionable), errors="coerce").fillna(0).astype(int))
    yts = np.asarray(y_true_severity, dtype=str)
    yps = np.asarray(y_pred_severity, dtype=str)
    highcrit = {"high", "critical"}
    esc_highcrit = (ypa == 1) & np.isin(yps, list(highcrit))
    true_highcrit = np.isin(yts, list(highcrit))
    highcrit_recall = float(np.mean(np.isin(yps[true_highcrit], list(highcrit)))) if true_highcrit.any() else 0.0
    return {
        "n_records": int(len(yta)),
        "issue_type_macro_f1": issue,
        "severity_weighted_f1": severity,
        "actionable_f1": actionable,
        "classification_score": classification,
        "actionable_precision": _precision(yta, ypa == 1),
        "high_critical_actionable_precision": _precision(yta, esc_highcrit),
        "high_critical_severity_recall": highcrit_recall,
    }
