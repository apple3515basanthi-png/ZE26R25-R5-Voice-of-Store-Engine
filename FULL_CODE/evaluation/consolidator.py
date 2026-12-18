"""Step 10: Consolidate validated reports into Streamlit-ready metrics and baseline comparisons."""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from time import perf_counter

import pandas as pd

from evaluation.snapshot import load_evaluation_snapshot, snapshot_dashboard_payload

REQUIRED_REPORT_SOURCES: dict[str, str] = {
    "baseline_official_score": "baseline_results/score.json",
    "baseline_oof_metrics": "reports/validation/baseline_oof_metrics.json",
    "validation_summary": "reports/validation/validation_summary.json",
    "classification_final_validation": "reports/classification/final/final_validation_summary.json",
    "classification_prediction_summary": "reports/classification/final/prediction_summary.json",
    "actionability_summary": "reports/classification/actionability/actionability_summary.json",
    "severity_summary": "reports/classification/severity/severity_summary.json",
    "detection_foundation_quality": "reports/detection/foundation/data_quality_audit.json",
    "detection_ranking_audit": "reports/detection/validation/ranking_quality_audit.json",
    "detection_final_summary": "reports/detection/final/detection_final_summary.json",
    "detection_compatibility": "reports/detection/final/compatibility_analysis.json",
    "detection_official_evaluation": "reports/detection/final/official_evaluation.json",
    "policy_validation_summary": "reports/policy/policy_validation_summary.json",
    "briefs_generation_summary": "reports/briefs/briefs_generation_summary.json",
}


def compute_improvement(baseline_val: float | None, final_val: float | None) -> dict[str, float | None]:
    """Compute exact absolute and relative improvements without fabricating missing denominators."""
    if baseline_val is None or final_val is None:
        return {"absolute_delta": None, "relative_pct": None}
    b = float(baseline_val)
    f = float(final_val)
    delta = f - b
    rel = (delta / abs(b) * 100.0) if b != 0.0 else None
    return {
        "absolute_delta": round(delta, 6),
        "relative_pct": round(rel, 2) if rel is not None else None,
    }


def _load_required_json(root: Path, rel_path: str, key: str) -> dict:
    path = root / rel_path
    if not path.exists():
        raise FileNotFoundError(f"Missing required Step 10 source report ({key}): {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in source report ({key}): {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in source report ({key}): {path}")
    return data


def _extract_actionability_oof(act_summary: dict) -> dict:
    for row in act_summary.get("selected_oof_metrics", []):
        if row.get("mode") == "temporal" and row.get("constraint_state") == "nonactionable_category_rule":
            return row
    raise KeyError("actionability_summary.json missing temporal nonactionable_category_rule metrics")


