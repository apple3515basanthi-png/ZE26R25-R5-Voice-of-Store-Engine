"""Read-only dataset loaders and schema validation for the official CSVs."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


FEEDBACK_COLUMNS = ["feedback_id", "channel", "created_at", "store_id", "rating", "text"]
STORE_COLUMNS = ["store_id", "store_name", "city", "state", "region", "format", "size_sqft", "avg_weekly_footfall", "opened_date"]
LABEL_COLUMNS = ["feedback_id", "issue_type_id", "severity", "actionable"]
ISSUE_TYPES = {f"IT{i:02d}" for i in range(1, 31)} | {"NI01", "NI02", "NI03"}
SEVERITIES = {"low", "medium", "high", "critical"}
CHANNELS = {"online_review", "in_app", "staff_shift_note", "call_centre_ticket"}


class FeedbackValidationError(ValueError):
    """Raised when an input table violates required RT-05 schema constraints."""


def _require_columns(frame: pd.DataFrame, required: list[str], name: str) -> None:
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise FeedbackValidationError(f"{name} is missing required column(s): {missing}")


def validate_feedback(frame: pd.DataFrame, stores: pd.DataFrame | None = None) -> pd.DataFrame:
    """Validate feedback shape and values; return a copy without altering raw text/IDs.

    Missing store IDs and ratings are allowed. Unknown channel strings are also
    allowed so the feature encoder can safely handle future/unseen categories.
    """
    _require_columns(frame, FEEDBACK_COLUMNS, "feedback")
    result = frame.copy()
    ids = result["feedback_id"].fillna("").astype(str).str.strip()
    if ids.eq("").any():
        raise FeedbackValidationError("feedback_id contains empty values")
    if ids.duplicated().any():
        raise FeedbackValidationError("feedback_id must be unique")

    timestamps = result["created_at"].fillna("").astype(str).str.strip()
    parsed = pd.to_datetime(timestamps, errors="coerce")
    if timestamps.eq("").any() or parsed.isna().any():
        raise FeedbackValidationError("created_at contains empty or invalid timestamps")

    rating = pd.to_numeric(result["rating"].replace("", pd.NA), errors="coerce")
    raw_rating = result["rating"].astype("string").fillna("").str.strip()
    invalid_rating = raw_rating.ne("") & rating.isna()
    if invalid_rating.any() or (rating.dropna().lt(1) | rating.dropna().gt(5)).any():
        raise FeedbackValidationError("rating must be missing or an integer from 1 to 5")
    fractional = rating.dropna().mod(1).ne(0)
    if fractional.any():
        raise FeedbackValidationError("rating must be an integer from 1 to 5")

    # Store linkage is checked only for populated IDs; original values stay intact.
    if stores is not None:
        _require_columns(stores, STORE_COLUMNS, "store_master")
        known = set(stores["store_id"].fillna("").astype(str).str.strip().str.casefold())
        populated = result["store_id"].fillna("").astype(str).str.strip()
        unknown = sorted(set(populated[populated.ne("")].str.casefold()) - known)
        if unknown:
            raise FeedbackValidationError(f"feedback contains store_id values absent from store_master: {unknown[:5]}")
    return result


def validate_stores(frame: pd.DataFrame) -> pd.DataFrame:
    _require_columns(frame, STORE_COLUMNS, "store_master")
    result = frame.copy()
    ids = result.store_id.fillna("").astype(str).str.strip()
    if ids.eq("").any() or ids.duplicated().any():
        raise FeedbackValidationError("store_master store_id values must be nonempty and unique")
    if result.store_name.fillna("").astype(str).str.strip().eq("").any():
        raise FeedbackValidationError("store_master store_name contains empty values")
    return result


def validate_labels(frame: pd.DataFrame, feedback: pd.DataFrame | None = None) -> pd.DataFrame:
    _require_columns(frame, LABEL_COLUMNS, "feedback_labels")
    result = frame.copy()
    ids = result.feedback_id.fillna("").astype(str).str.strip()
    if ids.eq("").any() or ids.duplicated().any():
        raise FeedbackValidationError("label feedback_id values must be nonempty and unique")
    types = result.issue_type_id.fillna("").astype(str).str.upper().str.strip()
    invalid_types = sorted(set(types) - ISSUE_TYPES)
    if invalid_types:
        raise FeedbackValidationError(f"invalid issue_type_id value(s): {invalid_types[:5]}")
    severities = result.severity.fillna("").astype(str).str.lower().str.strip()
    invalid_severities = sorted(set(severities) - SEVERITIES)
    if invalid_severities:
        raise FeedbackValidationError(f"invalid severity value(s): {invalid_severities[:5]}")
    actionable = pd.to_numeric(result.actionable, errors="coerce")
    if actionable.isna().any() or not actionable.isin([0, 1]).all():
        raise FeedbackValidationError("actionable must contain only 0 or 1")
    if feedback is not None:
        _require_columns(feedback, ["feedback_id"], "feedback")
        unknown = set(ids) - set(feedback.feedback_id.astype(str))
        if unknown:
            raise FeedbackValidationError(f"labels reference unknown feedback_id values: {sorted(unknown)[:5]}")
    return result


def load_feedback(path: str | Path, stores_path: str | Path | None = None) -> pd.DataFrame:
    """Load feedback as strings with blank cells preserved, then validate."""
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    stores = load_stores(stores_path) if stores_path is not None else None
    return validate_feedback(frame, stores=stores)


def load_stores(path: str | Path) -> pd.DataFrame:
    return validate_stores(pd.read_csv(path, dtype=str, keep_default_na=False))


def load_labels(path: str | Path, feedback: pd.DataFrame | None = None) -> pd.DataFrame:
    return validate_labels(pd.read_csv(path, dtype=str, keep_default_na=False), feedback=feedback)
