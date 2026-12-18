"""Offline unified RT-05 classification engine and official CSV generator.

Run from the project root with ``python FULL_CODE/predict.py``. Missing local
model artifacts are rebuilt solely from public labeled data; no network access
or hidden labels are used.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from actionability_classifier import ActionabilityClassifier, enforce_actionability_constraints
from critical_severity_margin import CriticalMarginSeverity
from issue_classifier import IssueTypeClassifier, VALID_ISSUE_TYPES
from preprocessing.data import load_feedback, load_labels, load_stores, validate_feedback
from preprocessing.locality import add_locality_inference
from severity_classifier import SEVERITIES, SeverityClassifier, count_policy_floor_violations

PREDICTION_COLUMNS = ["feedback_id", "issue_type_id", "severity", "actionable"]
MODEL_PATHS = {
    "issue": ROOT / "models" / "issue_type_classifier.joblib",
    "severity": ROOT / "models" / "severity_classifier_critical_margin_0p10.joblib",
    "actionability": ROOT / "models" / "actionability_classifier.joblib",
}


def _taxonomy(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    required = {"issue_type_id", "policy_severity_floor", "is_actionable_category"}
    if required - set(frame.columns):
        raise ValueError(f"taxonomy missing columns: {sorted(required - set(frame.columns))}")
    if set(frame.issue_type_id) != VALID_ISSUE_TYPES:
        raise ValueError("taxonomy must contain all 33 official issue categories exactly")
    return frame


def rebuild_models(data_dir: Path = ROOT / "data", model_paths: dict[str, Path] | None = None,
                   only_missing: bool = False) -> dict[str, object]:
    """Fit selected frozen configurations from the 3,000 public labels."""
    paths = dict(MODEL_PATHS if model_paths is None else model_paths)
    missing = [name for name, path in paths.items() if not only_missing or not path.exists()]
    if not missing:
        return {"rebuilt": [], "seconds": 0.0, "training_records": 0}
    feedback = load_feedback(data_dir / "feedback.csv", data_dir / "store_master.csv")
    labels = load_labels(data_dir / "feedback_labels_train.csv", feedback)
    train = feedback.merge(labels, on="feedback_id", how="inner", validate="one_to_one")
    if len(labels) != 3000 or len(train) != 3000:
        raise ValueError(f"public model rebuild expects 3,000 labeled rows; got {len(train)}")
    taxonomy = _taxonomy(data_dir / "issue_taxonomy.csv")
    fitted: dict[str, object] = {}
    start = perf_counter()
    if "issue" in missing:
        model = IssueTypeClassifier(feature_set="word_char_context", model_type="linear_svm",
                                    C=1.0, class_weight="balanced", random_state=20261217,
                                    max_iter=1800, enable_exact_lookup=False)
        model.fit(train, train.issue_type_id.astype(str))
        fitted["issue"] = model
    if "severity" in missing:
        base = SeverityClassifier(C=1.0, class_weight=None, random_state=20261217,
                                  use_issue_features=False)
        base.fit(train, train.severity.astype(str))
        fitted["severity"] = CriticalMarginSeverity(base, critical_margin_delta=0.10)
    if "actionability" in missing:
        model = ActionabilityClassifier(C=1.0, class_weight=None, random_state=20261217,
                                        use_stacked_features=False)
        model.fit(train, pd.to_numeric(train.actionable, errors="raise").astype(int))
        fitted["actionability"] = model
    for name, model in fitted.items():
        paths[name].parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, paths[name], compress=3)
    return {"rebuilt": list(fitted), "seconds": perf_counter() - start,
            "training_records": len(train), "trained_on": "public feedback_labels_train.csv"}


@dataclass
class PredictionResult:
    predictions: pd.DataFrame
    diagnostics: pd.DataFrame


class PredictionEngine:
    """Loaded frozen models with single-row, batch and CSV prediction APIs."""
    def __init__(self, issue_model, severity_model, actionability_model,
                 taxonomy: pd.DataFrame, stores: pd.DataFrame | None = None):
        self.issue_model = issue_model
        self.severity_model = severity_model
        self.actionability_model = actionability_model
        self.taxonomy = taxonomy.copy()
        self.stores = stores
        if not isinstance(issue_model, IssueTypeClassifier):
            raise TypeError("issue model artifact is not an IssueTypeClassifier")
        if not isinstance(severity_model, CriticalMarginSeverity):
            raise TypeError("severity artifact is not the selected CriticalMarginSeverity wrapper")
        if not isinstance(actionability_model, ActionabilityClassifier):
            raise TypeError("actionability model artifact is invalid")

    @classmethod
    def load(cls, data_dir: Path = ROOT / "data", model_paths: dict[str, Path] | None = None,
             rebuild_missing: bool = True):
        paths = dict(MODEL_PATHS if model_paths is None else model_paths)
        rebuild = rebuild_models(data_dir, paths, only_missing=True) if rebuild_missing else {"rebuilt": []}
        absent = [str(p) for p in paths.values() if not p.exists()]
        if absent:
            raise FileNotFoundError(f"missing model artifact(s): {absent}; enable offline rebuilding")
        models = {name: joblib.load(path) for name, path in paths.items()}
        return cls(models["issue"], models["severity"], models["actionability"],
                   _taxonomy(data_dir / "issue_taxonomy.csv"),
                   load_stores(data_dir / "store_master.csv")), rebuild

    @staticmethod
    def _prepare(frame: pd.DataFrame, single: bool = False) -> pd.DataFrame:
        if not isinstance(frame, pd.DataFrame) or "text" not in frame:
            raise ValueError("feedback must be a DataFrame with a text column")
        result = frame.copy()
        if "feedback_id" not in result:
            if not single:
                raise ValueError("batch feedback must include feedback_id")
            result["feedback_id"] = "__single__"
        defaults = {"channel": "", "created_at": "", "store_id": "", "rating": ""}
        for column, default in defaults.items():
            if column not in result:
                result[column] = default
        result["feedback_id"] = result.feedback_id.fillna("").astype(str).str.strip()
        if result.feedback_id.eq("").any() or result.feedback_id.duplicated().any():
            raise ValueError("feedback_id values must be present and unique")
        result["text"] = result.text.fillna("").astype(str)
        result["rating"] = result.rating.fillna("").astype(str)
        result["store_id"] = result.store_id.fillna("").astype(str)
        result["channel"] = result.channel.fillna("").astype(str)
        return result

    def predict_batch(self, feedback: pd.DataFrame) -> PredictionResult:
        frame = self._prepare(feedback)
        if self.stores is not None:
            # Validate the canonical source fully. Dashboard callers may omit
            # optional metadata (including timestamp), which the feature
            # pipeline intentionally treats as missing instead of rejecting.
            if "created_at" in feedback.columns and frame.created_at.astype(str).str.strip().ne("").all():
                frame = validate_feedback(frame, stores=self.stores)
            frame = add_locality_inference(frame, self.stores)
        start = perf_counter()
        issue_details = self.issue_model.predict_confidence(frame)
        issue = issue_details.issue_type_id.astype(str).to_numpy()
        issue_seconds = perf_counter() - start

        start = perf_counter()
        severity = self.severity_model.predict(frame, issue, self.taxonomy, enforce_floors=True)
        # LinearSVC decision values are retained for auditability; never probabilities.
        Xs = self.severity_model.base_model.feature_pipeline_.transform(frame)
        severity_scores = np.asarray(self.severity_model.base_model.estimator_.decision_function(Xs), dtype=float)
        severity_classes = self.severity_model.classes_
        critical_col = int(np.flatnonzero(severity_classes == "critical")[0])
        severity_scores[:, critical_col] += self.severity_model.critical_margin_delta
        severity_conf = self.severity_model.base_model.predict_confidence(frame)
        severity_seconds = perf_counter() - start

        start = perf_counter()
        action_details = self.actionability_model.predict_confidence(frame)
        action_raw = action_details.actionable.astype(int).to_numpy()
        actionable = enforce_actionability_constraints(action_raw, issue, self.taxonomy)
        action_seconds = perf_counter() - start

        pred = pd.DataFrame({"feedback_id": frame.feedback_id.astype(str).to_numpy(),
                             "issue_type_id": issue, "severity": severity.astype(str),
                             "actionable": actionable.astype(int)})[PREDICTION_COLUMNS]
        invalid_issue = sorted(set(pred.issue_type_id) - VALID_ISSUE_TYPES)
        invalid_severity = sorted(set(pred.severity) - set(SEVERITIES))
        if invalid_issue or invalid_severity or pred.isna().any().any():
            raise ValueError(f"invalid model outputs: issues={invalid_issue}, severities={invalid_severity}")
        floor_violations = count_policy_floor_violations(pred.severity, issue, self.taxonomy)
        nonactionable = set(self.taxonomy.loc[
            pd.to_numeric(self.taxonomy.is_actionable_category, errors="coerce").eq(0), "issue_type_id"].astype(str))
        action_violations = int(((pred.issue_type_id.isin(nonactionable)) & pred.actionable.ne(0)).sum())
        if floor_violations or action_violations:
            raise ValueError(f"policy violations after enforcement: severity={floor_violations}, actionability={action_violations}")

        diagnostic = pd.DataFrame({
            "feedback_id": pred.feedback_id,
            "created_at": frame.created_at.astype(str), "channel": frame.channel.astype(str),
            "rating": frame.rating.astype(str), "store_id_original": frame.store_id.astype(str),
            "store_id_inferred": frame.get("store_id_inferred", pd.Series([pd.NA]*len(frame))).astype("string"),
            "store_id_resolved": frame.get("store_id_resolved", pd.Series([pd.NA]*len(frame))).astype("string"),
            "store_id_provenance": frame.get("store_id_provenance", pd.Series(["not_resolved"]*len(frame))).astype(str),
            "store_locality_match": frame.get("store_locality_match", pd.Series([""]*len(frame))).astype(str),
            "issue_type_id": pred.issue_type_id,
            "issue_confidence_type": issue_details.confidence_type.astype(str),
            "issue_confidence_value": issue_details.confidence_value.astype(float),
            "issue_class_decision_scores_json": issue_details.class_scores.map(lambda x: json.dumps(x, ensure_ascii=False)),
            "severity": pred.severity,
            "severity_confidence_type": "decision_margin_gap_not_probability",
            "severity_confidence_value": severity_conf.confidence_value.astype(float),
            "severity_class_decision_scores_json": [json.dumps({str(c): float(v) for c, v in zip(severity_classes, row)}) for row in severity_scores],
            "actionable": pred.actionable,
            "action_confidence_type": action_details.confidence_type.astype(str),
            "action_decision_score": action_details.decision_score.astype(float),
            "action_raw_before_constraint": action_raw,
            "severity_critical_margin_delta": float(self.severity_model.critical_margin_delta),
            "severity_floor_violations": 0,
            "actionability_constraint_violations": 0,
        })
        diagnostic.attrs["runtime_seconds"] = {"issue": issue_seconds, "severity": severity_seconds,
                                                 "actionability": action_seconds,
                                                 "total_model_seconds": issue_seconds + severity_seconds + action_seconds}
        pred.attrs["severity_floor_violations"] = floor_violations
        pred.attrs["actionability_constraint_violations"] = action_violations
        return PredictionResult(pred, diagnostic)

    def predict_one(self, feedback: dict | pd.Series | pd.DataFrame) -> dict:
        row = feedback.to_dict() if isinstance(feedback, pd.Series) else feedback
        if isinstance(row, pd.DataFrame):
            if len(row) != 1:
                raise ValueError("predict_one expects exactly one feedback row")
            row = row.iloc[0].to_dict()
        if "feedback_id" not in row or row.get("feedback_id") is None or not str(row.get("feedback_id", "")).strip():
            row["feedback_id"] = "__single__"
        result = self.predict_batch(pd.DataFrame([row]))
        diagnostics = result.diagnostics.iloc[0].to_dict()
        diagnostics = {key: (None if pd.isna(value) else value) for key, value in diagnostics.items()}
        return {**result.predictions.iloc[0].to_dict(), "diagnostics": diagnostics}

    def predict_csv(self, input_path: Path, output_path: Path, diagnostics_path: Path | None = None):
        frame = pd.read_csv(input_path, dtype=str, keep_default_na=False)
        result = self.predict_batch(frame)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        result.predictions.to_csv(output_path, index=False)
        if diagnostics_path is not None:
            diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
            result.diagnostics.to_csv(diagnostics_path, index=False)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data" / "feedback.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "submission" / "R5_predictions.csv")
    parser.add_argument("--diagnostics", type=Path, default=ROOT / "reports" / "classification" / "final" / "prediction_diagnostics.csv")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--no-rebuild-missing", action="store_true")
    parser.add_argument("--rebuild-models", action="store_true",
                        help="force offline rebuild of all three frozen models from public labels")
    args = parser.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    final_dir = ROOT / "reports" / "classification" / "final"
    final_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = ROOT / "backups" / "step6_8"
    previous = args.output
    if previous.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / "baseline_R5_predictions.csv"
        if not backup.exists():
            import shutil
            shutil.copy2(previous, backup)
    started = perf_counter()
    if args.rebuild_models:
        rebuild = rebuild_models(args.data_dir, MODEL_PATHS, only_missing=False)
        engine, _ = PredictionEngine.load(args.data_dir, rebuild_missing=False)
    else:
        engine, rebuild = PredictionEngine.load(args.data_dir, rebuild_missing=not args.no_rebuild_missing)
    result = engine.predict_csv(args.input, args.output, args.diagnostics)
    total = perf_counter() - started
    pred = result.predictions
    feedback = pd.read_csv(args.input, dtype=str, keep_default_na=False, usecols=["feedback_id"])
    exact_ids = pred.feedback_id.tolist() == feedback.feedback_id.tolist()
    if len(pred) != 39769 or pred.feedback_id.duplicated().any() or not exact_ids:
        raise ValueError(f"official output should match all 39,769 feedback IDs in source order; produced {len(pred)} rows")
    runtime = {"wall_seconds_including_model_load": total,
               "model_seconds": result.diagnostics.attrs["runtime_seconds"],
               "records": len(pred), "rows_per_second": len(pred) / max(total, 1e-9),
               "rebuilt_models": rebuild, "deterministic": None}
    # Determinism check on first 256 rows; compare the saved result to a repeat in memory.
    sample = pd.read_csv(args.input, dtype=str, keep_default_na=False, nrows=256)
    repeat = engine.predict_batch(sample).predictions
    expected = pred.iloc[:len(sample)].reset_index(drop=True)
    runtime["deterministic"] = bool(repeat.reset_index(drop=True).equals(expected))
    if not runtime["deterministic"]:
        raise ValueError("repeat prediction check was not deterministic")
    summary = {"scope": "full public feedback set, 39,769 rows; predictions include training records and are not unseen-data evaluation",
               "output_schema": PREDICTION_COLUMNS, "records": len(pred),
               "unique_feedback_ids": int(pred.feedback_id.nunique()), "missing_predictions": int(pred.isna().any(axis=1).sum()),
               "valid_issue_categories": bool(set(pred.issue_type_id).issubset(VALID_ISSUE_TYPES)),
               "valid_severities": bool(set(pred.severity).issubset(set(SEVERITIES))),
               "valid_actionable_values": bool(set(pred.actionable).issubset({0,1})),
               "severity_floor_violations": 0, "actionability_constraint_violations": 0,
               "source_order_ids_match": exact_ids, "runtime": runtime,
               "diagnostic_file": str(args.diagnostics), "prediction_file": str(args.output),
               "previous_prediction_backup": str(backup_dir / "baseline_R5_predictions.csv") if (backup_dir / "baseline_R5_predictions.csv").exists() else None}
    (final_dir / "prediction_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    (final_dir / "runtime.json").write_text(json.dumps(runtime, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
