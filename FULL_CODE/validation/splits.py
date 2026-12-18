"""Expanding-window folds and normalized-text duplicate purging."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


FOLD_SPECS = [
    {"fold_id": "fold_1", "train_end_week": 6, "valid_start_week": 7, "valid_end_week": 8},
    {"fold_id": "fold_2", "train_end_week": 8, "valid_start_week": 9, "valid_end_week": 10},
    {"fold_id": "fold_3", "train_end_week": 10, "valid_start_week": 11, "valid_end_week": 11},
    {"fold_id": "fold_4", "train_end_week": 11, "valid_start_week": 12, "valid_end_week": 13},
]


class TemporalLeakageError(ValueError):
    pass


@dataclass
class FoldSlice:
    fold_id: str
    train: pd.DataFrame
    validation: pd.DataFrame
    purged_train_records: int = 0


def purge_duplicate_overlap(train: pd.DataFrame, validation: pd.DataFrame,
                            group_col: str = "normalized_duplicate_group") -> tuple[pd.DataFrame, int]:
    """Drop training rows whose normalized text group appears in validation."""
    if group_col not in train or group_col not in validation:
        raise ValueError(f"Both frames need {group_col!r}; call add_duplicate_groups first")
    heldout_groups = set(validation[group_col].dropna().astype(str))
    keep = ~train[group_col].astype(str).isin(heldout_groups)
    result = train.loc[keep].copy()
    return result, int((~keep).sum())


def _check_chronology(train: pd.DataFrame, validation: pd.DataFrame) -> None:
    if train.empty or validation.empty:
        raise ValueError("Each temporal fold needs nonempty train and validation rows")
    train_max = pd.to_datetime(train["created_at"], errors="raise").max()
    valid_min = pd.to_datetime(validation["created_at"], errors="raise").min()
    if not train_max < valid_min:
        raise TemporalLeakageError(f"Training must precede validation; got max train={train_max}, min valid={valid_min}")


def build_temporal_splits(data: pd.DataFrame, duplicate_purged: bool = False,
                          fold_specs: list[dict] | None = None) -> list[FoldSlice]:
    """Build week-index splits; validates chronology and purges duplicates if asked."""
    required = {"week_index", "created_at", "normalized_duplicate_group"}
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Validation data is missing columns: {sorted(missing)}")
    specs = fold_specs if fold_specs is not None else FOLD_SPECS
    folds = []
    for spec in specs:
        train = data[data.week_index.astype(int).le(int(spec["train_end_week"]))].copy()
        validation = data[data.week_index.astype(int).between(int(spec["valid_start_week"]), int(spec["valid_end_week"]))].copy()
        _check_chronology(train, validation)
        purged = 0
        if duplicate_purged:
            train, purged = purge_duplicate_overlap(train, validation)
            _check_chronology(train, validation)
        if set(train.feedback_id.astype(str)) & set(validation.feedback_id.astype(str)):
            raise TemporalLeakageError(f"{spec['fold_id']} has feedback IDs in both train and validation")
        folds.append(FoldSlice(spec["fold_id"], train, validation, purged))
    return folds