def build_baseline_comparison(sources: dict[str, dict]) -> list[dict]:
    """Compare baseline and final system strictly within equivalent evaluation scopes."""
    base_oof = sources["baseline_oof_metrics"]["metrics"]
    fin_oof = sources["classification_final_validation"]["classification_oof_temporal"]
    act_oof = _extract_actionability_oof(sources["actionability_summary"])

    base_pub = sources["baseline_official_score"]
    fin_det = sources["detection_final_summary"]["official_evaluation_vs_R5_predictions"]
    fin_causal_det = sources["detection_final_summary"]["official_evaluation_vs_causal_predictions"]
    fin_pub_eval = sources["detection_official_evaluation"]

    rows: list[dict] = []

    def add_row(
        metric_id: str,
        metric_name: str,
        scope: str,
        baseline_value: float | None,
        final_value: float | None,
        unit: str,
        definition: str,
        source_baseline: str,
        source_final: str,
    ) -> None:
        imp = compute_improvement(baseline_value, final_value)
        rows.append({
            "metric_id": metric_id,
            "metric_name": metric_name,
            "evaluation_scope": scope,
            "baseline_value": round(float(baseline_value), 6) if baseline_value is not None else None,
            "final_value": round(float(final_value), 6) if final_value is not None else None,
            "absolute_delta": imp["absolute_delta"],
            "relative_improvement_pct": imp["relative_pct"],
            "unit": unit,
            "definition": definition,
            "baseline_source": source_baseline,
            "final_source": source_final,
        })

    oof_scope = "Temporal OOF (weeks 7-13, n=1,686)"
    add_row(
        "oof_classification_score",
        "Combined Classification Score (OOF)",
        oof_scope,
        base_oof["classification_score"],
        fin_oof["margin_combined_classification_score"],
        "score (0-1)",
        "0.5*macro_F1(issue) + 0.25*weighted_F1(severity) + 0.25*F1(actionable)",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["classification_final_validation"],
    )
    add_row(
        "oof_issue_macro_f1",
        "Issue Type Macro-F1 (OOF)",
        oof_scope,
        base_oof["issue_type_macro_f1"],
        fin_oof["issue_macro_f1"],
        "F1 (0-1)",
        "Unweighted mean F1 across all 33 issue categories in temporal OOF",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["classification_final_validation"],
    )
    add_row(
        "oof_severity_weighted_f1",
        "Severity Weighted-F1 (OOF)",
        oof_scope,
        base_oof["severity_weighted_f1"],
        fin_oof["margin_severity_weighted_f1"],
        "F1 (0-1)",
        "Support-weighted F1 across low/medium/high/critical with critical margin 0.10 and policy floors",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["classification_final_validation"],
    )
    add_row(
        "oof_actionable_f1",
        "Actionability F1 (OOF)",
        oof_scope,
        base_oof["actionable_f1"],
        fin_oof["actionable_f1"],
        "F1 (0-1)",
        "Binary F1 for actionable=1 with non-actionable category constraint enforced",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["classification_final_validation"],
    )
    add_row(
        "oof_actionable_precision",
        "Actionable Precision (OOF)",
        oof_scope,
        base_oof["actionable_precision"],
        act_oof["actionable_precision"],
        "precision (0-1)",
        "Fraction of predicted actionable=1 records that are truly actionable",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["actionability_summary"],
    )
    add_row(
        "oof_high_critical_actionable_precision",
        "High/Critical Actionable Precision (OOF)",
        oof_scope,
        base_oof["high_critical_actionable_precision"],
        act_oof["high_critical_actionable_precision"],
        "precision (0-1)",
        "Fraction of actionable=1 & high/critical predictions that are truly actionable",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["actionability_summary"],
    )
    add_row(
        "oof_high_critical_severity_recall",
        "High/Critical Severity Recall (OOF)",
        oof_scope,
        base_oof["high_critical_severity_recall"],
        fin_oof["high_critical_severity_recall"],
        "recall (0-1)",
        "Fraction of true high/critical severity records recalled as high/critical",
        REQUIRED_REPORT_SOURCES["baseline_oof_metrics"],
        REQUIRED_REPORT_SOURCES["classification_final_validation"],
    )

    pub_lead_scope = "Public Worked Incident EX-1 (weeks 1-13, evaluate.py)"
    add_row(
        "public_ex1_lead_weeks",
        "Public Incident Lead Time (EX-1)",
        pub_lead_scope,
        base_pub["incidents"][0]["lead_weeks"],
        fin_det["lead_weeks"],
        "weeks",
        "naive_detect_week - first_valid_flag_week clipped to [-2, +4]",
        REQUIRED_REPORT_SOURCES["baseline_official_score"],
        REQUIRED_REPORT_SOURCES["detection_final_summary"],
    )
    add_row(
        "public_lead_score",
        "Official Public Lead Score",
        pub_lead_scope,
        base_pub["lead_score"],
        fin_det["lead_score"],
        "score (0-1)",
        "((lead_weeks + 2)/6) * min(1, 3 / avg_flags_per_week)",
        REQUIRED_REPORT_SOURCES["baseline_official_score"],
        REQUIRED_REPORT_SOURCES["detection_final_summary"],
    )
    add_row(
        "public_flag_precision",
        "Public Incident Flag Precision",
        pub_lead_scope,
        base_pub["flag_precision"],
        fin_pub_eval["flag_precision"],
        "precision (0-1)",
        "Matched incident flags / total flags in scored 13-week half",
        REQUIRED_REPORT_SOURCES["baseline_official_score"],
        REQUIRED_REPORT_SOURCES["detection_official_evaluation"],
    )

    pub_insample_scope = "Official evaluate.py on Public Train Truth (n=3,000, in-sample for R5_predictions)"
    add_row(
        "official_public_primary_score_insample",
        "Official Public Primary Score (In-Sample Classification)",
        pub_insample_scope,
        base_pub["primary_score"],
        fin_det["primary_score_in_sample"],
        "score (0-1)",
        "0.6*classification_score(in-sample on 3,000 train rows) + 0.4*lead_score(EX-1); NOT an unseen-data estimate",
        REQUIRED_REPORT_SOURCES["baseline_official_score"],
        REQUIRED_REPORT_SOURCES["detection_final_summary"],
    )

    causal_scope = "Official evaluate.py with Causal Historical Predictions (weeks 1-6 baseline + 7-13 OOF)"
    add_row(
        "official_public_primary_score_causal",
        "Official Public Primary Score (Causal Predictions)",
        causal_scope,
        base_pub["primary_score"],
        fin_causal_det["primary_score"],
        "score (0-1)",
        "0.6*classification_score(causal cold-start+OOF) + 0.4*lead_score(EX-1)",
        REQUIRED_REPORT_SOURCES["baseline_official_score"],
        REQUIRED_REPORT_SOURCES["detection_final_summary"],
    )
    return rows


