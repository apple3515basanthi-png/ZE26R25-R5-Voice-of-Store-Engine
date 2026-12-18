"""Rebuild the official prediction CSV with strictly causal public predictions.

The generator uses only organiser data in ``--data-dir``. Weeks 1–6 use the
documented cold-start fallback, weeks 7–13 use expanding-window models trained
on earlier public labels, and later weeks use models trained on all public
labels. No ignored reports, saved prediction artifacts, or hidden labels are
read.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from detect import _predict_causally_as_of
from detection.foundation import _calendar
from issue_classifier import VALID_ISSUE_TYPES
from preprocessing.data import ISSUE_TYPES, SEVERITIES, load_feedback, load_labels
from severity_classifier import count_policy_floor_violations

PREDICTION_COLUMNS = ["feedback_id", "issue_type_id", "severity", "actionable"]


def validate_causal_submission(
    predictions: pd.DataFrame,
    feedback: pd.DataFrame,
    taxonomy: pd.DataFrame,
) -> dict[str, object]:
    """Check official schema, complete source-order coverage, values, and policy."""
    if predictions.columns.tolist() != PREDICTION_COLUMNS:
        raise ValueError(f"prediction columns must be exactly {PREDICTION_COLUMNS}")
    if len(predictions) != len(feedback):
        raise ValueError(f"expected {len(feedback)} predictions; received {len(predictions)}")
    if predictions.feedback_id.duplicated().any():
        raise ValueError("prediction feedback_id values must be unique")
    if not predictions.feedback_id.astype(str).reset_index(drop=True).equals(
        feedback.feedback_id.astype(str).reset_index(drop=True)
    ):
        raise ValueError("prediction IDs must match feedback.csv order exactly")
    if predictions.isna().any().any():
        raise ValueError("prediction output contains missing values")

    issue_values = predictions.issue_type_id.astype(str)
    severity_values = predictions.severity.astype(str)
    actionable_values = pd.to_numeric(predictions.actionable, errors="coerce")
    if not set(issue_values).issubset(ISSUE_TYPES & VALID_ISSUE_TYPES):
        raise ValueError("prediction output contains an invalid issue category")
    if not set(severity_values).issubset(SEVERITIES):
        raise ValueError("prediction output contains an invalid severity")
    if actionable_values.isna().any() or not actionable_values.isin([0, 1]).all():
        raise ValueError("actionable values must be 0 or 1")

    floors = count_policy_floor_violations(severity_values, issue_values, taxonomy)
    nonactionable_categories = set(
        taxonomy.loc[pd.to_numeric(taxonomy.is_actionable_category).eq(0), "issue_type_id"].astype(str)
    )
    action_violations = int((issue_values.isin(nonactionable_categories) & actionable_values.ne(0)).sum())
    if floors or action_violations:
        raise ValueError(f"policy violations: severity floors={floors}, nonactionable categories={action_violations}")
    return {
        "records": len(predictions),
        "unique_feedback_ids": int(predictions.feedback_id.nunique()),
        "missing_predictions": 0,
        "source_order_ids_match": True,
        "valid_issue_categories": True,
        "valid_severities": True,
        "valid_actionable_values": True,
        "severity_floor_violations": 0,
        "actionability_constraint_violations": 0,
    }


def generate_causal_submission(data_dir: Path) -> tuple[pd.DataFrame, dict[str, object]]:
    """Generate all-row predictions using only public labels and causal folds."""
    data_dir = Path(data_dir).resolve()
    feedback_path = data_dir / "feedback.csv"
    feedback = load_feedback(feedback_path, data_dir / "store_master.csv")
    labels = load_labels(data_dir / "feedback_labels_train.csv", feedback)
    calendar = _calendar(pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False))
    taxonomy = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    required_taxonomy = {"issue_type_id", "policy_severity_floor", "is_actionable_category"}
    if required_taxonomy - set(taxonomy.columns):
        raise ValueError(f"issue taxonomy missing columns: {sorted(required_taxonomy - set(taxonomy.columns))}")

    raw = _predict_causally_as_of(feedback, labels, calendar, taxonomy)
    predictions = (
        feedback[["feedback_id"]]
        .merge(raw[PREDICTION_COLUMNS], on="feedback_id", how="left", validate="one_to_one", sort=False)
        [PREDICTION_COLUMNS]
    )
    checks = validate_causal_submission(predictions, feedback, taxonomy)
    source_counts = raw.prediction_source.value_counts().sort_index().to_dict()
    return predictions, {**checks, "prediction_source_counts": {str(k): int(v) for k, v in source_counts.items()},
                         "training_labels": len(labels), "label_scope": "public labels only; temporal training rows precede predictions"}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output", type=Path, default=ROOT / "submission" / "R5_predictions.csv")
    args = parser.parse_args(argv)

    started = perf_counter()
    predictions, checks = generate_causal_submission(args.data_dir)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", suffix=".csv",
                                         prefix=f".{output.stem}.", dir=output.parent, delete=False) as handle:
            temp_path = Path(handle.name)
        predictions.to_csv(temp_path, index=False)
        os.replace(temp_path, output)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()

    result = {**checks, "output": str(output), "runtime_seconds": round(perf_counter() - started, 3),
              "evaluation_scope": "causal public submission predictions; not a hidden-test metric"}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
