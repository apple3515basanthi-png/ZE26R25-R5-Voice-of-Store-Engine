"""Standalone causal official emerging-issue detector CLI (Step 7.5).

Usage (official re-run interface):
    python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}

Reads all required reference datasets from the directory containing --feedback,
never touches future feedback or hidden labels, never reads submission/ or
reports/, and runs offline from a fresh repository checkout.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from actionability_classifier import ActionabilityClassifier, enforce_actionability_constraints
from detection.cold_start import label_cold_start
from detection.foundation import (
    _calendar,
    aggregate_weekly_as_of,
    filter_as_of_week,
    region_and_chain_history,
    week_start_for_dates,
)
from detection.ranking import (
    MAX_FLAGS_PER_WEEK,
    QUALIFICATION_MIN_ISSUE_TEXTS,
    QUALIFICATION_TAIL_MAX,
    add_priority_and_confidence,
    rank_alert_candidates,
    validate_candidate_evidence,
)
from detection.statistical import _prepare_prior_context, score_beta_binomial
from issue_classifier import IssueTypeClassifier
from preprocessing.data import load_feedback, load_labels, load_stores
from severity_classifier import SeverityClassifier, enforce_policy_floors
from validation.splits import FOLD_SPECS

OFFICIAL_FLAG_COLUMNS = [
    "as_of_week_start",
    "store_id",
    "issue_type_id",
    "confidence",
    "evidence_feedback_ids",
]


def normalize_as_of_monday(as_of: str | pd.Timestamp) -> pd.Timestamp:
    """Normalize any YYYY-MM-DD date in a week to that week's Monday 00:00."""
    ts = pd.Timestamp(as_of).normalize()
    return (ts - pd.Timedelta(days=ts.weekday())).normalize()


def _fit_predict_fold_shared(
    train: pd.DataFrame,
    target: pd.DataFrame,
    taxonomy: pd.DataFrame,
    prediction_source: str,
) -> pd.DataFrame:
    """Fit frozen issue/severity/actionability classifiers once using shared sparse matrices."""
    issues = IssueTypeClassifier(
        feature_set="word_char_context",
        model_type="linear_svm",
        C=1.0,
        class_weight="balanced",
        random_state=20261217,
        max_iter=1800,
    )
    issues.fit(train, train.issue_type_id.astype(str))
    X_train = issues.feature_pipeline_.transform(train)
    X_target = issues.feature_pipeline_.transform(target)
    issue_pred = issues.estimator_.predict(X_target).astype(str)

    y_sev = train.severity.astype(str)
    if y_sev.nunique() >= 2:
        severity = SeverityClassifier(C=1.0, class_weight=None, random_state=20261217, use_issue_features=False)
        severity.fit_matrix(X_train, y_sev)
        if "critical" in set(severity.classes_.astype(str)):
            scores = np.asarray(severity.estimator_.decision_function(X_target), dtype=float)
            if scores.ndim == 1:
                sev_raw = severity.estimator_.predict(X_target).astype(str)
            else:
                crit_idx = int(np.flatnonzero(severity.classes_ == "critical")[0])
                scores[:, crit_idx] += 0.10
                sev_raw = severity.classes_[np.argmax(scores, axis=1)].astype(str)
            severity_pred = enforce_policy_floors(sev_raw, issue_pred, taxonomy)
        else:
            severity_pred = enforce_policy_floors(severity.estimator_.predict(X_target).astype(str), issue_pred, taxonomy)
    else:
        only_sev = str(y_sev.iloc[0]) if len(y_sev) else "low"
        severity_pred = enforce_policy_floors(np.repeat(only_sev, len(target)), issue_pred, taxonomy)

    y_act = pd.to_numeric(train.actionable, errors="raise").astype(int)
    if y_act.nunique() >= 2:
        action = ActionabilityClassifier(C=1.0, class_weight=None, random_state=20261217, use_stacked_features=False)
        action.fit_matrix(X_train, y_act)
        action_raw = action.predict_matrix(X_target)
    else:
        only_act = int(y_act.iloc[0]) if len(y_act) else 0
        action_raw = np.repeat(only_act, len(target)).astype(int)
    action_pred = enforce_actionability_constraints(action_raw, issue_pred, taxonomy)

    return pd.DataFrame({
        "feedback_id": target.feedback_id.astype(str).to_numpy(),
        "issue_type_id": issue_pred,
        "severity": severity_pred,
        "actionable": action_pred.astype(int),
        "prediction_source": prediction_source,
    })