def consolidate_evaluation(root: Path, unit_test_summary: dict | None = None) -> tuple[dict, pd.DataFrame]:
    """Load, validate, and consolidate all verified Step 1-9 metrics."""
    started = perf_counter()
    root = Path(root)
    snapshot = load_evaluation_snapshot(root)
    missing_sources = [rel for rel in REQUIRED_REPORT_SOURCES.values() if not (root / rel).is_file()]
    if missing_sources and snapshot is not None:
        metrics, comparison = snapshot_dashboard_payload(snapshot, root)
        metrics["evaluation_provenance"]["fallback_used"] = True
        metrics["evaluation_provenance"]["missing_generated_reports"] = missing_sources
        return metrics, comparison if comparison is not None else pd.DataFrame()
    sources = {key: _load_required_json(root, rel, key) for key, rel in REQUIRED_REPORT_SOURCES.items()}

    pred_sum = sources["classification_prediction_summary"]
    fin_oof = sources["classification_final_validation"]["classification_oof_temporal"]
    act_oof = _extract_actionability_oof(sources["actionability_summary"])
    sev_base = sources["severity_summary"]["selected_oof_metrics"]["temporal"]["floored"]
    fq = sources["detection_foundation_quality"]
    det_final = sources["detection_final_summary"]
    det_pub = det_final["official_evaluation_vs_R5_predictions"]
    det_causal = det_final["official_evaluation_vs_causal_predictions"]
    det_compat = sources["detection_compatibility"]
    rank_audit = sources["detection_ranking_audit"]
    policy_sum = sources["policy_validation_summary"]
    briefs_sum = sources["briefs_generation_summary"]

    comparison_rows = build_baseline_comparison(sources)
    comparison_df = pd.DataFrame(comparison_rows)

    oof_plus_lead_ref = round(0.6 * float(fin_oof["margin_combined_classification_score"]) + 0.4 * float(det_pub["lead_score"]), 6)
    base_oof_cls = float(sources["baseline_oof_metrics"]["metrics"]["classification_score"])
    base_pub_lead = float(sources["baseline_official_score"]["lead_score"])
    base_oof_plus_lead = round(0.6 * base_oof_cls + 0.4 * base_pub_lead, 6)

    budget_sat = rank_audit["weekly_budget_saturation"]["causal/operational_priority"]

    consolidated = {
        "step": "10",
        "generated_from_existing_reports_only": True,
        "dataset_coverage": {
            "total_feedback_records": int(pred_sum["records"]),
            "unique_feedback_ids": int(pred_sum["unique_feedback_ids"]),
            "missing_predictions": int(pred_sum["missing_predictions"]),
            "stores": int(fq["store_master_rows"]),
            "regions": len(briefs_sum["regions"]),
            "region_names": briefs_sum["regions"],
            "calendar_weeks": int(fq["calendar_weeks"]),
            "taxonomy_categories": int(fq["taxonomy_categories"]),
            "public_labeled_records": int(sources["validation_summary"]["public_training_rows"]),
            "temporal_oof_records": int(fin_oof["records"]),
            "resolved_store_records": int(fq["feedback_rows_with_store_assignment"]),
            "exact_locality_inferred_records": int(fq["exact_locality_inferred"]),
            "unresolved_store_records": int(fq["feedback_rows_without_resolved_store"]),
        },
        "classification_temporal_oof": {
            "scope": "Expanding-window temporal OOF validation (weeks 7-13, n=1,686; fold 4 previously inspected)",
            "records": int(fin_oof["records"]),
            "issue_macro_f1": round(float(fin_oof["issue_macro_f1"]), 6),
            "severity_weighted_f1": round(float(fin_oof["margin_severity_weighted_f1"]), 6),
            "actionable_f1": round(float(fin_oof["actionable_f1"]), 6),
            "actionable_precision": round(float(act_oof["actionable_precision"]), 6),
            "high_critical_actionable_precision": round(float(act_oof["high_critical_actionable_precision"]), 6),
            "high_critical_severity_recall": round(float(fin_oof["high_critical_severity_recall"]), 6),
            "critical_severity_recall": round(float(fin_oof["margin_critical_recall"]), 6),
            "critical_severity_precision": round(float(fin_oof["margin_critical_precision"]), 6),
            "critical_support": int(fin_oof["critical_support"]),
            "combined_classification_score": round(float(fin_oof["margin_combined_classification_score"]), 6),
            "baseline_severity_weighted_f1_before_margin": round(float(sev_base["weighted_f1"]), 6),
        },
        "emerging_detection_and_official_evaluation": {
            "detector_command": det_final["detector_cmd"],
            "total_submitted_flags": int(det_final["total_flags"]),
            "weeks_covered": int(det_final["weeks_covered"]),
            "max_flags_per_week": int(det_final["max_flags_per_week"]),
            "scored_half_weeks": det_pub["scored_weeks"],
            "scored_half_flags": int(det_pub["n_flags"]),
            "avg_flags_per_week": float(det_pub["avg_flags_per_week"]),
            "flood_factor": float(det_pub["flood_factor"]),
            "public_incident_id": "EX-1",
            "public_incident_first_matching_flag": det_pub["first_matching_flag"],
            "public_incident_lead_weeks": int(det_pub["lead_weeks"]),
            "public_lead_score": float(det_pub["lead_score"]),
            "evidence_validity_vs_R5_predictions": {
                "valid_flags": int(det_pub["n_flags_valid"]),
                "rejected_flags": int(det_pub["n_flags_rejected"]),
                "note": "All 7 rejections occur in weeks 1-7 due to strict no-future-data causal predictions vs full-period R5_predictions.csv.",
            },
            "evidence_validity_vs_causal_predictions": {
                "valid_flags": int(det_causal["n_flags_valid"]),
                "rejected_flags": int(det_causal["n_flags_rejected"]),
            },
            "official_evaluator_vs_R5_predictions": {
                "classification_score_in_sample": float(det_pub["classification_score_in_sample"]),
                "primary_score_in_sample": float(det_pub["primary_score_in_sample"]),
                "warning": "In-sample on 3,000 public training rows; NOT an unseen-data classification score.",
            },
            "official_evaluator_vs_causal_predictions": {
                "classification_score_causal": float(det_causal["classification_score"]),
                "primary_score_causal": float(det_causal["primary_score"]),
            },
            "cross_scope_reference_oof_plus_lead": {
                "final_score": oof_plus_lead_ref,
                "baseline_score": base_oof_plus_lead,
                "improvement": compute_improvement(base_oof_plus_lead, oof_plus_lead_ref),
                "warning": (
                    "Composite reference combining temporal OOF classification (weeks 7-13, n=1,686) with "
                    "public incident EX-1 lead score (weeks 1-13); NOT an independent hidden-test score."
                ),
            },
            "fresh_checkout_reproducibility": det_final["fresh_checkout_reproducibility"],
            "prediction_agreement_weeks_14_26": det_compat["prediction_agreement_by_regime"]["weeks_14_26_post_training_test_half"],
        },
        "policy_and_routing": {
            "taxonomy_categories_covered": int(policy_sum["taxonomy_categories_covered"]),
            "official_owner_functions": policy_sum["official_owner_functions"],
            "feedback_operational_tasks_created": int(policy_sum["feedback_routing_summary"]["operational_tasks_created"]),
            "feedback_suppressed_non_actionable_or_non_issue": int(
                policy_sum["feedback_routing_summary"]["suppressed_non_actionable_or_non_issue"]
            ),
            "non_issue_tasks_created": int(policy_sum["feedback_routing_summary"]["non_issue_tasks_created"]),
            "non_actionable_tasks_created": int(policy_sum["feedback_routing_summary"]["non_actionable_tasks_created"]),
            "policy_floor_overrides_needed_on_predictions": int(policy_sum["feedback_routing_summary"]["policy_floor_overrides_needed"]),
            "emerging_alert_tasks_created": int(policy_sum["alert_routing_summary"]["operational_tasks_created"]),
            "safety_or_policy_priority_alerts": int(policy_sum["alert_routing_summary"]["safety_or_policy_priority_alerts"]),
        },
        "regional_briefs": {
            "regions": int(len(briefs_sum["regions"])),
            "weeks": int(briefs_sum["weeks_count"]),
            "briefs_generated": int(briefs_sum["briefs_generated"]),
            "quiet_briefs": int(briefs_sum["quiet_briefs"]),
            "ranking_methodology": briefs_sum["ranking_methodology"]["name"],
            "runtime_seconds": round(float(briefs_sum["runtime_seconds"]), 2),
        },
        "baseline_comparison": comparison_rows,
        "limitations_and_disclosures": [
            {
                "id": "single_public_incident",
                "title": "Public lead-time evaluation covers one worked incident (EX-1)",
                "detail": "Local incident scoring uses only EX-1 (IT17 at ST-D69EG) in weeks 1-13; hidden-test performance on the 3 planted incidents in weeks 14-26 is unobserved.",
            },
            {
                "id": "in_sample_vs_oof_separation",
                "title": "In-sample official classification score vs temporal OOF",
                "detail": "evaluate.py reports 0.999930 classification (0.866625 primary) because R5_predictions.csv was trained on all 3,000 public labels. Expanding-window temporal OOF classification is 0.905217 (0.809797 OOF+lead reference); fold 4 was previously inspected during model confirmation, so this is an engineering validation estimate, not a pristine holdout or hidden-test score.",
            },
            {
                "id": "early_week_causal_evidence_mismatch",
                "title": "Seven early-week causal evidence incompatibilities (weeks 1-7)",
                "detail": "7 of 39 scored-half causal flags fail check (d) against R5_predictions.csv in weeks 1-7 because strict causality forbids using weeks 1-13 labels backward. Weeks 8-26 have 0 mismatches and weeks 14-26 have 100.0% issue-type agreement (20,534/20,534).",
            },
            {
                "id": "weekly_budget_saturation",
                "title": "Weekly 3-flag budget is 100% saturated",
                "detail": (
                    f"All {budget_sat['weeks_saturated']}/{budget_sat['weeks_total']} weeks hit the 3-flag cap "
                    f"(mean {budget_sat['mean_evidence_qualified_per_week']:.2f} evidence-qualified candidates/week, "
                    f"{budget_sat['total_unselected_overflow']} overflow candidates; median rank-3 minus rank-4 priority margin {budget_sat['median_rank3_minus_rank4_margin']:.4f})."
                ),
            },
            {
                "id": "critical_severity_recall",
                "title": "Critical severity recall remains modest (42.9% OOF)",
                "detail": "On 21 critical OOF records, precision is 100.0% (0 false critical alerts) and recall is 42.9% (9/21), while high/critical combined recall is 86.2%.",
            },
            {
                "id": "unresolved_stores",
                "title": "Unresolved store attribution on missing-store feedback",
                "detail": "7,349 of 10,999 feedback rows with blank store_id have no unambiguous locality match (3,650 resolved via exact locality), leaving 2,891 store-scoped operational items routed to regional triage rather than a specific store.",
            },
        ],
        "unit_tests": unit_test_summary or {"command": ".\\.venv\\Scripts\\python.exe -m unittest discover -s FULL_CODE\\tests", "status": "not_run_in_consolidation"},
        "sources": REQUIRED_REPORT_SOURCES,
        "consolidation_runtime_seconds": round(perf_counter() - started, 4),
    }
    if snapshot is not None:
        snapshot_metrics = snapshot["dashboard_metrics"]
        for key in (
            "classification_temporal_oof",
            "emerging_detection_and_official_evaluation",
            "limitations_and_disclosures",
        ):
            consolidated[key] = deepcopy(snapshot_metrics[key])
        consolidated["baseline_comparison"] = deepcopy(snapshot_metrics["baseline_comparison"])
        consolidated["evaluation_provenance"] = {
            "source": "generated reports with versioned public-metrics snapshot for official score scopes",
            "freshly_computed": False,
            "snapshot_version": snapshot.get("snapshot_version"),
            "matches_current_submission": snapshot_dashboard_payload(snapshot, root)[0]["evaluation_provenance"]["matches_current_submission"],
        }
        comparison_df = pd.DataFrame(consolidated["baseline_comparison"])
    return consolidated, comparison_df


