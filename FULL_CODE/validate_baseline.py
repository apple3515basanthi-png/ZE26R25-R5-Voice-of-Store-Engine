#!/usr/bin/env python3
"""Score the saved official baseline on public expanding-window folds.

This command evaluates existing predictions only; it does not fit a classifier
or compute an emerging-issue score.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from validation.data import load_baseline_predictions, load_public_labeled_feedback
from validation.metrics import classification_metrics
from validation.splits import FOLD_SPECS, build_temporal_splits

ROOT = Path(__file__).resolve().parents[1]
ALL_ISSUES = {f"IT{i:02d}" for i in range(1, 31)} | {"NI01", "NI02", "NI03"}
ALL_SEVERITIES = {"low", "medium", "high", "critical"}


def load_joined(root: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    joined, calendar = load_public_labeled_feedback(root)
    baseline = load_baseline_predictions(root)
    joined = joined.merge(baseline[["feedback_id", "baseline_issue_type_id", "baseline_severity", "baseline_actionable"]],
                          on="feedback_id", how="left", validate="one_to_one")
    if joined[["baseline_issue_type_id", "baseline_severity", "baseline_actionable"]].isna().any().any():
        raise ValueError("At least one public labeled record is missing a baseline prediction")
    if not set(joined.baseline_issue_type_id).issubset(ALL_ISSUES):
        raise ValueError("Baseline predictions contain an invalid issue type")
    if not set(joined.baseline_severity).issubset(ALL_SEVERITIES):
        raise ValueError("Baseline predictions contain an invalid severity")
    if not set(joined.baseline_actionable).issubset({"0", "1"}):
        raise ValueError("Baseline predictions contain an invalid actionable value")
    return joined, calendar


def class_coverage(values, all_labels):
    present = sorted(set(map(str, values)))
    missing = sorted(set(all_labels) - set(present))
    return {"count":len(present), "present":";".join(present), "missing":";".join(missing)}


def summarize_folds(joined: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    summary = []
    validation_by_fold = {}
    for mode, purged in [("temporal", False), ("duplicate_purged", True)]:
        for fold in build_temporal_splits(joined, duplicate_purged=purged):
            train, valid = fold.train, fold.validation
            # Independently assert the actual timestamps, not only week indices.
            max_train = pd.to_datetime(train.created_at).max()
            min_valid = pd.to_datetime(valid.created_at).min()
            if not max_train < min_valid:
                raise RuntimeError(f"Temporal leakage in {fold.fold_id}: {max_train} >= {min_valid}")
            shared_groups = set(train.normalized_duplicate_group) & set(valid.normalized_duplicate_group)
            if purged and shared_groups:
                raise RuntimeError(f"Duplicate groups remain across {fold.fold_id}: {len(shared_groups)}")
            issue_train = class_coverage(train.issue_type_id, ALL_ISSUES)
            issue_valid = class_coverage(valid.issue_type_id, ALL_ISSUES)
            sev_train = class_coverage(train.severity, ALL_SEVERITIES)
            sev_valid = class_coverage(valid.severity, ALL_SEVERITIES)
            act_train = class_coverage(train.actionable.astype(str), {"0", "1"})
            act_valid = class_coverage(valid.actionable.astype(str), {"0", "1"})
            spec = next(item for item in FOLD_SPECS if item["fold_id"] == fold.fold_id)
            summary.append({
                "mode":mode, "fold_id":fold.fold_id,
                "train_end_week":spec["train_end_week"], "valid_start_week":spec["valid_start_week"],
                "valid_end_week":spec["valid_end_week"],
                "train_records":len(train), "validation_records":len(valid),
                "train_min_date":pd.to_datetime(train.created_at).min().isoformat(),
                "train_max_date":max_train.isoformat(), "validation_min_date":min_valid.isoformat(),
                "validation_max_date":pd.to_datetime(valid.created_at).max().isoformat(),
                "chronology_verified":bool(max_train < min_valid),
                "train_issue_class_count":issue_train["count"], "train_issue_classes":issue_train["present"], "train_issue_missing_classes":issue_train["missing"],
                "valid_issue_class_count":issue_valid["count"], "valid_issue_classes":issue_valid["present"], "valid_issue_missing_classes":issue_valid["missing"],
                "train_severity_class_count":sev_train["count"], "train_severity_classes":sev_train["present"], "train_severity_missing_classes":sev_train["missing"],
                "valid_severity_class_count":sev_valid["count"], "valid_severity_classes":sev_valid["present"], "valid_severity_missing_classes":sev_valid["missing"],
                "train_actionable_class_count":act_train["count"], "train_actionable_classes":act_train["present"],
                "valid_actionable_class_count":act_valid["count"], "valid_actionable_classes":act_valid["present"],
                "purged_train_records":fold.purged_train_records,
                "overlapping_text_groups_remaining":len(shared_groups),
            })
            validation_by_fold.setdefault(fold.fold_id, valid)
    return pd.DataFrame(summary), validation_by_fold


def evaluate_baseline(validation_by_fold: dict[str, pd.DataFrame], out_dir: Path):
    rows, oof = [], []
    for fold_id, valid in validation_by_fold.items():
        scores = classification_metrics(
            valid.issue_type_id, valid.baseline_issue_type_id,
            valid.severity, valid.baseline_severity,
            valid.actionable, valid.baseline_actionable,
        )
        rows.append({"fold_id":fold_id, **scores})
        item = valid[["feedback_id", "week_index", "created_at", "issue_type_id", "severity", "actionable",
                      "baseline_issue_type_id", "baseline_severity", "baseline_actionable"]].copy()
        item.insert(0, "fold_id", fold_id)
        oof.append(item)
    fold_metrics = pd.DataFrame(rows)
    oof_frame = pd.concat(oof, ignore_index=True).sort_values(["week_index", "feedback_id"])
    if oof_frame.feedback_id.duplicated().any():
        raise RuntimeError("Validation folds overlap; pooled OOF IDs are not unique")
    pooled = classification_metrics(
        oof_frame.issue_type_id, oof_frame.baseline_issue_type_id,
        oof_frame.severity, oof_frame.baseline_severity,
        oof_frame.actionable, oof_frame.baseline_actionable,
    )
    fold_metrics.to_csv(out_dir / "baseline_fold_metrics.csv", index=False)
    oof_frame.to_csv(out_dir / "baseline_oof_predictions.csv", index=False)
    (out_dir / "baseline_oof_metrics.json").write_text(json.dumps({
        "evaluation_scope":"Public labeled records only, weeks 7–13, pooled out-of-fold baseline predictions.",
        "n_validation_records":len(oof_frame), "validation_weeks":sorted(oof_frame.week_index.unique().tolist()),
        "metrics":pooled,
        "note":"Classification-only validation. No emerging-issue score is calculated.",
    }, indent=2), encoding="utf-8")
    return fold_metrics, pooled, oof_frame


def run(root: Path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    joined, calendar = load_joined(root)
    fold_summary, by_fold = summarize_folds(joined)
    fold_summary.to_csv(out_dir / "fold_summary.csv", index=False)
    fold_metrics, pooled, oof = evaluate_baseline(by_fold, out_dir)
    config = {
        "folds":FOLD_SPECS,
        "data_source":"data/feedback_labels_train.csv joined to data/feedback.csv and data/week_calendar.csv",
        "validation_modes":["temporal", "duplicate_purged"],
        "duplicate_group":"NFKC + casefold + whitespace normalized text group; matching groups removed only from train rows.",
        "metrics":"Same weights and truth-present class policy as evaluate.py; zero division is 0.",
        "features":"Future estimator runner fits a fresh feature pipeline on each fold's train rows only; fitted once per fold, then transform validation.",
        "classification_score_weights":{"issue_macro_f1":0.5,"severity_weighted_f1":0.25,"actionable_positive_f1":0.25},
        "emerging_score":"Not computed; classification-only folds do not contain hidden incident keys.",
        "random_seed":None,
    }
    (out_dir / "validation_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    brief = {
        "public_training_rows":len(joined),
        "validation_records":len(oof),
        "validation_weeks":sorted(oof.week_index.unique().tolist()),
        "baseline_pooled_metrics":pooled,
        "fold_metrics":fold_metrics.to_dict("records"),
        "fold_train_validation_counts":fold_summary[["mode","fold_id","train_records","validation_records","purged_train_records","chronology_verified","overlapping_text_groups_remaining"]].to_dict("records"),
    }
    (out_dir / "validation_summary.json").write_text(json.dumps(brief, indent=2), encoding="utf-8")
    print(json.dumps(brief, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "validation")
    args = parser.parse_args()
    run(args.root, args.out_dir)


if __name__ == "__main__":
    main()
