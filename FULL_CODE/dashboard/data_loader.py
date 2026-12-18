"""Reusable cached data loaders, filtering, and KPI reconciliation for Streamlit."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from detection.foundation import _calendar, week_start_for_dates
from evaluation.snapshot import load_evaluation_snapshot, snapshot_dashboard_payload
from policy import OwnerRouter, SEVERITY_ORDER
from policy.escalation import normalize_actionable, normalize_severity
from preprocessing.data import load_feedback, load_stores
from preprocessing.locality import add_locality_inference
from validation.metrics import classification_metrics

from .theme import human_escalation_label

UNRESOLVED_REGION_LABEL = "Unresolved / Chain-Wide"

REQUIRED_CORE_FILES: dict[str, str] = {
    "feedback": "data/feedback.csv",
    "stores": "data/store_master.csv",
    "taxonomy": "data/issue_taxonomy.csv",
    "calendar": "data/week_calendar.csv",
    "predictions": "submission/R5_predictions.csv",
    "flags": "submission/R5_emerging_flags.csv",
}

OPTIONAL_ARTIFACT_COMMANDS: dict[str, str] = {
    "reports/evaluation/consolidated_metrics.json": "python FULL_CODE/consolidate_evaluation.py",
    "reports/evaluation/baseline_comparison.csv": "python FULL_CODE/consolidate_evaluation.py",
    "reports/briefs/regional_weekly_briefs.json": "python FULL_CODE/generate_briefs.py --all",
    "reports/policy/alert_recommendations.csv": "python FULL_CODE/validate_policy.py",
}


@dataclass
class DashboardBundle:
    root: Path
    feedback: pd.DataFrame
    flags: pd.DataFrame
    stores: pd.DataFrame
    taxonomy: pd.DataFrame
    calendar: pd.DataFrame
    consolidated_metrics: dict | None
    baseline_comparison: pd.DataFrame | None
    briefs_bundle: dict | None
    alert_recommendations: pd.DataFrame | None
    owner_routing_table: pd.DataFrame | None
    feedback_routing_summary: dict | None
    weekly_budget_saturation: pd.DataFrame | None
    compatibility_analysis: dict | None
    baseline_fold_metrics: pd.DataFrame | None
    final_fold_metrics: pd.DataFrame | None
    missing_optional_artifacts: list[dict[str, str]]


def _load_json_if_exists(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_csv_if_exists(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_csv(path)
    except Exception:
        return None


def _compute_final_fold_metrics(root_path: Path) -> pd.DataFrame | None:
    """Compute fold-by-fold OOF metrics from saved critical-margin OOF predictions."""
    oof_path = root_path / "reports" / "classification" / "optimisation" / "critical_margin_0p10_oof_temporal.csv"
    if not oof_path.exists():
        return None
    df = pd.read_csv(oof_path, dtype=str, keep_default_na=False)
    rows = []
    for fold_id in sorted(df["fold_id"].unique()):
        part = df[df["fold_id"] == fold_id]
        y_act_true = pd.to_numeric(part["actionable_true"], errors="coerce").fillna(0).astype(int)
        y_act_pred = pd.to_numeric(part["actionable_pred_constrained"], errors="coerce").fillna(0).astype(int)
        m = classification_metrics(
            part["issue_type_id_true"],
            part["issue_type_id_pred"],
            part["severity_true"],
            part["severity_pred_floored_delta_0p10"],
            y_act_true,
            y_act_pred,
        )
        crit_true = part["severity_true"].eq("critical")
        crit_pred = part["severity_pred_floored_delta_0p10"].eq("critical")
        crit_tp = int((crit_true & crit_pred).sum())
        rows.append({
            "fold_id": fold_id,
            "n_records": int(len(part)),
            "weeks": f"W{int(part['week_index'].min())}–W{int(part['week_index'].max())}",
            "issue_type_macro_f1": round(float(m["issue_type_macro_f1"]), 4),
            "severity_weighted_f1": round(float(m["severity_weighted_f1"]), 4),
            "actionable_f1": round(float(m["actionable_f1"]), 4),
            "classification_score": round(float(m["classification_score"]), 4),
            "actionable_precision": round(float(m["actionable_precision"]), 4),
            "high_critical_actionable_precision": round(float(m["high_critical_actionable_precision"]), 4),
            "high_critical_severity_recall": round(float(m["high_critical_severity_recall"]), 4),
            "critical_support": int(crit_true.sum()),
            "critical_tp": crit_tp,
            "critical_recall": round(crit_tp / int(crit_true.sum()), 4) if crit_true.any() else 0.0,
        })
    return pd.DataFrame(rows)


def load_dashboard_bundle(root: Path | str) -> DashboardBundle:
    """Load core datasets, submissions, and optional Step 8-10 reports."""
    root_path = Path(root).resolve()
    for key, rel in REQUIRED_CORE_FILES.items():
        if not (root_path / rel).exists():
            raise FileNotFoundError(f"Missing required {key} dataset/submission file: {root_path / rel}")

    stores = load_stores(root_path / "data" / "store_master.csv")
    fb_raw = load_feedback(root_path / "data" / "feedback.csv", root_path / "data" / "store_master.csv")
    taxonomy = pd.read_csv(root_path / "data" / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    calendar = _calendar(pd.read_csv(root_path / "data" / "week_calendar.csv", dtype=str, keep_default_na=False))
    preds = pd.read_csv(root_path / "submission" / "R5_predictions.csv", dtype=str, keep_default_na=False)
    flags_raw = pd.read_csv(root_path / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)

    fb = fb_raw.merge(
        preds[["feedback_id", "issue_type_id", "severity", "actionable"]],
        on="feedback_id",
        how="left",
        validate="one_to_one",
    )
    fb["created_at_dt"] = pd.to_datetime(fb["created_at"], errors="raise")
    fb["week_start"] = week_start_for_dates(fb["created_at_dt"]).dt.strftime("%Y-%m-%d")
    cal_map = calendar.copy()
    cal_map["week_start_str"] = cal_map["week_start"].dt.strftime("%Y-%m-%d")
    fb = fb.merge(
        cal_map[["week_start_str", "week_index", "labelled_period"]].rename(columns={"week_start_str": "week_start"}),
        on="week_start",
        how="left",
        validate="many_to_one",
    )

    fb = add_locality_inference(fb, stores)
    fb["store_id_resolved_clean"] = fb["store_id_resolved"].fillna("").astype(str).str.strip().str.upper()
    store_meta = stores[["store_id", "store_name", "region", "city", "format"]].drop_duplicates("store_id").copy()
    store_meta["store_id_upper"] = store_meta["store_id"].astype(str).str.strip().str.upper()
    fb = fb.merge(
        store_meta[["store_id_upper", "store_name", "region", "city", "format"]],
        left_on="store_id_resolved_clean",
        right_on="store_id_upper",
        how="left",
    )
    fb["has_resolved_store"] = fb["store_id_resolved_clean"].ne("") & fb["region"].notna()
    fb["region"] = fb["region"].fillna(UNRESOLVED_REGION_LABEL).astype(str)
    fb["store_name"] = fb["store_name"].fillna("").astype(str)
    fb["store_display"] = np.where(
        fb["has_resolved_store"],
        fb["store_id_resolved_clean"] + " — " + fb["store_name"],
        UNRESOLVED_REGION_LABEL,
    )

    tax_clean = taxonomy[
        ["issue_type_id", "issue_type", "owner_function", "policy_severity_floor", "is_actionable_category"]
    ].copy()
    tax_clean["issue_type_id"] = tax_clean["issue_type_id"].astype(str).str.strip().str.upper()
    tax_clean["is_actionable_category"] = pd.to_numeric(tax_clean["is_actionable_category"], errors="coerce").fillna(0).astype(int)
    fb["issue_type_id"] = fb["issue_type_id"].fillna("").astype(str).str.strip().str.upper()
    fb = fb.merge(tax_clean, on="issue_type_id", how="left")
    fb["is_actionable_category"] = fb["is_actionable_category"].fillna(0).astype(int)
    fb["owner_function"] = fb["owner_function"].fillna("Triage / Store Ops Review").astype(str)
    fb["issue_type"] = fb["issue_type"].fillna("Unknown").astype(str)

    eff_sevs = []
    for raw_s, floor_s, code in zip(fb["severity"], fb["policy_severity_floor"], fb["issue_type_id"]):
        r_sev, _ = normalize_severity(raw_s, default="low")
        f_sev, _ = normalize_severity(floor_s, default="low")
        if code == "IT27" and SEVERITY_ORDER[f_sev] < SEVERITY_ORDER["medium"]:
            f_sev = "medium"
        eff_sevs.append(f_sev if SEVERITY_ORDER[r_sev] < SEVERITY_ORDER[f_sev] else r_sev)
    fb["effective_severity"] = eff_sevs
    fb["actionable_int"] = [
        0 if cat == 0 else normalize_actionable(act)
        for cat, act in zip(fb["is_actionable_category"], fb["actionable"])
    ]
    fb["is_high_critical"] = fb["effective_severity"].isin(["high", "critical"])

    router = OwnerRouter(taxonomy)
    flags = flags_raw.copy()
    if not flags.empty:
        flags["as_of_week_start"] = pd.to_datetime(flags["as_of_week_start"], errors="raise").dt.strftime("%Y-%m-%d")
        flags["store_id"] = flags["store_id"].astype(str).str.strip().str.upper()
        flags["issue_type_id"] = flags["issue_type_id"].astype(str).str.strip().str.upper()
        flags["confidence"] = pd.to_numeric(flags["confidence"], errors="coerce").fillna(0.0)
        flags = flags.merge(
            store_meta[["store_id_upper", "store_name", "region", "city", "format"]].rename(columns={"store_id_upper": "store_id"}),
            on="store_id",
            how="left",
        )
        flags["region"] = flags["region"].fillna(UNRESOLVED_REGION_LABEL).astype(str)
        flags["store_name"] = flags["store_name"].fillna("").astype(str)
        flags = flags.merge(
            tax_clean[["issue_type_id", "issue_type", "owner_function", "policy_severity_floor"]],
            on="issue_type_id",
            how="left",
        )
        flags = flags.merge(
            cal_map[["week_start_str", "week_index"]].rename(columns={"week_start_str": "as_of_week_start"}),
            on="as_of_week_start",
            how="left",
        )

        alert_rec_path = root_path / "reports" / "policy" / "alert_recommendations.csv"
        if alert_rec_path.exists():
            arec = pd.read_csv(alert_rec_path, dtype=str, keep_default_na=False)
            arec["as_of_week_start"] = pd.to_datetime(arec["as_of_week_start"]).dt.strftime("%Y-%m-%d")
            arec["store_id"] = arec["store_id"].astype(str).str.strip().str.upper()
            arec["issue_type_id"] = arec["issue_type_id"].astype(str).str.strip().str.upper()
            flags = flags.merge(
                arec[["as_of_week_start", "store_id", "issue_type_id", "severity", "escalation_level", "recommended_action", "suggested_response_target"]],
                on=["as_of_week_start", "store_id", "issue_type_id"],
                how="left",
            )
            alert_recommendations = arec
        else:
            alert_recommendations = None
            flags["severity"] = flags["policy_severity_floor"].fillna("low")
            flags["escalation_level"] = flags["severity"].map(
                lambda s: "L3_urgent_functional_escalation" if s in {"high", "critical"} else "L2_priority_queue"
            )
            flags["recommended_action"] = ""
            flags["suggested_response_target"] = ""
        flags["effective_severity"] = flags["severity"].fillna(flags["policy_severity_floor"]).fillna("low").astype(str)
        flags["escalation_display"] = flags["escalation_level"].map(human_escalation_label)
        flags["evidence_count"] = flags["evidence_feedback_ids"].fillna("").map(
            lambda s: len([x for x in str(s).split(";") if x.strip()])
        )
    else:
        alert_recommendations = None

    evaluation_snapshot = load_evaluation_snapshot(root_path)
    if evaluation_snapshot is not None:
        consolidated_metrics, baseline_comparison = snapshot_dashboard_payload(evaluation_snapshot, root_path)
    else:
        consolidated_metrics = _load_json_if_exists(root_path / "reports" / "evaluation" / "consolidated_metrics.json")
        baseline_comparison = _load_csv_if_exists(root_path / "reports" / "evaluation" / "baseline_comparison.csv")
    briefs_bundle = _load_json_if_exists(root_path / "reports" / "briefs" / "regional_weekly_briefs.json")
    owner_routing_table = _load_csv_if_exists(root_path / "reports" / "policy" / "owner_routing_table.csv")
    if owner_routing_table is None:
        owner_routing_table = router.routing_table()
    feedback_routing_summary = _load_json_if_exists(root_path / "reports" / "policy" / "feedback_routing_summary.json")
    weekly_budget_saturation = _load_csv_if_exists(root_path / "reports" / "detection" / "validation" / "weekly_budget_saturation.csv")
    compatibility_analysis = _load_json_if_exists(root_path / "reports" / "detection" / "final" / "compatibility_analysis.json")
    baseline_fold_metrics = _load_csv_if_exists(root_path / "reports" / "validation" / "baseline_fold_metrics.csv")
    final_fold_metrics = _compute_final_fold_metrics(root_path)

    missing_optional: list[dict[str, str]] = []
    for rel_path, cmd in OPTIONAL_ARTIFACT_COMMANDS.items():
        if not (root_path / rel_path).exists():
            missing_optional.append({"artifact": rel_path, "command": cmd})

    return DashboardBundle(
        root=root_path,
        feedback=fb,
        flags=flags,
        stores=stores,
        taxonomy=taxonomy,
        calendar=calendar,
        consolidated_metrics=consolidated_metrics,
        baseline_comparison=baseline_comparison,
        briefs_bundle=briefs_bundle,
        alert_recommendations=alert_recommendations,
        owner_routing_table=owner_routing_table,
        feedback_routing_summary=feedback_routing_summary,
        weekly_budget_saturation=weekly_budget_saturation,
        compatibility_analysis=compatibility_analysis,
        baseline_fold_metrics=baseline_fold_metrics,
        final_fold_metrics=final_fold_metrics,
        missing_optional_artifacts=missing_optional,
    )


@st.cache_data(show_spinner="Loading Saffron Retail intelligence datasets...")
def get_cached_bundle(root_str: str) -> DashboardBundle:
    return load_dashboard_bundle(Path(root_str))


def filter_dashboard_data(
    bundle: DashboardBundle,
    region: str = "All Regions",
    week_start: str = "All Weeks",
    store_id: str = "All Stores",
    severity: str = "All Severities",
) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Apply consistent Region, Week, Store, and Severity filters across feedback and flags."""
    fb = bundle.feedback
    fl = bundle.flags

    fb_mask = pd.Series(True, index=fb.index)
    fl_mask = pd.Series(True, index=fl.index) if not fl.empty else pd.Series(dtype=bool)

    if week_start != "All Weeks":
        fb_mask &= fb["week_start"].eq(week_start)
        if not fl.empty:
            fl_mask &= fl["as_of_week_start"].eq(week_start)

    fb_time_slice = fb[fb_mask]
    if severity != "All Severities":
        sev_lower = severity.lower()
        fb_mask &= fb["effective_severity"].eq(sev_lower)
        fb_time_slice = fb[fb_mask]
        if not fl.empty:
            fl_mask &= fl["effective_severity"].eq(sev_lower)

    unresolved_in_scope = int((~fb_time_slice["has_resolved_store"]).sum())

    if region != "All Regions":
        fb_mask &= fb["region"].eq(region)
        if not fl.empty:
            fl_mask &= fl["region"].eq(region)

    if store_id != "All Stores":
        fb_mask &= fb["store_id_resolved_clean"].eq(store_id)
        if not fl.empty:
            fl_mask &= fl["store_id"].eq(store_id)

    fb_filtered = fb.loc[fb_mask].copy()
    fl_filtered = fl.loc[fl_mask].copy() if not fl.empty else fl.copy()

    context = {
        "region": region,
        "week_start": week_start,
        "store_id": store_id,
        "severity": severity,
        "unresolved_in_active_time_severity_slice": unresolved_in_scope,
        "unresolved_in_filtered_rows": int((~fb_filtered["has_resolved_store"]).sum()),
        "resolved_in_filtered_rows": int(fb_filtered["has_resolved_store"].sum()),
    }
    return fb_filtered, fl_filtered, context