def _predict_causally_as_of(
    fb: pd.DataFrame,
    labels: pd.DataFrame,
    calendar: pd.DataFrame,
    taxonomy: pd.DataFrame,
) -> pd.DataFrame:
    """Predict all as-of feedback rows using strictly past training labels only."""
    if fb.empty:
        return pd.DataFrame(columns=["feedback_id", "issue_type_id", "severity", "actionable", "prediction_source"])

    tax_index = taxonomy.set_index("issue_type_id")
    frame = fb.copy()
    frame["created_at"] = pd.to_datetime(frame["created_at"], errors="raise")
    frame["week_start"] = week_start_for_dates(frame["created_at"])
    cal_cols = ["week_start", "week_index"] + (["labelled_period"] if "labelled_period" in calendar.columns else [])
    frame = frame.merge(calendar[cal_cols], on="week_start", how="left", validate="many_to_one")
    if frame["week_index"].isna().any():
        raise ValueError("as-of feedback timestamps do not align to week_calendar.csv")
    frame["week_index"] = frame["week_index"].astype(int)

    # Restrict labels strictly to feedback already observed as-of cutoff (and train period when labeled).
    public = labels.merge(frame, on="feedback_id", how="inner", suffixes=("", "_fb"), validate="one_to_one")
    if "labelled_period" in public.columns:
        public = public[public["labelled_period"].eq("train")].copy()

    predictions: list[pd.DataFrame] = []
    assigned_ids: set[str] = set()

    if not public.empty and int(frame["week_index"].max()) >= min(int(s["valid_start_week"]) for s in FOLD_SPECS):
        for spec in FOLD_SPECS:
            target = frame[frame["week_index"].between(int(spec["valid_start_week"]), int(spec["valid_end_week"]))].copy()
            if target.empty:
                continue
            train = public[public["week_index"].le(int(spec["train_end_week"]))].copy()
            if train.empty or train["issue_type_id"].nunique() < 2:
                continue
            if not train["created_at"].max() < target["created_at"].min():
                raise ValueError(f"noncausal overlap in {spec['fold_id']}")
            part = _fit_predict_fold_shared(train, target, taxonomy, f"causal_{spec['fold_id']}")
            predictions.append(part)
            assigned_ids.update(part["feedback_id"].astype(str))

        max_train_week = int(public["week_index"].max())
        post_train = frame[frame["week_index"].gt(max_train_week) & ~frame["feedback_id"].astype(str).isin(assigned_ids)].copy()
        if not post_train.empty and public["issue_type_id"].nunique() >= 2:
            if not public["created_at"].max() < post_train["created_at"].min():
                raise ValueError("noncausal overlap between public training labels and post-training weeks")
            part = _fit_predict_fold_shared(public, post_train, taxonomy, "causal_post_training")
            predictions.append(part)
            assigned_ids.update(part["feedback_id"].astype(str))

    cold_rows = frame[~frame["feedback_id"].astype(str).isin(assigned_ids)].copy()
    if not cold_rows.empty:
        cold = label_cold_start(cold_rows, tax_index)
        predictions.append(
            cold[["feedback_id", "issue_type_id", "severity", "actionable"]].assign(
                prediction_source="official_keyword_baseline_cold_start"
            )
        )

    result = pd.concat(predictions, ignore_index=True)
    if result["feedback_id"].duplicated().any() or set(result["feedback_id"].astype(str)) != set(frame["feedback_id"].astype(str)):
        raise ValueError("causal predictions must cover every as-of feedback ID exactly once")
    return result


