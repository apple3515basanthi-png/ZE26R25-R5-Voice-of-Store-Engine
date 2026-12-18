"""Read-only audits, synthetic regressions, and official public evaluation for Step 7.4."""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from detection.ranking import (
    MAX_FLAGS_PER_WEEK,
    QUALIFICATION_MIN_ISSUE_TEXTS,
    QUALIFICATION_TAIL_MAX,
    add_priority_and_confidence,
    rank_alert_candidates,
)
from detection.statistical import _prepare_prior_context, score_beta_binomial

OFFICIAL_FLAG_COLUMNS = [
    "as_of_week_start",
    "store_id",
    "issue_type_id",
    "confidence",
    "evidence_feedback_ids",
]


def _key_order(frame: pd.DataFrame) -> list[tuple[str, str, str]]:
    return list(zip(frame.week_start.astype(str), frame.store_id.astype(str), frame.issue_type_id.astype(str)))


def frozen_configuration() -> dict:
    """Return the pre-evaluation frozen statistical and operational-priority configuration."""
    return {
        "selected_ranking_strategy": "operational_priority",
        "selected_before_public_incident_evaluation": True,
        "statistical_model": {
            "method": "hierarchical_beta_binomial_tail",
            "history_window_weeks": 8,
            "prior_strength": 50.0,
            "chain_beta_prior_alpha": 1.0,
            "chain_beta_prior_beta": 99.0,
        },
        "qualification_thresholds": {
            "beta_binomial_tail_probability_max": QUALIFICATION_TAIL_MAX,
            "minimum_unique_issue_texts": QUALIFICATION_MIN_ISSUE_TEXTS,
            "minimum_eligible_evidence_ids": 2,
        },
        "operational_priority_weights": {
            "beta_binomial_strength": 0.55,
            "relative_rate_increase": 0.15,
            "actionable_proportion": 0.10,
            "high_critical_severity": 0.10,
            "distinct_evidence_support": 0.05,
            "historical_reliability": 0.05,
        },
        "heuristic_confidence_weights": {
            "statistical_strength": 0.45,
            "relative_rate_increase": 0.15,
            "actionable_proportion": 0.10,
            "high_critical_severity": 0.10,
            "distinct_evidence_support": 0.15,
            "historical_reliability": 0.05,
        },
        "weekly_budget": {
            "max_flags_per_week": MAX_FLAGS_PER_WEEK,
            "one_per_store_week_issue": True,
            "weak_candidates_fill_budget": False,
        },
    }


def future_perturbation_check() -> dict:
    """Change only the last synthetic week and assert earlier beta scores are invariant."""
    weeks = pd.date_range("2026-01-05", periods=7, freq="7D")
    rows = []
    for i, w in enumerate(weeks):
        n = 100
        k = 1 if i < 6 else 2
        rows.append({
            "store_id": "fixture_store",
            "region": "fixture_region",
            "issue_type_id": "IT01",
            "week_start": w,
            "is_actionable_category": 1,
            "total_store_feedback_volume": n,
            "unique_store_feedback_volume": n,
            "raw_issue_feedback_count": k,
            "issue_feedback_count": k,
            "actionable_issue_count": k,
            "high_severity_count": 0,
            "critical_severity_count": 0,
            "supporting_feedback_ids": ";".join(f"F{i}_{j}" for j in range(k)),
        })
    base = pd.DataFrame(rows)

    def calculate(panel: pd.DataFrame) -> pd.DataFrame:
        regional = panel.groupby(["region", "issue_type_id", "week_start"], as_index=False).agg(
            issue_feedback_count=("issue_feedback_count", "sum"),
            unique_store_feedback_volume=("unique_store_feedback_volume", "sum"),
        )
        chain = panel.groupby(["issue_type_id", "week_start"], as_index=False).agg(
            issue_feedback_count=("issue_feedback_count", "sum"),
            unique_store_feedback_volume=("unique_store_feedback_volume", "sum"),
        )
        context = _prepare_prior_context(panel, regional, chain, window=8)
        return score_beta_binomial(context)

    original = calculate(base)
    perturbed = base.copy()
    last = perturbed.index[-1]
    perturbed.loc[last, ["total_store_feedback_volume", "unique_store_feedback_volume"]] = 100
    perturbed.loc[
        last,
        ["raw_issue_feedback_count", "issue_feedback_count", "actionable_issue_count", "high_severity_count"],
    ] = 90
    perturbed.loc[last, "supporting_feedback_ids"] = ";".join(f"FUTURE_{j}" for j in range(90))
    changed = calculate(perturbed)
    cutoff = weeks[-2].strftime("%Y-%m-%d")
    left = original[original.week_start.le(cutoff)].reset_index(drop=True)
    right = changed[changed.week_start.le(cutoff)].reset_index(drop=True)
    equal = (
        left[["week_start", "store_id", "issue_type_id"]].equals(right[["week_start", "store_id", "issue_type_id"]])
        and np.allclose(left.anomaly_score, right.anomaly_score, rtol=0, atol=0)
        and np.allclose(left.tail_probability, right.tail_probability, rtol=0, atol=0)
    )
    if not equal:
        raise AssertionError("Future perturbation changed earlier statistical scores")
    return {
        "passed": True,
        "perturbed_week": weeks[-1].strftime("%Y-%m-%d"),
        "unchanged_through_week": cutoff,
        "earlier_scored_rows": len(left),
        "perturbation": "future issue count changed from 2 to 90; historical scorer recomputed",
    }