def compute_overview_kpis(filtered_fb: pd.DataFrame, filtered_flags: pd.DataFrame) -> dict[str, int]:
    """Compute exact Executive Overview KPIs directly from filtered data."""
    if filtered_fb.empty:
        return {
            "total_feedback": 0,
            "operational_issues": 0,
            "actionable_feedback": 0,
            "high_critical_feedback": 0,
            "emerging_alerts": int(len(filtered_flags)),
            "affected_stores": 0,
            "resolved_feedback": 0,
            "unresolved_feedback": 0,
            "non_issue_feedback": 0,
        }
    ops_mask = filtered_fb["is_actionable_category"].eq(1)
    affected_stores = int(
        filtered_fb.loc[ops_mask & filtered_fb["has_resolved_store"], "store_id_resolved_clean"].nunique()
    )
    return {
        "total_feedback": int(len(filtered_fb)),
        "operational_issues": int(ops_mask.sum()),
        "actionable_feedback": int(filtered_fb["actionable_int"].sum()),
        "high_critical_feedback": int(filtered_fb["is_high_critical"].sum()),
        "emerging_alerts": int(len(filtered_flags)),
        "affected_stores": affected_stores,
        "resolved_feedback": int(filtered_fb["has_resolved_store"].sum()),
        "unresolved_feedback": int((~filtered_fb["has_resolved_store"]).sum()),
        "non_issue_feedback": int((~ops_mask).sum()),
    }


def reconcile_source_counts(bundle: DashboardBundle) -> dict:
    """Reconcile unfiltered dashboard counts against submission and consolidated metrics."""
    kpis = compute_overview_kpis(bundle.feedback, bundle.flags)
    checks = {
        "feedback_rows": kpis["total_feedback"],
        "emerging_flags": kpis["emerging_alerts"],
        "resolved_stores_with_ops": kpis["affected_stores"],
        "unresolved_feedback": kpis["unresolved_feedback"],
    }
    if bundle.consolidated_metrics is not None:
        cov = bundle.consolidated_metrics["dataset_coverage"]
        checks["matches_consolidated_total_feedback"] = kpis["total_feedback"] == int(cov["total_feedback_records"])
        checks["matches_consolidated_unresolved"] = kpis["unresolved_feedback"] == int(cov["unresolved_store_records"])
        checks["matches_consolidated_flags"] = kpis["emerging_alerts"] == int(
            bundle.consolidated_metrics["emerging_detection_and_official_evaluation"]["total_submitted_flags"]
        )
    return checks
