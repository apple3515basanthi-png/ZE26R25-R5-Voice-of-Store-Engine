"""Public-label joins shared by baseline evaluation and future model folds."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from preprocessing import add_duplicate_groups, load_feedback, load_labels


def load_public_labeled_feedback(root: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Join public labels to feedback and calendar, retaining raw feedback fields."""
    root = Path(root)
    data_dir = root / "data"
    feedback = load_feedback(data_dir / "feedback.csv", data_dir / "store_master.csv")
    labels = load_labels(data_dir / "feedback_labels_train.csv", feedback=feedback)
    calendar = pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False)
    calendar["week_start"] = pd.to_datetime(calendar.week_start, errors="raise").dt.normalize()
    calendar["week_index"] = pd.to_numeric(calendar.week_index, errors="raise").astype(int)
    calendar["week_end"] = pd.to_datetime(calendar.week_end, errors="raise").dt.normalize()
    feedback["created_at"] = pd.to_datetime(feedback.created_at, errors="raise")
    feedback["week_start"] = feedback.created_at.dt.to_period("W-SUN").dt.start_time.dt.normalize()
    feedback = feedback.merge(calendar[["week_start", "week_index", "week_end", "labelled_period"]],
                              on="week_start", how="left", validate="many_to_one")
    if feedback.week_index.isna().any():
        raise ValueError("Some feedback timestamps do not map to week_calendar.csv")
    joined = labels.merge(feedback, on="feedback_id", how="left", validate="one_to_one", indicator=True)
    if not joined._merge.eq("both").all():
        raise ValueError("Some public labels do not join to feedback.csv")
    joined = joined.drop(columns="_merge")
    if not joined.labelled_period.eq("train").all():
        raise ValueError("Public training labels include records outside the labelled train weeks")
    joined["week_index"] = joined.week_index.astype(int)
    return add_duplicate_groups(joined), calendar


def load_baseline_predictions(root: str | Path) -> pd.DataFrame:
    """Load and validate saved baseline predictions without changing them."""
    root = Path(root)
    path = root / "submission" / "R5_predictions.csv"
    baseline = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = {"feedback_id", "issue_type_id", "severity", "actionable"}
    if not required.issubset(baseline.columns):
        raise ValueError(f"Baseline predictions missing columns: {sorted(required-set(baseline.columns))}")
    if baseline.feedback_id.duplicated().any():
        raise ValueError("Baseline predictions contain duplicate feedback IDs")
    baseline = baseline.rename(columns={"issue_type_id":"baseline_issue_type_id",
                                        "severity":"baseline_severity",
                                        "actionable":"baseline_actionable"})
    return baseline[["feedback_id", "baseline_issue_type_id", "baseline_severity", "baseline_actionable"]]