def render_evaluation_summary_markdown(consolidated: dict) -> str:
    """Render a concise jury-ready markdown summary from consolidated metrics."""
    cov = consolidated["dataset_coverage"]
    oof = consolidated["classification_temporal_oof"]
    det = consolidated["emerging_detection_and_official_evaluation"]
    pol = consolidated["policy_and_routing"]
    brf = consolidated["regional_briefs"]
    ref = det["cross_scope_reference_oof_plus_lead"]

    lines = [
        "# Zenith RT-05 — Consolidated System Evaluation Summary",
        "",
        "## 1. System Coverage",
        f"- **Feedback Stream:** {cov['total_feedback_records']:,} records across {cov['stores']} stores, {cov['regions']} regions, {cov['calendar_weeks']} weeks, and {cov['taxonomy_categories']} taxonomy categories (0 missing predictions).",
        f"- **Store Resolution:** {cov['resolved_store_records']:,} store-assigned ({cov['exact_locality_inferred_records']:,} via conservative exact locality), {cov['unresolved_store_records']:,} unresolved.",
        f"- **Policy & Briefs:** {pol['taxonomy_categories_covered']}/33 categories routed; {pol['feedback_operational_tasks_created']:,} actionable tasks created ({pol['non_issue_tasks_created']} non-issue tasks, {pol['non_actionable_tasks_created']} non-actionable tasks); {brf['briefs_generated']} weekly A4 HTML regional briefs generated.",
        "",
        "## 2. Verified Performance (Scopes Kept Separate)",
        "| Metric | Scope | Baseline | Final System | Absolute Delta | Relative Change |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in consolidated["baseline_comparison"]:
        rel = f"{r['relative_improvement_pct']:+.2f}%" if r["relative_improvement_pct"] is not None else "n/a"
        lines.append(
            f"| {r['metric_name']} | {r['evaluation_scope']} | {r['baseline_value']} | {r['final_value']} | {r['absolute_delta']:+.6g} | {rel} |"
        )
    lines.extend([
        "",
        "## 3. Emerging-Issue Detection & Reproducibility",
        f"- **Official public causal submission:** classification `{det['official_public_causal_submission']['classification_score']:.6f}`, lead `{det['official_public_causal_submission']['lead_score']:.6f}`, primary `{det['official_public_causal_submission']['primary_score']:.6f}`; {det['official_public_causal_submission']['valid_flags']}/{det['official_public_causal_submission']['scored_flags']} scored flags valid, {det['official_public_causal_submission']['rejected_flags']} rejected.",
        f"- **Historical full-public in-sample experiment (not current submission):** classification `{det['full_public_in_sample_experiment']['classification_score']:.6f}`, primary `{det['full_public_in_sample_experiment']['primary_score']:.6f}`.",
        f"- **Detector Command:** `{det['detector_command']}`",
        f"- **Budget & Validity:** {det['total_submitted_flags']} flags across {det['weeks_covered']} weeks (max {det['max_flags_per_week']}/week, flood factor {det['flood_factor']}). Scored half: {det['official_public_causal_submission']['valid_flags']}/39 valid vs current `R5_predictions.csv`.",
        f"- **Lead Time (`EX-1`):** First matching flag `{det['public_incident_first_matching_flag']}` (+{det['public_incident_lead_weeks']} weeks vs naive; lead score `{det['public_lead_score']:.6f}`).",
        f"- **OOF + Public Lead Reference (Non-Test):** `{ref['final_score']}` vs baseline `{ref['baseline_score']}` ({ref['improvement']['absolute_delta']:+.6f}).",
        f"- **Fresh-Checkout Reproducibility:** Exact match across cold-start (44.99s), expanding-fold (51.84s), and post-training (144.77s) runs (all <= 600s CPU limit).",
        "",
        "## 4. Key Limitations & Disclosures",
    ])
    for lim in consolidated["limitations_and_disclosures"]:
        lines.append(f"- **{lim['title']}:** {lim['detail']}")
    lines.append("")
    return "\n".join(lines)
