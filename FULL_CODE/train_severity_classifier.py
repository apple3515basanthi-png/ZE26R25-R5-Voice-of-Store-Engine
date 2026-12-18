#!/usr/bin/env python3
"""Compare, confirm, and train the public-label RT-05 severity classifier."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import pandas as pd

from classification.severity_experiments import chronological_issue_crossfit
from preprocessing.features import make_feature_pipeline
from severity_classifier import (NO_ISSUE_HISTORY, SeverityClassifier,
                                 count_policy_floor_violations, enforce_policy_floors,
                                 severity_metrics)
from validation.data import load_baseline_predictions, load_public_labeled_feedback
from validation.splits import FOLD_SPECS, build_temporal_splits


ROOT = Path(__file__).resolve().parents[1]
SEED = 20261217
CONFIGS = [
    {"config_id": "svm_text", "class_weight": None, "use_issue_features": False},
    {"config_id": "svm_text_balanced", "class_weight": "balanced", "use_issue_features": False},
    {"config_id": "svm_text_balanced_issue_oof", "class_weight": "balanced", "use_issue_features": True},
]


def _metric_rows(y, pred, mode, model, floor_state):
    scores, per_class, confusion = severity_metrics(y, pred)
    per_class.insert(0, "floor_state", floor_state)
    per_class.insert(0, "model", model)
    per_class.insert(0, "mode", mode)
    confusion.insert(0, "floor_state", floor_state)
    confusion.insert(0, "model", model)
    confusion.insert(0, "mode", mode)
    return scores, per_class, confusion


def _issue_oof(root, mode):
    path = root / "reports" / "classification" / "issue_type" / "selected_C1" / f"selected_oof_{mode}.csv"
    issue = pd.read_csv(path, dtype={"feedback_id": str, "issue_type_id_pred": str})
    required = {"fold_id", "feedback_id", "issue_type_id_pred"}
    if required - set(issue.columns) or issue.feedback_id.duplicated().any():
        raise ValueError(f"Invalid selected issue OOF file: {path}")
    return issue.set_index("feedback_id")


def _append_result(path, rows):
    pd.DataFrame(rows).to_csv(path, index=False)


def run(root: Path, out_dir: Path, model_path: Path):
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite severity reports: {out_dir}")
    if model_path.exists():
        raise FileExistsError(f"Refusing to overwrite severity model: {model_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    progress_dir = out_dir / "progress"
    progress_dir.mkdir(exist_ok=True)

    data, _ = load_public_labeled_feedback(root)
    baseline = load_baseline_predictions(root)
    data = data.merge(baseline, on="feedback_id", validate="one_to_one")
    taxonomy = pd.read_csv(root / "data" / "issue_taxonomy.csv", keep_default_na=False)
    if len(data) != 3000:
        raise ValueError(f"Expected the 3,000 public labelled records, got {len(data)}")
    if set(taxonomy.policy_severity_floor.str.lower()) - {"low", "medium", "high", "critical"}:
        raise ValueError("Unexpected policy floor values in organiser taxonomy")
    taxmap = taxonomy.set_index("issue_type_id").policy_severity_floor.str.lower().to_dict()
    (out_dir / "official_severity_rules.json").write_text(json.dumps({
        "taxonomy_floors": taxmap,
        "readme_minimums": {"critical": "actual harm or imminent danger; no category-wide critical floor",
                            "IT27": "at least medium because customer money is held"},
        "enforcement": "severity := max(predicted severity, taxonomy floor for predicted issue); IT27 floor is medium. No other floors invented.",
    }, indent=2), encoding="utf-8")
    taxonomy[["issue_type_id", "policy_severity_floor", "policy_reason"]].to_csv(out_dir / "policy_floors.csv", index=False)

    issue_by_mode = {mode: _issue_oof(root, mode) for mode in ("temporal", "duplicate_purged")}
    # The saved issue labels are predictions from the already selected issue
    # model's matching outer folds; never substitute true issue labels here.
    for mode, issue in issue_by_mode.items():
        valid_ids = set()
        for fold in build_temporal_splits(data, duplicate_purged=(mode == "duplicate_purged")):
            valid_ids.update(fold.validation.feedback_id.astype(str))
            observed = issue.loc[fold.validation.feedback_id.astype(str), "fold_id"].astype(str)
            if not observed.eq(fold.fold_id).all():
                raise ValueError(f"Issue OOF fold IDs do not align for {mode}/{fold.fold_id}")
        if valid_ids != set(issue.index.astype(str)):
            raise ValueError(f"Issue OOF IDs do not exactly match public validation rows for {mode}")

    # Baseline reports use the same validation rows and public labels.
    baseline_fold_rows, baseline_per_class, baseline_confusion, baseline_oof = [], [], [], []
    for mode in ("temporal", "duplicate_purged"):
        for fold in build_temporal_splits(data, duplicate_purged=(mode == "duplicate_purged")):
            part = fold.validation
            raw = part.baseline_severity.astype(str).to_numpy()
            issue_pred = part.baseline_issue_type_id.astype(str).to_numpy()
            floored = enforce_policy_floors(raw, issue_pred, taxonomy)
            for state, pred in (("raw", raw), ("floored", floored)):
                score, pc, cf = _metric_rows(part.severity, pred, mode, "official_baseline", state)
                baseline_fold_rows.append({"mode": mode, "fold_id": fold.fold_id, "floor_state": state,
                                           "policy_floor_violations": count_policy_floor_violations(raw if state == "raw" else floored, issue_pred, taxonomy), **score})
                baseline_per_class.extend(pc.to_dict("records"))
                baseline_confusion.extend(cf.to_dict("records"))
            baseline_oof.append(pd.DataFrame({"mode": mode, "fold_id": fold.fold_id,
                "feedback_id": part.feedback_id.astype(str), "week_index": part.week_index,
                "severity_true": part.severity.astype(str), "severity_pred_raw": raw,
                "severity_pred_floored": floored, "issue_pred_for_floor": issue_pred}))
    pd.DataFrame(baseline_fold_rows).to_csv(out_dir / "baseline_fold_metrics.csv", index=False)
    pd.DataFrame(baseline_per_class).to_csv(out_dir / "baseline_per_severity.csv", index=False)
    pd.DataFrame(baseline_confusion).to_csv(out_dir / "baseline_confusion_long.csv", index=False)
    pd.concat(baseline_oof, ignore_index=True).to_csv(out_dir / "baseline_oof_predictions.csv", index=False)

    fold_cache = {}
    crossfit = {}
    for mode in ("temporal", "duplicate_purged"):
        for fold in build_temporal_splits(data, duplicate_purged=(mode == "duplicate_purged")):
            print(f"INNER_CROSSFIT {mode} {fold.fold_id}: {len(fold.train)} outer-train rows", flush=True)
            inner = chronological_issue_crossfit(fold.train, duplicate_purged=(mode == "duplicate_purged"))
            crossfit[(mode, fold.fold_id)] = inner.set_index("feedback_id")
            inner_path = progress_dir / f"inner_issue_oof_{mode}_{fold.fold_id}.csv"
            inner.to_csv(inner_path, index=False)
            valid_issue = issue_by_mode[mode].loc[fold.validation.feedback_id.astype(str), "issue_type_id_pred"].astype(str).to_numpy()
            pipeline = make_feature_pipeline(feature_set="word_char_context")
            t0 = perf_counter(); X_train = pipeline.fit_transform(fold.train); feature_fit = perf_counter() - t0
            t0 = perf_counter(); X_valid = pipeline.transform(fold.validation); valid_transform = perf_counter() - t0
            fold_cache[(mode, fold.fold_id)] = {"pipeline": pipeline, "X_train": X_train.tocsr(),
                "X_valid": X_valid.tocsr(), "feature_fit_seconds": feature_fit,
                "valid_transform_seconds": valid_transform,
                "train": fold.train, "valid": fold.validation,
                "train_issue": inner.set_index("feedback_id").loc[fold.train.feedback_id.astype(str)].predicted_issue_type_id.astype(str).to_numpy(),
                "valid_issue": valid_issue, "purged": fold.purged_train_records}
            print(f"FEATURES {mode} {fold.fold_id}: fit={feature_fit:.2f}s transform={valid_transform:.2f}s", flush=True)

    selection_folds = {f.fold_id for f in build_temporal_splits(data, fold_specs=FOLD_SPECS[:3])}
    metric_rows, per_class_rows, confusion_rows, oof_rows = [], [], [], []
    leaderboard_rows = []
    candidate_results = {}
    for config in CONFIGS:
        config_id = config["config_id"]
        this_metrics, this_classes, this_confusions, this_oof = [], [], [], []
        for mode in ("temporal", "duplicate_purged"):
            folds = build_temporal_splits(data, duplicate_purged=(mode == "duplicate_purged"))
            for fold in folds:
                if fold.fold_id not in selection_folds:
                    continue
                cache = fold_cache[(mode, fold.fold_id)]
                model = SeverityClassifier(C=1.0, class_weight=config["class_weight"],
                    random_state=SEED, use_issue_features=config["use_issue_features"])
                model.feature_pipeline_ = cache["pipeline"]
                train_issue = cache["train_issue"] if config["use_issue_features"] else None
                t0 = perf_counter(); model.fit_matrix(cache["X_train"], cache["train"].severity.astype(str), train_issue); fit_s = perf_counter() - t0
                t0 = perf_counter(); raw = model.predict_matrix(cache["X_valid"], cache["valid_issue"] if config["use_issue_features"] else None); pred_s = perf_counter() - t0
                floored = enforce_policy_floors(raw, cache["valid_issue"], taxonomy)
                for state, pred in (("raw", raw), ("floored", floored)):
                    score, pc, cf = _metric_rows(cache["valid"].severity.astype(str), pred, mode, config_id, state)
                    row = {"config_id": config_id, "mode": mode, "fold_id": fold.fold_id,
                           "floor_state": state, **score,
                           "policy_floor_violations": count_policy_floor_violations(pred if state == "raw" else floored, cache["valid_issue"], taxonomy),
                           "train_records": len(cache["train"]), "purged_train_records": cache["purged"],
                           "validation_records": len(cache["valid"]),
                           "feature_fit_seconds": cache["feature_fit_seconds"],
                           "valid_transform_seconds": cache["valid_transform_seconds"],
                           "model_fit_seconds": fit_s, "predict_seconds": pred_s,
                           "fit_seconds": cache["feature_fit_seconds"] + fit_s,
                           "inference_ms_per_record": 1000 * (cache["valid_transform_seconds"] + pred_s) / len(cache["valid"])}
                    this_metrics.append(row); this_classes.extend(pc.to_dict("records")); this_confusions.extend(cf.to_dict("records"))
                oof = cache["valid"][["feedback_id", "week_index", "created_at", "severity"]].copy()
                oof = oof.rename(columns={"severity": "severity_true"})
                oof["mode"] = mode; oof["fold_id"] = fold.fold_id
                oof["severity_pred_raw"] = raw; oof["severity_pred_floored"] = floored
                oof["issue_pred_for_floor"] = cache["valid_issue"]
                oof["policy_floor_violation_raw"] = raw != floored
                this_oof.append(oof)
        # Flush each completed configuration immediately for recovery/audit.
        config_dir = out_dir / "selection" / config_id
        config_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(this_metrics).to_csv(config_dir / "fold_metrics.csv", index=False)
        pd.DataFrame(this_classes).to_csv(config_dir / "per_severity_fold_metrics.csv", index=False)
        pd.DataFrame(this_confusions).to_csv(config_dir / "confusion_long.csv", index=False)
        config_oof = pd.concat(this_oof, ignore_index=True)
        config_oof.to_csv(config_dir / "oof_folds_1_3.csv", index=False)
        metric_df = pd.DataFrame(this_metrics)
        leader = {"config_id": config_id, **{k: config[k] for k in ("class_weight", "use_issue_features")}}
        for mode in ("temporal", "duplicate_purged"):
            for state in ("raw", "floored"):
                subset = config_oof[config_oof["mode"].eq(mode)]
                pred_col = "severity_pred_raw" if state == "raw" else "severity_pred_floored"
                score, _, _ = severity_metrics(subset.severity_true, subset[pred_col])
                leader[f"{mode}_{state}_weighted_f1"] = score["weighted_f1"]
                leader[f"{mode}_{state}_macro_f1"] = score["macro_f1"]
                leader[f"{mode}_{state}_accuracy"] = score["accuracy"]
                leader[f"{mode}_{state}_high_critical_recall"] = score["high_critical_recall"]
                leader[f"{mode}_{state}_high_critical_precision"] = score["high_critical_precision"]
                leader[f"{mode}_{state}_critical_recall"] = score["critical_recall"]
                leader[f"{mode}_{state}_critical_support"] = score["critical_support"]
        raw_metrics = metric_df[metric_df.floor_state.eq("raw")]
        floored_metrics = metric_df[metric_df.floor_state.eq("floored")]
        leader["selection_weighted_f1_after_floors"] = np.mean([
            leader["temporal_floored_weighted_f1"], leader["duplicate_purged_floored_weighted_f1"]])
        leader["selection_high_critical_recall_after_floors"] = np.mean([
            leader["temporal_floored_high_critical_recall"], leader["duplicate_purged_floored_high_critical_recall"]])
        leader["selection_high_critical_precision_after_floors"] = np.mean([
            leader["temporal_floored_high_critical_precision"], leader["duplicate_purged_floored_high_critical_precision"]])
        leader["fit_seconds_selection_folds_both_modes"] = float(raw_metrics.fit_seconds.sum())
        leader["inference_ms_per_record_mean"] = float(raw_metrics.inference_ms_per_record.mean())
        leaderboard_rows.append(leader)
        pd.DataFrame(leaderboard_rows).sort_values("selection_weighted_f1_after_floors", ascending=False).to_csv(out_dir / "leaderboard_progress.csv", index=False)
        candidate_results[config_id] = {"config": config, "fold_metrics": metric_df,
                                        "oof": config_oof, "leader": leader}
        print(f"CONFIG_COMPLETE {config_id}: temporal weighted-F1={leader['temporal_floored_weighted_f1']:.4f}, duplicate-purged={leader['duplicate_purged_floored_weighted_f1']:.4f}", flush=True)

    baseline_first3 = pd.read_csv(out_dir / "baseline_oof_predictions.csv")
    baseline_first3 = baseline_first3[baseline_first3.fold_id.isin(selection_folds)]
    bselection = {}
    for mode in ("temporal", "duplicate_purged"):
        sub = baseline_first3[baseline_first3["mode"].eq(mode)]
        for state, col in (("raw", "severity_pred_raw"), ("floored", "severity_pred_floored")):
            m, _, _ = severity_metrics(sub.severity_true, sub[col])
            bselection[f"{mode}_{state}_weighted_f1"] = m["weighted_f1"]
            bselection[f"{mode}_{state}_high_critical_recall"] = m["high_critical_recall"]
    # Protect the baseline's high/critical recall (0.42) where possible, then
    # rank by the pooled mean post-floor weighted-F1 on folds 1-3.
    baseline_severe_recall = float(np.mean([bselection["temporal_floored_high_critical_recall"], bselection["duplicate_purged_floored_high_critical_recall"]]))
    leaders = pd.DataFrame(leaderboard_rows)
    eligible = leaders[leaders.selection_high_critical_recall_after_floors.ge(baseline_severe_recall)]
    ranked = (eligible if not eligible.empty else leaders).sort_values(
        ["selection_weighted_f1_after_floors", "selection_high_critical_recall_after_floors",
         "selection_high_critical_precision_after_floors"], ascending=[False, False, False]).reset_index(drop=True)
    ranked.to_csv(out_dir / "experiment_leaderboard.csv", index=False)
    selected_id = str(ranked.iloc[0].config_id)
    selected_config = next(c for c in CONFIGS if c["config_id"] == selected_id)
    (out_dir / "selection.json").write_text(json.dumps({"selection_folds": [1, 2, 3],
        "confirmation_fold": 4, "baseline_high_critical_recall_selection_folds": baseline_severe_recall,
        "rule": "Rank by mean post-floor weighted-F1 across temporal and duplicate-purged folds 1-3, among candidates preserving baseline high/critical recall; tie-break by recall then precision. Fold 4 only confirms selected model.",
        "selected_config": selected_config}, indent=2), encoding="utf-8")
    print(f"SELECTION_LOCKED {selected_id}", flush=True)

    # Confirm only the locked configuration on fold 4; fold 4 was previously
    # inspected during issue-type work and is not claimed as pristine.
    selected_oof = {}
    confirmation_rows = []
    for mode in ("temporal", "duplicate_purged"):
        fold = build_temporal_splits(data, duplicate_purged=(mode == "duplicate_purged"), fold_specs=FOLD_SPECS[3:])[0]
        cache = fold_cache[(mode, fold.fold_id)]
        model = SeverityClassifier(C=1.0, class_weight=selected_config["class_weight"],
            random_state=SEED, use_issue_features=selected_config["use_issue_features"])
        model.feature_pipeline_ = cache["pipeline"]
        train_issue = cache["train_issue"] if model.use_issue_features else None
        t0 = perf_counter(); model.fit_matrix(cache["X_train"], cache["train"].severity.astype(str), train_issue); fit_s = perf_counter() - t0
        t0 = perf_counter(); raw = model.predict_matrix(cache["X_valid"], cache["valid_issue"] if model.use_issue_features else None); pred_s = perf_counter() - t0
        floored = enforce_policy_floors(raw, cache["valid_issue"], taxonomy)
        out = cache["valid"][["feedback_id", "week_index", "created_at", "severity"]].copy().rename(columns={"severity": "severity_true"})
        out["mode"] = mode; out["fold_id"] = fold.fold_id; out["severity_pred_raw"] = raw
        out["severity_pred_floored"] = floored; out["issue_pred_for_floor"] = cache["valid_issue"]
        out["policy_floor_violation_raw"] = raw != floored
        selected_oof[mode] = pd.concat([candidate_results[selected_id]["oof"].query("mode == @mode"), out], ignore_index=True)
        for state, pred in (("raw", raw), ("floored", floored)):
            scores, pc, cf = _metric_rows(out.severity_true, pred, mode, selected_id, state)
            confirmation_rows.append({"mode": mode, "fold_id": fold.fold_id, "floor_state": state, **scores,
                "policy_floor_violations": count_policy_floor_violations(pred if state == "raw" else floored, cache["valid_issue"], taxonomy),
                "train_records": len(cache["train"]), "validation_records": len(cache["valid"]),
                "fit_seconds": cache["feature_fit_seconds"] + fit_s,
                "inference_seconds": cache["valid_transform_seconds"] + pred_s})
    pd.DataFrame(confirmation_rows).to_csv(out_dir / "fold4_confirmation.csv", index=False)

    # Pooled final OOF metrics, class details, confusion tables, floor audit,
    # and severe undercalls for selected model versus official baseline.
    final_metric_rows, final_pc_rows, final_cm_rows, under_rows, final_oof_rows = [], [], [], [], []
    for mode in ("temporal", "duplicate_purged"):
        chosen = selected_oof[mode].sort_values(["week_index", "feedback_id"])
        base = pd.read_csv(out_dir / "baseline_oof_predictions.csv")
        base = base[base["mode"].eq(mode)].sort_values(["week_index", "feedback_id"])
        if "policy_floor_violation_raw" not in base.columns:
            base["policy_floor_violation_raw"] = base.severity_pred_raw.ne(base.severity_pred_floored)
        for model_name, frame in ((selected_id, chosen), ("official_baseline", base)):
            for state, col in (("raw", "severity_pred_raw"), ("floored", "severity_pred_floored")):
                score, pc, cm = _metric_rows(frame.severity_true, frame[col], mode, model_name, state)
                violations = int(frame.policy_floor_violation_raw.sum()) if state == "raw" else 0
                final_metric_rows.append({"mode": mode, "model": model_name, "floor_state": state,
                                          "policy_floor_violations": violations, **score})
                final_pc_rows.extend(pc.to_dict("records")); final_cm_rows.extend(cm.to_dict("records"))
            bad = ((frame.severity_true.eq("high") & frame.severity_pred_raw.isin(["low", "medium"])) |
                   (frame.severity_true.eq("critical") & frame.severity_pred_raw.ne("critical")))
            under_rows.extend(frame.loc[bad, ["feedback_id", "week_index", "severity_true", "severity_pred_raw", "issue_pred_for_floor"]]
                              .assign(mode=mode, model=model_name).to_dict("records"))
        chosen.to_csv(out_dir / f"selected_oof_{mode}.csv", index=False)
        final_oof_rows.append(chosen.assign(model=selected_id))
    pd.DataFrame(final_metric_rows).to_csv(out_dir / "selected_vs_baseline_metrics.csv", index=False)
    pd.DataFrame(final_pc_rows).to_csv(out_dir / "selected_vs_baseline_per_severity.csv", index=False)
    pd.DataFrame(final_cm_rows).to_csv(out_dir / "selected_vs_baseline_confusion_long.csv", index=False)
    pd.DataFrame(under_rows).to_csv(out_dir / "severe_underclassification_errors.csv", index=False)
    pd.concat(final_oof_rows, ignore_index=True).to_csv(out_dir / "selected_oof_predictions.csv", index=False)

    # Final training issue features are themselves generated by chronological
    # cross-fitting (with duplicate purge) over public training rows only.
    print("FINAL_TRAINING_ISSUE_CROSSFIT: starting all-public-data causal folds", flush=True)
    final_inner = chronological_issue_crossfit(data, duplicate_purged=True)
    final_inner.to_csv(out_dir / "final_training_issue_oof.csv", index=False)
    model = SeverityClassifier(C=1.0, class_weight=selected_config["class_weight"],
        random_state=SEED, use_issue_features=selected_config["use_issue_features"])
    t0 = perf_counter(); model.fit(data, data.severity.astype(str),
        final_inner.predicted_issue_type_id.astype(str).to_numpy() if model.use_issue_features else None)
    final_fit = perf_counter() - t0
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_path, compress=3)
    metadata = {"model_path": str(model_path), "selected_config": selected_config,
        "training_records": len(data), "training_severity_classes": model.classes_.tolist(),
        "feature_count": int(model.n_features_in_), "fit_seconds": final_fit,
        "issue_features_training_source": "Chronological inner cross-fitted issue predictions; no ground-truth issue values substituted.",
        "issue_feature_missing_value": NO_ISSUE_HISTORY,
        "confidence": "LinearSVC decision_margin_gap; not calibrated probability.",
        "trained_on": "Public feedback_labels_train.csv only; no hidden labels."}
    (out_dir / "selected_model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    summary = {"selected_config": selected_config, "selection_folds": [1, 2, 3], "confirmation_fold": 4,
        "selection_rule": "Post-floor pooled weighted-F1 averaged across temporal and duplicate-purged folds, with baseline high/critical recall guard.",
        "confirmation_caveat": "Fold 4 was previously inspected during issue-model development; it is reported as confirmation with that limitation.",
        "baseline_high_critical_recall_folds_1_3": baseline_severe_recall,
        "fold4_confirmation": confirmation_rows, "full_data_fit_seconds": final_fit,
        "model_path": str(model_path), "hidden_test_performance": "Not measured."}
    (out_dir / "severity_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


def finalize_partial(root: Path, out_dir: Path, model_path: Path):
    """Resume from completed folds/configs after selection without repeating inner cross-fits."""
    data, _ = load_public_labeled_feedback(root)
    data = data.merge(load_baseline_predictions(root), on="feedback_id", validate="one_to_one")
    taxonomy = pd.read_csv(root / "data" / "issue_taxonomy.csv", keep_default_na=False)
    selection = json.loads((out_dir / "selection.json").read_text(encoding="utf-8"))
    config = selection["selected_config"]
    selected_id = config["config_id"]
    issue_oof = {mode: _issue_oof(root, mode) for mode in ("temporal", "duplicate_purged")}
    candidate_root = out_dir / "selection" / selected_id
    candidate_oof = pd.read_csv(candidate_root / "oof_folds_1_3.csv")
    final_modes, fold4_rows = {}, []
    # Fold 4 confirmation is rerun only for the already locked candidate.
    for mode in ("temporal", "duplicate_purged"):
        purged = mode == "duplicate_purged"
        fold = build_temporal_splits(data, duplicate_purged=purged, fold_specs=FOLD_SPECS[3:])[0]
        valid_issue = issue_oof[mode].loc[fold.validation.feedback_id.astype(str), "issue_type_id_pred"].astype(str).to_numpy()
        pipeline = make_feature_pipeline(feature_set="word_char_context")
        t0 = perf_counter(); Xtr = pipeline.fit_transform(fold.train); feature_fit = perf_counter() - t0
        t0 = perf_counter(); Xva = pipeline.transform(fold.validation); transform = perf_counter() - t0
        model = SeverityClassifier(C=1.0, class_weight=config["class_weight"], random_state=SEED,
                                   use_issue_features=config["use_issue_features"])
        model.feature_pipeline_ = pipeline
        t0 = perf_counter(); model.fit_matrix(Xtr, fold.train.severity.astype(str)); fit = perf_counter() - t0
        t0 = perf_counter(); raw = model.predict_matrix(Xva); predict = perf_counter() - t0
        floored = enforce_policy_floors(raw, valid_issue, taxonomy)
        f4 = fold.validation[["feedback_id", "week_index", "created_at", "severity"]].copy().rename(columns={"severity":"severity_true"})
        f4["mode"] = mode; f4["fold_id"] = fold.fold_id; f4["severity_pred_raw"] = raw
        f4["severity_pred_floored"] = floored; f4["issue_pred_for_floor"] = valid_issue
        f4["policy_floor_violation_raw"] = raw != floored
        first3 = candidate_oof[candidate_oof["mode"].eq(mode)]
        final = pd.concat([first3, f4], ignore_index=True).sort_values(["week_index", "feedback_id"])
        final_modes[mode] = final
        for state, pred in (("raw", raw), ("floored", floored)):
            m, _, _ = severity_metrics(f4.severity_true, pred)
            fold4_rows.append({"mode":mode,"fold_id":"fold_4","floor_state":state,**m,
                "policy_floor_violations":count_policy_floor_violations(pred,valid_issue,taxonomy) if state=="raw" else 0,
                "train_records":len(fold.train),"validation_records":len(fold.validation),
                "feature_fit_seconds":feature_fit,"model_fit_seconds":fit,
                "validation_transform_seconds":transform,"predict_seconds":predict})
        final.to_csv(out_dir / f"selected_oof_{mode}.csv", index=False)
    pd.DataFrame(fold4_rows).to_csv(out_dir / "selected_fold4_confirmation.csv", index=False)

    all_metric, all_perclass, all_confusion, under = [], [], [], []
    baseline_oof = pd.read_csv(out_dir / "baseline_oof_predictions.csv")
    for mode in ("temporal", "duplicate_purged"):
        baseline_part = baseline_oof[baseline_oof["mode"].eq(mode)].copy()
        if "policy_floor_violation_raw" not in baseline_part:
            baseline_part["policy_floor_violation_raw"] = baseline_part.severity_pred_raw.ne(baseline_part.severity_pred_floored)
        for model_name, frame in ((selected_id, final_modes[mode]), ("official_baseline", baseline_part)):
            for floor_state, col in (("raw", "severity_pred_raw"), ("floored", "severity_pred_floored")):
                metrics, pc, cm = _metric_rows(frame.severity_true, frame[col], mode, model_name, floor_state)
                violations = int(frame.policy_floor_violation_raw.sum()) if floor_state == "raw" else 0
                all_metric.append({"mode":mode,"model":model_name,"floor_state":floor_state,
                                   "policy_floor_violations":violations,**metrics})
                all_perclass.extend(pc.to_dict("records")); all_confusion.extend(cm.to_dict("records"))
            bad = ((frame.severity_true.eq("high") & frame.severity_pred_raw.isin(["low","medium"])) |
                   (frame.severity_true.eq("critical") & frame.severity_pred_raw.ne("critical")))
            under.extend(frame.loc[bad,["feedback_id","week_index","severity_true","severity_pred_raw","issue_pred_for_floor"]]
                         .assign(mode=mode,model=model_name).to_dict("records"))
    pd.DataFrame(all_metric).to_csv(out_dir / "selected_vs_baseline_metrics.csv", index=False)
    pd.DataFrame(all_perclass).to_csv(out_dir / "selected_vs_baseline_per_severity.csv", index=False)
    pd.DataFrame(all_confusion).to_csv(out_dir / "selected_vs_baseline_confusion_long.csv", index=False)
    pd.DataFrame(under).to_csv(out_dir / "severe_underclassification_errors.csv", index=False)
    # Final selected model uses full public labels; the chosen configuration is text-only.
    model = SeverityClassifier(C=1.0,class_weight=config["class_weight"],random_state=SEED,
                               use_issue_features=config["use_issue_features"])
    t0=perf_counter(); model.fit(data,data.severity.astype(str)); final_fit=perf_counter()-t0
    model_path.parent.mkdir(parents=True,exist_ok=True)
    joblib.dump(model,model_path,compress=3)
    metadata={"model_path":str(model_path),"selected_config":config,"training_records":len(data),
        "training_severity_classes":model.classes_.tolist(),"feature_count":int(model.n_features_in_),
        "fit_seconds":final_fit,"confidence":"LinearSVC decision_margin_gap; not calibrated probability.",
        "trained_on":"Public feedback_labels_train.csv only; no hidden labels."}
    (out_dir/"selected_model_metadata.json").write_text(json.dumps(metadata,indent=2),encoding="utf-8")
    final_metrics=pd.DataFrame(all_metric)
    selected_scores={}
    for mode in ("temporal","duplicate_purged"):
        part=final_metrics[(final_metrics["mode"]==mode)&(final_metrics.model==selected_id)]
        selected_scores[mode]={r.floor_state:{k:r[k] for k in ("n_records","weighted_f1","macro_f1","accuracy","high_critical_recall","high_critical_precision","critical_recall","critical_support","severe_underclassification_count","policy_floor_violations")} for _,r in part.iterrows()}
    summary={"selected_config":config,"selection_folds":[1,2,3],"confirmation_fold":4,
        "selection_rule":selection["rule"],"selected_oof_metrics":selected_scores,
        "baseline_oof_metrics":{mode:{state:next(r for r in all_metric if r["mode"]==mode and r["model"]=="official_baseline" and r["floor_state"]==state)
                                     for state in ("raw","floored")} for mode in ("temporal","duplicate_purged")},
        "experiment_leaderboard":pd.read_csv(out_dir/"experiment_leaderboard.csv").to_dict("records"),
        "fold4_confirmation":fold4_rows,"full_data_fit_seconds":final_fit,"model_path":str(model_path),
        "confirmation_caveat":"Fold 4 was previously inspected during issue-model development; this limitation applies here.",
        "hidden_test_performance":"Not measured."}
    (out_dir/"severity_summary.json").write_text(json.dumps(summary,indent=2,default=str),encoding="utf-8")
    print(json.dumps(summary,indent=2,default=str),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "classification" / "severity")
    parser.add_argument("--model-path", type=Path, default=ROOT / "models" / "severity_classifier.joblib")
    parser.add_argument("--finalize-partial", action="store_true",
                        help="Resume final selected fold and fit from completed selection artifacts.")
    args = parser.parse_args()
    if args.finalize_partial:
        finalize_partial(args.root, args.out_dir, args.model_path)
    else:
        run(args.root, args.out_dir, args.model_path)


if __name__ == "__main__":
    main()