def detect_flags(
    feedback_path: Path,
    as_of: str | pd.Timestamp | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Run the causal emerging-issue detector using only files in feedback_path.parent."""
    started = perf_counter()
    fb_path = Path(feedback_path).resolve()
    data_dir = fb_path.parent
    for required_name in ("store_master.csv", "issue_taxonomy.csv", "week_calendar.csv", "feedback_labels_train.csv"):
        if not (data_dir / required_name).exists():
            raise FileNotFoundError(f"Missing required reference file in {data_dir}: {required_name}")

    stores = load_stores(data_dir / "store_master.csv")
    fb_all = load_feedback(fb_path, data_dir / "store_master.csv")
    calendar = _calendar(pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False))
    taxonomy = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    labels = load_labels(data_dir / "feedback_labels_train.csv")

    if as_of is not None:
        monday = normalize_as_of_monday(as_of)
        cal_weeks = set(calendar["week_start"].dt.normalize())
        if monday not in cal_weeks:
            return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
                "as_of_week_start": monday.strftime("%Y-%m-%d"),
                "feedback_rows_used": 0,
                "flags_emitted": 0,
                "note": "requested as-of week is outside week_calendar.csv; returning empty flags",
                "runtime_seconds": perf_counter() - started,
            }
        fb = filter_as_of_week(fb_all, monday)
        cal_scope = calendar[calendar["week_start"].le(monday)].copy()
        emit_weeks = {monday.strftime("%Y-%m-%d")}
    else:
        monday = None
        fb = fb_all.copy()
        cal_scope = calendar.copy()
        emit_weeks = set(calendar["week_start"].dt.strftime("%Y-%m-%d"))

    if fb.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
            "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
            "feedback_rows_used": 0,
            "flags_emitted": 0,
            "note": "no feedback rows up to requested cutoff; returning empty flags",
            "runtime_seconds": perf_counter() - started,
        }

    causal_preds = _predict_causally_as_of(fb, labels, cal_scope, taxonomy)
    pred_cols = causal_preds[["feedback_id", "issue_type_id", "severity", "actionable"]]
    weekly, _ = aggregate_weekly_as_of(
        fb,
        pred_cols,
        cal_scope,
        stores,
        taxonomy,
        as_of_week_start=monday,
    )
    regional, chain = region_and_chain_history(
        weekly,
        window_weeks=8,
        taxonomy=taxonomy,
        as_of_week_start=monday,
    )
    context = _prepare_prior_context(weekly, regional, chain, window=8)
    operational = context[context["is_actionable_category"].eq(1)].copy()
    if operational.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
            "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
            "feedback_rows_used": int(len(fb)),
            "flags_emitted": 0,
            "runtime_seconds": perf_counter() - started,
        }

    scored = score_beta_binomial(operational)
    scored["week_start"] = pd.to_datetime(scored["week_start"], errors="raise").dt.strftime("%Y-%m-%d")
    scored = scored[scored["week_start"].isin(emit_weeks)].copy()

    qualified = scored[
        pd.to_numeric(scored["tail_probability"], errors="coerce").le(QUALIFICATION_TAIL_MAX)
        & pd.to_numeric(scored["current_issue_count"], errors="coerce").ge(QUALIFICATION_MIN_ISSUE_TEXTS)
    ].copy()
    if qualified.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
            "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
            "feedback_rows_used": int(len(fb)),
            "flags_emitted": 0,
            "runtime_seconds": perf_counter() - started,
        }

    # Restrict the lookup DataFrame to supporting feedback IDs in scope for fast evidence checks.
    needed_ids = {
        part.strip().upper()
        for raw in qualified["supporting_feedback_ids"].fillna("")
        for part in str(raw).replace(",", ";").split(";")
        if part.strip()
    }
    fb_ev = fb[fb["feedback_id"].astype(str).str.upper().isin(needed_ids)].copy()
    fb_ev["created_at"] = pd.to_datetime(fb_ev["created_at"], errors="raise")
    fb_ev["week_start"] = week_start_for_dates(fb_ev["created_at"]).dt.strftime("%Y-%m-%d")
    causal_map = dict(zip(pred_cols["feedback_id"].astype(str).str.upper(), pred_cols["issue_type_id"].astype(str)))

    evidence_results = [
        validate_candidate_evidence(row, fb_ev, causal_map, stores)
        for row in qualified.to_dict("records")
    ]
    ev_df = pd.DataFrame(evidence_results, index=qualified.index)
    qualified["eligible_evidence_ids"] = ev_df["eligible_evidence_ids"].map(lambda ids: ";".join(ids))
    qualified["eligible_evidence_count"] = ev_df["eligible_evidence_count"].astype(int)
    qualified["evidence_qualified"] = ev_df["evidence_qualified"].astype(bool)

    pool = qualified[qualified["evidence_qualified"]].copy()
    if pool.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
            "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
            "feedback_rows_used": int(len(fb)),
            "flags_emitted": 0,
            "runtime_seconds": perf_counter() - started,
        }

    pool = add_priority_and_confidence(pool)
    ranked = rank_alert_candidates(pool, "operational_priority", max_per_week=MAX_FLAGS_PER_WEEK)
    selected = ranked[ranked["selected_within_budget"].astype(bool)].copy()
    if selected.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS), {
            "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
            "feedback_rows_used": int(len(fb)),
            "flags_emitted": 0,
            "runtime_seconds": perf_counter() - started,
        }

    flags = pd.DataFrame({
        "as_of_week_start": pd.to_datetime(selected["week_start"], errors="raise").dt.strftime("%Y-%m-%d"),
        "store_id": selected["store_id"].astype(str).str.strip().str.upper(),
        "issue_type_id": selected["issue_type_id"].astype(str).str.strip().str.upper(),
        "confidence": np.clip(pd.to_numeric(selected["heuristic_confidence"], errors="raise").astype(float), 0.0, 1.0).round(6),
        "evidence_feedback_ids": selected["eligible_evidence_ids"].astype(str),
    })
    flags = flags.sort_values(
        ["as_of_week_start", "store_id", "issue_type_id"],
        kind="mergesort",
    ).reset_index(drop=True)
    return flags, {
        "as_of_week_start": monday.strftime("%Y-%m-%d") if monday is not None else "all",
        "feedback_rows_used": int(len(fb)),
        "statistically_qualified_candidates": int(len(qualified)),
        "evidence_qualified_candidates": int(len(pool)),
        "flags_emitted": int(len(flags)),
        "runtime_seconds": perf_counter() - started,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="RT-05 standalone causal emerging-issue detector")
    parser.add_argument("--feedback", type=Path, required=True, help="Path to feedback.csv")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--as-of", dest="as_of", default=None, help="YYYY-MM-DD date inside the week to flag")
    group.add_argument("--all-weeks", action="store_true", help="Generate causal flags across all calendar weeks")
    parser.add_argument("--out", type=Path, required=True, help="Output flags CSV path")
    args = parser.parse_args()

    flags, meta = detect_flags(args.feedback, as_of=args.as_of)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    flags.to_csv(out_path, index=False)
    print(
        f"as-of {meta['as_of_week_start']}: wrote {out_path} "
        f"({meta['flags_emitted']} flags, {meta['feedback_rows_used']} rows used, {meta['runtime_seconds']:.2f}s)"
    )


if __name__ == "__main__":
    main()