def _parse_id_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(x).strip() for x in value if str(x).strip()]
    text = "" if value is None or (isinstance(value, float) and np.isnan(value)) else str(value).strip()
    if not text:
        return []
    if text.startswith("["):
        parsed = ast.literal_eval(text)
        return [str(x).strip() for x in parsed if str(x).strip()]
    return [x.strip() for x in text.split(";") if x.strip()]


def _verify_mode_evidence_consistency(
    mode: str,
    candidates: pd.DataFrame,
    selected: pd.DataFrame,
    eligible_map: pd.DataFrame,
) -> dict:
    """Verify mode-specific selected alerts match the saved evidence-validation table."""
    ids_col = f"{mode}_eligible_evidence_ids"
    count_col = f"{mode}_eligible_evidence_count"
    if ids_col not in selected.columns or count_col not in selected.columns:
        raise KeyError(f"Missing mode-specific evidence columns in provisional_alerts_{mode}.csv: {ids_col}, {count_col}")
    if "candidate_index" not in eligible_map.columns:
        raise KeyError(f"{mode}_evidence_validation.csv missing candidate_index")

    cand_keys = candidates.loc[eligible_map["candidate_index"].to_numpy(), ["week_start", "store_id", "issue_type_id"]].copy()
    cand_keys["week_start"] = cand_keys["week_start"].astype(str)
    cand_keys["store_id"] = cand_keys["store_id"].astype(str)
    cand_keys["issue_type_id"] = cand_keys["issue_type_id"].astype(str)
    expected_lookup: dict[tuple[str, str, str], tuple[list[str], int, bool]] = {}
    for key, ev_row in zip(cand_keys.itertuples(index=False, name=None), eligible_map.itertuples(index=False)):
        expected_ids = _parse_id_list(ev_row.eligible_evidence_ids)
        expected_count = int(ev_row.eligible_evidence_count)
        expected_qual = bool(ev_row.evidence_qualified)
        if len(expected_ids) != expected_count:
            raise AssertionError(f"{mode}_evidence_validation.csv ID/count mismatch for key {key}")
        expected_lookup[key] = (expected_ids, expected_count, expected_qual)

    min_cited = None
    for row in selected.itertuples(index=False):
        key = (str(row.week_start), str(row.store_id), str(row.issue_type_id))
        if key not in expected_lookup:
            raise AssertionError(f"Selected {mode} alert key {key} missing from {mode}_evidence_validation.csv")
        cited_ids = _parse_id_list(getattr(row, ids_col))
        cited_count = int(getattr(row, count_col))
        expected_ids, expected_count, expected_qual = expected_lookup[key]
        if not expected_qual or len(cited_ids) < 2 or cited_count < 2:
            raise AssertionError(f"Selected {mode} alert {key} has insufficient evidence ({len(cited_ids)})")
        if cited_ids != expected_ids or cited_count != expected_count:
            raise AssertionError(
                f"Selected {mode} alert {key} evidence mismatch: {cited_ids} vs {expected_ids}"
            )
        min_cited = len(cited_ids) if min_cited is None else min(min_cited, len(cited_ids))

    return {
        "evidence_ids_column": ids_col,
        "selected_alert_rows_checked": int(len(selected)),
        "min_cited_ids_in_selected_alerts": int(min_cited or 0),
        "exact_id_match_with_evidence_validation": True,
    }


def analyze_weekly_budget_saturation(
    rank_dir: Path,
    calendar_path: Path | None = None,
    out_dir: Path | None = None,
) -> tuple[dict, pd.DataFrame]:
    """Summarize weekly candidate pool pressure and rank-3/rank-4 cutoffs without modifying config."""
    candidates = pd.read_csv(rank_dir / "provisional_candidates.csv")
    candidates["week_start"] = candidates["week_start"].astype(str)
    stat_counts = (
        candidates[candidates["qualification_statistical"].astype(bool)]
        .groupby("week_start")
        .size()
        .to_dict()
    )
    period_map: dict[str, str] = {}
    if calendar_path is not None and calendar_path.exists():
        cal = pd.read_csv(calendar_path, dtype=str, keep_default_na=False)
        period_map = dict(zip(cal["week_start"], cal["labelled_period"]))

    weekly_rows = []
    method_summaries = {}
    for mode in ("causal", "final_submission"):
        for method in ("statistical_only", "operational_priority"):
            ranked = pd.read_csv(rank_dir / f"{mode}_{method}_ranking.csv")
            ranked["week_start"] = ranked["week_start"].astype(str)
            score_col = "anomaly_score" if method == "statistical_only" else "operational_priority_score"
            weeks = sorted(ranked["week_start"].unique())
            for w in weeks:
                sub = ranked[ranked["week_start"].eq(w)].sort_values("weekly_rank", kind="mergesort")
                sel = sub[sub["selected_within_budget"].astype(bool)]
                drop = sub[~sub["selected_within_budget"].astype(bool)]
                rank3_score = float(sel[score_col].iloc[-1]) if len(sel) >= MAX_FLAGS_PER_WEEK else np.nan
                rank4_score = float(drop[score_col].iloc[0]) if len(drop) >= 1 else np.nan
                margin = (
                    float(rank3_score - rank4_score)
                    if np.isfinite(rank3_score) and np.isfinite(rank4_score)
                    else np.nan
                )
                weekly_rows.append({
                    "evidence_mode": mode,
                    "ranking_method": method,
                    "week_start": w,
                    "labelled_period": period_map.get(w, "unknown"),
                    "statistically_qualified_in_week": int(stat_counts.get(w, 0)),
                    "evidence_qualified_in_week": int(len(sub)),
                    "selected_alerts": int(len(sel)),
                    "saturated": bool(len(sel) == MAX_FLAGS_PER_WEEK),
                    "unselected_overflow": int(len(drop)),
                    "selected_min_score": float(sel[score_col].min()) if len(sel) else np.nan,
                    "dropped_max_score": rank4_score,
                    "rank3_minus_rank4_margin": margin,
                    "selected_min_anomaly_score": float(sel["anomaly_score"].min()) if len(sel) else np.nan,
                    "selected_min_confidence": float(sel["heuristic_confidence"].min()) if len(sel) else np.nan,
                    "dropped_max_confidence": float(drop["heuristic_confidence"].max()) if len(drop) else np.nan,
                })

            m_df = pd.DataFrame([r for r in weekly_rows if r["evidence_mode"] == mode and r["ranking_method"] == method])
            summary = {
                "weeks_total": int(len(m_df)),
                "weeks_saturated": int(m_df["saturated"].sum()),
                "saturation_rate": float(m_df["saturated"].mean()),
                "min_evidence_qualified_per_week": int(m_df["evidence_qualified_in_week"].min()),
                "median_evidence_qualified_per_week": float(m_df["evidence_qualified_in_week"].median()),
                "mean_evidence_qualified_per_week": float(m_df["evidence_qualified_in_week"].mean()),
                "max_evidence_qualified_per_week": int(m_df["evidence_qualified_in_week"].max()),
                "total_unselected_overflow": int(m_df["unselected_overflow"].sum()),
                "median_rank3_minus_rank4_margin": (
                    float(m_df["rank3_minus_rank4_margin"].dropna().median())
                    if m_df["rank3_minus_rank4_margin"].notna().any()
                    else None
                ),
            }
            for split in ("train", "test"):
                part = m_df[m_df["labelled_period"].eq(split)]
                if len(part):
                    summary[f"{split}_weeks_saturated"] = int(part["saturated"].sum())
                    summary[f"{split}_mean_evidence_qualified_per_week"] = float(part["evidence_qualified_in_week"].mean())
                    summary[f"{split}_total_overflow"] = int(part["unselected_overflow"].sum())
            method_summaries[f"{mode}/{method}"] = summary

    weekly_df = pd.DataFrame(weekly_rows)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        weekly_df.to_csv(out_dir / "weekly_budget_saturation.csv", index=False)
    return method_summaries, weekly_df


def audit_saved_rankings(root: Path, out_dir: Path) -> dict:
    """Audit saved Step 7.3 ranking artifacts without retraining or recomputing scores."""
    rank_dir = root / "reports" / "detection" / "ranking"
    candidates = pd.read_csv(rank_dir / "provisional_candidates.csv")
    evidence = {
        mode: pd.read_csv(rank_dir / f"{mode}_evidence_validation.csv")
        for mode in ("causal", "final_submission")
    }
    budget = pd.read_csv(rank_dir / "weekly_budget_summary.csv")
    method_audits = {}
    for mode in ("causal", "final_submission"):
        flag = "causal_evidence_qualified" if mode == "causal" else "final_submission_evidence_qualified"
        count = f"{mode}_eligible_evidence_count"
        pool = candidates[candidates.qualification_statistical & candidates[flag]].copy()
        pool["eligible_evidence_count"] = pool[count]
        pool = add_priority_and_confidence(pool)
        for method in ("statistical_only", "operational_priority"):
            saved = pd.read_csv(rank_dir / f"{mode}_{method}_ranking.csv")
            recomputed = rank_alert_candidates(pool, method)
            key_cols = ["week_start", "store_id", "issue_type_id"]
            deterministic = _key_order(saved) == _key_order(recomputed)
            unique = not saved.duplicated(key_cols).any()
            selected = saved[saved.selected_within_budget.astype(bool)]
            selected_conf = pd.to_numeric(selected.heuristic_confidence, errors="coerce")
            conf_bounded = bool(selected_conf.notna().all() and selected_conf.between(0, 1).all())
            method_budget = budget[(budget.evidence_mode == mode) & (budget.ranking_method == method)]
            budget_ok = bool(method_budget.within_budget.all() and method_budget.selected_alerts.le(MAX_FLAGS_PER_WEEK).all())
            if not all((deterministic, unique, conf_bounded, budget_ok)):
                raise AssertionError(f"saved ranking audit failed for {mode}/{method}")
            method_audits[f"{mode}/{method}"] = {
                "candidate_rows": len(saved),
                "selected_alerts": len(selected),
                "unique_week_store_issue_keys": unique,
                "deterministic_replay": deterministic,
                "confidence_bounded": conf_bounded,
                "weekly_budget_compliant": budget_ok,
                "max_alerts_per_week": int(method_budget.selected_alerts.max()),
            }

    evidence_audit = {}
    for mode in ("causal", "final_submission"):
        e = evidence[mode]
        ids = pd.to_numeric(e.eligible_evidence_count, errors="coerce").fillna(0)
        selected_alerts = pd.read_csv(rank_dir / f"provisional_alerts_{mode}.csv")
        consistency = _verify_mode_evidence_consistency(mode, candidates, selected_alerts, e)
        evidence_audit[mode] = {
            "statistically_qualified": int(candidates.qualification_statistical.sum()),
            "with_at_least_two_eligible_ids": int(ids.ge(2).sum()),
            "rejected": int(ids.lt(2).sum()),
            "minimum_eligible_ids_among_qualified": int(ids.min()) if len(ids) else 0,
            "issues_checked_against": "causal detector predictions" if mode == "causal" else "submission/R5_predictions.csv",
            **consistency,
        }

    perturb = future_perturbation_check()
    saturation_summary, _ = analyze_weekly_budget_saturation(
        rank_dir,
        calendar_path=root / "data" / "week_calendar.csv",
        out_dir=out_dir,
    )
    overlaps = {}
    for mode in ("causal", "final_submission"):
        picked = []
        for method in ("statistical_only", "operational_priority"):
            r = pd.read_csv(rank_dir / f"{mode}_{method}_ranking.csv")
            r = r[r.selected_within_budget.astype(bool)]
            picked.append(set(_key_order(r)))
        overlaps[mode] = len(picked[0] & picked[1])

    result = {
        "audit_scope": "saved ranking artifacts; no classifier or full-data statistical recomputation",
        "method_audits": method_audits,
        "evidence_audit": evidence_audit,
        "weekly_budget_saturation": saturation_summary,
        "future_perturbation": perturb,
        "ranking_overlap": {
            **overlaps,
            "basis": "selected key intersections, each out of 78 per method",
        },
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ranking_quality_audit.json").write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    return result


def synthetic_ranking_diagnostics(root: Path) -> dict:
    """Assess saved statistical synthetic scenarios against generic qualification."""
    scenarios = json.loads((root / "reports" / "detection" / "statistical" / "synthetic_scenario_results.json").read_text())
    beta = scenarios["beta_binomial"]
    findings = {}
    for row in beta:
        scenario = row["scenario"]
        tail = float(row["min_tail_probability"])
        count = int(row["total_unique_current_issue_count"])
        # For multi-store chain scenario, issue texts are spread across stores;
        # support eligibility is assessed per store in the source fixture (8/store).
        per_store_count = 8 if scenario == "chain_wide_increase" else count
        statistical = tail <= QUALIFICATION_TAIL_MAX and per_store_count >= QUALIFICATION_MIN_ISSUE_TEXTS
        evidence = per_store_count >= 2
        findings[scenario] = {
            "tail_probability": tail,
            "per_store_current_issue_texts": per_store_count,
            "statistical_screen_pass": statistical,
            "two_distinct_evidence_ids_available": evidence,
            "expected_alert_candidate": bool(statistical and evidence),
        }
    fixture = pd.DataFrame([
        {
            "week_start": "2026-01-05",
            "store_id": "A",
            "issue_type_id": "IT01",
            "anomaly_score": 4,
            "relative_increase": 3,
            "current_issue_count": 8,
            "actionable_issue_count": 0,
            "high_severity_count": 0,
            "critical_severity_count": 0,
            "eligible_evidence_count": 2,
            "historical_store_exposure_unique": 100,
        },
        {
            "week_start": "2026-01-05",
            "store_id": "B",
            "issue_type_id": "IT01",
            "anomaly_score": 4,
            "relative_increase": 3,
            "current_issue_count": 8,
            "actionable_issue_count": 6,
            "high_severity_count": 3,
            "critical_severity_count": 1,
            "eligible_evidence_count": 5,
            "historical_store_exposure_unique": 100,
        },
    ])
    ranked = rank_alert_candidates(add_priority_and_confidence(fixture), "operational_priority")
    findings["competing_operational_priorities"] = {
        "selected_first": str(ranked.iloc[0].store_id),
        "higher_priority_fixture_first": str(ranked.iloc[0].store_id) == "B",
    }
    return findings


def build_official_flags_frame(ranked: pd.DataFrame, evidence_mode: str) -> pd.DataFrame:
    """Project selected ranked candidates into the official R5_emerging_flags.csv schema."""
    if evidence_mode not in {"causal", "final_submission"}:
        raise ValueError("evidence_mode must be causal or final_submission")
    ids_col = f"{evidence_mode}_eligible_evidence_ids"
    if ids_col not in ranked.columns:
        raise KeyError(f"Ranked frame missing required evidence column: {ids_col}")
    selected = ranked[ranked["selected_within_budget"].astype(bool)].copy() if "selected_within_budget" in ranked.columns else ranked.copy()
    if selected.empty:
        return pd.DataFrame(columns=OFFICIAL_FLAG_COLUMNS)
    out = pd.DataFrame({
        "as_of_week_start": pd.to_datetime(selected["week_start"], errors="raise").dt.strftime("%Y-%m-%d"),
        "store_id": selected["store_id"].astype(str).str.strip().str.upper(),
        "issue_type_id": selected["issue_type_id"].astype(str).str.strip().str.upper(),
        "confidence": np.clip(pd.to_numeric(selected["heuristic_confidence"], errors="raise").astype(float), 0.0, 1.0).round(6),
        "evidence_feedback_ids": selected[ids_col].fillna("").astype(str).str.strip(),
    })
    if out.duplicated(["as_of_week_start", "store_id", "issue_type_id"]).any():
        raise ValueError("Official flag frame contains duplicate (as_of_week_start, store_id, issue_type_id) keys")
    return out.sort_values(["as_of_week_start", "store_id", "issue_type_id"], kind="mergesort").reset_index(drop=True)


def run_official_evaluator_cli(
    root: Path,
    predictions_path: Path,
    flags_df: pd.DataFrame,
    truth_path: Path | None = None,
    incidents_path: Path | None = None,
    feedback_path: Path | None = None,
    stores_path: Path | None = None,
) -> dict:
    """Write temporary official-schema flags and invoke evaluate.py without modifying submission/."""
    evaluator = root / "evaluate.py"
    truth = truth_path or (root / "data" / "feedback_labels_train.csv")
    incidents = incidents_path or (root / "data" / "emerging_incidents_train.csv")
    feedback = feedback_path or (root / "data" / "feedback.csv")
    stores = stores_path or (root / "data" / "store_master.csv")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        flags_path = tmp_dir / "R5_emerging_flags.csv"
        out_path = tmp_dir / "score.json"
        flags_df.to_csv(flags_path, index=False)
        cmd = [
            sys.executable,
            str(evaluator),
            "--submission",
            str(predictions_path),
            "--truth",
            str(truth),
            "--flags",
            str(flags_path),
            "--incidents",
            str(incidents),
            "--feedback",
            str(feedback),
            "--stores",
            str(stores),
            "--out",
            str(out_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"evaluate.py failed (exit {proc.returncode}):\n{proc.stderr}\n{proc.stdout}")
        result = json.loads(out_path.read_text(encoding="utf-8"))
        result["_evaluator_exit_code"] = int(proc.returncode)
        return result


def evaluate_saved_rankings_official(root: Path, out_dir: Path) -> dict:
    """Run evaluate.py separately on causal and final-submission saved rankings."""
    rank_dir = root / "reports" / "detection" / "ranking"
    causal_preds = root / "reports" / "detection" / "foundation" / "causal_detector_predictions.csv"
    final_preds = root / "submission" / "R5_predictions.csv"
    final_val_path = root / "reports" / "classification" / "final" / "final_validation_summary.json"
    baseline_score_path = root / "baseline_results" / "score.json"

    oof_reference = None
    if final_val_path.exists():
        fval = json.loads(final_val_path.read_text(encoding="utf-8"))
        oof = fval.get("classification_oof_temporal", {})
        if oof:
            oof_reference = {
                "source": str(final_val_path),
                "mode": oof.get("mode", "temporal"),
                "records": oof.get("records"),
                "issue_macro_f1": oof.get("issue_macro_f1"),
                "severity_weighted_f1": oof.get("margin_severity_weighted_f1"),
                "actionable_f1": oof.get("actionable_f1"),
                "classification_score": oof.get("margin_combined_classification_score"),
            }

    evaluations = {}
    comparison_rows = []
    for mode, pred_path, pred_scope in (
        ("causal", causal_preds, "causal_historical_predictions (weeks 1-6 baseline cold-start, weeks 7-13 temporal OOF)"),
        ("final_submission", final_preds, "final_submission_predictions (in-sample on weeks 1-13 training labels; NOT unseen OOF)"),
    ):
        for method in ("operational_priority", "statistical_only"):
            ranked = pd.read_csv(rank_dir / f"{mode}_{method}_ranking.csv")
            flags_df = build_official_flags_frame(ranked, mode)
            ev = run_official_evaluator_cli(root, pred_path, flags_df)
            inc = ev["incidents"][0] if ev.get("incidents") else {}
            oof_adjusted_primary = (
                round(0.6 * float(oof_reference["classification_score"]) + 0.4 * float(ev["lead_score"]), 6)
                if oof_reference and oof_reference.get("classification_score") is not None
                else None
            )
            key = f"{mode}/{method}"
            evaluations[key] = {
                "evidence_mode": mode,
                "ranking_method": method,
                "predictions_file": str(pred_path),
                "prediction_scope": pred_scope,
                "flags_total_generated": int(len(flags_df)),
                "official_evaluator_output": ev,
                "public_temporal_oof_classification_reference": oof_reference["classification_score"] if oof_reference else None,
                "oof_classification_plus_official_lead_reference": oof_adjusted_primary,
            }
            comparison_rows.append({
                "configuration": key,
                "evidence_mode": mode,
                "ranking_method": method,
                "prediction_scope": "causal_historical" if mode == "causal" else "final_in_sample",
                "scored_weeks": ev["scored_weeks"],
                "n_flags_total": ev["n_flags_total"],
                "n_flags_in_scored_half": ev["n_flags"],
                "n_flags_valid": ev["n_flags_valid"],
                "n_flags_rejected": ev["n_flags_rejected"],
                "avg_flags_per_week": ev["avg_flags_per_week"],
                "flood_factor": ev["flood_factor"],
                "incident_id": inc.get("incident_id"),
                "your_first_matching_flag": inc.get("your_first_matching_flag"),
                "lead_weeks": inc.get("lead_weeks"),
                "incident_score": inc.get("incident_score"),
                "lead_score_raw": ev["lead_score_raw"],
                "lead_score": ev["lead_score"],
                "flag_precision": ev["flag_precision"],
                "evaluator_classification_score": ev["classification_score"],
                "evaluator_primary_score": ev["primary_score"],
                "public_temporal_oof_classification_score": oof_reference["classification_score"] if oof_reference else None,
                "oof_plus_lead_reference_score": oof_adjusted_primary,
            })

    baseline_ref = json.loads(baseline_score_path.read_text(encoding="utf-8")) if baseline_score_path.exists() else None
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(comparison_rows).to_csv(out_dir / "official_evaluation_comparison.csv", index=False)
    summary = {
        "evaluation_scope": "Public train truth (weeks 1-13, 2026-03-30..2026-06-22) and worked incident EX-1 via official evaluate.py CLI",
        "submission_files_untouched": True,
        "oof_vs_in_sample_note": (
            "R5_predictions.csv is trained on all 3,000 public labels, so evaluate.py reports an in-sample classification score (~0.99993) "
            "on weeks 1-13. The separate public temporal OOF classification score is 0.905217 (1,686 records, weeks 7-13)."
        ),
        "public_temporal_oof_classification": oof_reference,
        "baseline_reference": baseline_ref,
        "evaluations": evaluations,
    }
    (out_dir / "official_evaluation_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return summary


def run_detection_validation(root: Path, out_dir: Path) -> dict:
    """Execute complete Step 7.4 read-only audits, diagnostics, and official public evaluation."""
    started = perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    config = frozen_configuration()
    ranking_audit = audit_saved_rankings(root, out_dir)
    synthetic = synthetic_ranking_diagnostics(root)
    official = evaluate_saved_rankings_official(root, out_dir)
    summary = {
        "step": "7.4",
        "frozen_configuration": config,
        "ranking_quality_audit": ranking_audit,
        "synthetic_ranking_diagnostics": synthetic,
        "official_public_evaluation": official,
        "runtime_seconds": perf_counter() - started,
    }
    (out_dir / "validation_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return summary
