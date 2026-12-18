"""Step 8.3: Issue-specific operational recommendations with evidence provenance."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from preprocessing.locality import add_locality_inference

from .escalation import SEVERITY_ORDER, apply_escalation_policy, normalize_actionable, normalize_severity
from .routing import OwnerRouter

ISSUE_ACTION_TEMPLATES: dict[str, str] = {
    "IT01": "Open additional billing counters during peak hours and verify POS scanner speed.",
    "IT02": "Rebalance shift roster and deploy cross-trained floor staff to cover uncovered counters.",
    "IT03": "Conduct targeted coaching on product knowledge, active customer assistance, and promo rules.",
    "IT04": "Escalate to HR for immediate misconduct investigation, CCTV/shift verification, and customer outreach.",
    "IT05": "Review payroll/roster logs with HR and resolve pending staff welfare or weekly-off grievances.",
    "IT06": "Dispatch deep-cleaning crew immediately, inspect bakery/food zones, and schedule pest-control treatment.",
    "IT07": "Clear aisle clutter and cartons, restock shelves neatly, and repair or replace damaged trolleys.",
    "IT08": "Cordon off hazard area immediately, place caution signage, and clear/repair wet floors, wiring, or falling stock.",
    "IT09": "Contain active seepage/leaks, move stock away from damp areas, and schedule roof or AC-duct repair.",
    "IT10": "Check chiller/freezer temperatures immediately, quarantine thawed/spoiled dairy or frozen stock, and dispatch refrigeration technician.",
    "IT11": "Log maintenance ticket for faulty AC, lift, lighting, weighing scale, or POS hardware and arrange interim backup.",
    "IT12": "Audit checkout carry-bag billing consent and retrain cashiers on fragile-item packing.",
    "IT13": "Inspect parking/access bottlenecks and verify adherence to posted store opening and closing hours.",
    "IT14": "Trigger urgent replenishment indent review, check backroom stock vs shelf gaps, and adjust min-order quantities.",
    "IT15": "Cull spoiled fresh produce immediately, tighten morning receiving QC, and flag vendor batch quality.",
    "IT16": "Pull expired and near-expiry units off shelves immediately and enforce FEFO stock rotation checks.",
    "IT17": "Quarantine implicated product batch immediately, inspect remaining shelf units, and escalate to Merchandising/Supplier QA.",
    "IT18": "Withdraw mislabelled product from display immediately, verify allergen/veg-dot declaration, and notify Merchandising compliance.",
    "IT19": "Audit shelf price tags against POS master prices and correct mismatched labels immediately.",
    "IT20": "Verify POS promotion/offer configuration and update store signage for active campaigns.",
    "IT21": "Escalate private-label quality defect to Merchandising QA with batch details for vendor/formulation review.",
    "IT22": "Log recurring customer assortment request for Merchandising range review.",
    "IT23": "Review last-mile dispatch slot adherence and capacity bottlenecks with Supply Chain delivery ops.",
    "IT24": "Audit dark-store/picker packing accuracy and unauthorized substitutions for online orders.",
    "IT25": "Upgrade protective/leak-proof transit packaging and coach delivery riders on fragile handling.",
    "IT26": "Escalate app/website crash, OTP, or login defect to Digital engineering with reproduction timestamps.",
    "IT27": "Reconcile failed payment gateway transactions, verify auto-reversal turnaround compliance, and resolve held customer funds.",
    "IT28": "Audit pending return/refund tickets and clear overdue customer refund settlements.",
    "IT29": "Inspect Saffron Rewards points accrual and coupon validation rules in Digital CRM.",
    "IT30": "Verify counter scale calibration and retrain cashiers to avoid double scans and quantity/weight errors.",
    "NI01": "No operational action required; record positive customer compliment for store recognition.",
    "NI02": "No operational action required; retain routine note/question for general reference.",
    "NI03": "No operational action required; ignore spam/irrelevant submission.",
}

FALLBACK_ACTION_TEMPLATE = (
    "Proposed fallback: triage unmapped feedback manually with Store Ops before creating a functional task."
)


def _join_ids(ids: list[str]) -> str:
    seen: list[str] = []
    for item in ids:
        s = str(item).strip()
        if s and s not in seen:
            seen.append(s)
    return ";".join(seen)


def recommend_for_issue(
    router: OwnerRouter,
    issue_type_id: object,
    severity: object,
    actionable: object,
    store_id: object = None,
    supporting_feedback_ids: list[str] | None = None,
    is_emerging_alert: bool = False,
) -> dict:
    """Build a single structured operational recommendation."""
    route = router.route_issue(issue_type_id, store_id=store_id)
    decision = apply_escalation_policy(
        route,
        severity=severity,
        actionable=actionable,
        is_emerging_alert=is_emerging_alert,
    )
    if route.mapping_source == "proposed_fallback":
        action_text = FALLBACK_ACTION_TEMPLATE
    elif not decision.operational_task_created and decision.escalation_level == "monitor_only":
        action_text = (
            f"No immediate operational task (actionable=0); monitor aggregate trend for {route.issue_type}."
        )
    elif decision.escalation_level == "watch_only_safety_review":
        base_step = ISSUE_ACTION_TEMPLATES.get(route.issue_type_id, FALLBACK_ACTION_TEMPLATE)
        action_text = f"Watch-only safety review (missing store/specificity): {base_step}"
    else:
        action_text = ISSUE_ACTION_TEMPLATES.get(route.issue_type_id, FALLBACK_ACTION_TEMPLATE)

    if route.fallback_note:
        action_text = f"{action_text} [{route.fallback_note}]"

    evidence_ids = _join_ids(supporting_feedback_ids or [])
    return {
        "issue_type_id": route.issue_type_id,
        "issue_type": route.issue_type,
        "owner_function": route.owner_function,
        "policy_severity_floor": route.policy_severity_floor,
        "policy_reason": route.policy_reason,
        "is_actionable_category": route.is_actionable_category,
        "requires_store_for_routing": route.requires_store_for_routing,
        "store_routing_status": route.store_routing_status,
        "mapping_source": route.mapping_source,
        "input_severity": decision.input_severity,
        "severity": decision.effective_severity,
        "policy_floor_applied": decision.policy_floor_applied,
        "severity_fallback_applied": decision.severity_fallback_applied,
        "actionable": decision.actionable,
        "is_safety_or_policy_priority": decision.is_safety_or_policy_priority,
        "escalation_level": decision.escalation_level,
        "escalation_priority_rank": decision.escalation_priority_rank,
        "operational_task_created": decision.operational_task_created,
        "recommended_action": action_text,
        "suggested_response_target": decision.suggested_response_target,
        "escalation_reason": decision.escalation_reason,
        "supporting_feedback_ids": evidence_ids,
        "evidence_count": len(evidence_ids.split(";")) if evidence_ids else 0,
    }


def _resolve_store_metadata(feedback: pd.DataFrame, stores: pd.DataFrame | None) -> pd.DataFrame:
    frame = feedback.copy()
    if stores is not None and not stores.empty:
        if "store_id_resolved" not in frame.columns:
            frame = add_locality_inference(frame, stores)
        store_cols = [c for c in ("store_id", "store_name", "region", "city", "format") if c in stores.columns]
        meta = stores[store_cols].drop_duplicates("store_id").rename(columns={"store_id": "_join_store_id"})
        frame["_join_store_id"] = frame["store_id_resolved"].fillna("").astype(str).str.strip()
        frame = frame.merge(meta, on="_join_store_id", how="left")
        frame = frame.drop(columns=["_join_store_id"])
    else:
        frame["store_id_resolved"] = frame.get("store_id", pd.Series("", index=frame.index)).fillna("").astype(str)
        frame["store_id_provenance"] = np.where(frame["store_id_resolved"].ne(""), "provided", "no_store_master")
    return frame


def build_feedback_recommendations(
    feedback: pd.DataFrame,
    predictions: pd.DataFrame,
    taxonomy: pd.DataFrame | str | Path,
    stores: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Generate structured per-feedback operational recommendations without mutating predictions."""
    router = OwnerRouter(taxonomy)
    merged = feedback.merge(
        predictions[["feedback_id", "issue_type_id", "severity", "actionable"]],
        on="feedback_id",
        how="inner",
        validate="one_to_one",
    )
    enriched = _resolve_store_metadata(merged, stores)
    records = []
    for row in enriched.itertuples(index=False):
        resolved_store = getattr(row, "store_id_resolved", "")
        resolved_store = "" if resolved_store is None or pd.isna(resolved_store) else str(resolved_store).strip()
        rec = recommend_for_issue(
            router=router,
            issue_type_id=row.issue_type_id,
            severity=row.severity,
            actionable=row.actionable,
            store_id=resolved_store,
            supporting_feedback_ids=[str(row.feedback_id)],
            is_emerging_alert=False,
        )
        def _clean(attr: str) -> str:
            val = getattr(row, attr, "")
            return "" if val is None or pd.isna(val) else str(val)

        rec.update({
            "source_type": "individual_feedback",
            "feedback_id": str(row.feedback_id),
            "created_at": _clean("created_at"),
            "channel": _clean("channel"),
            "store_id_original": _clean("store_id"),
            "store_id": resolved_store,
            "store_id_provenance": _clean("store_id_provenance"),
            "store_name": _clean("store_name"),
            "region": _clean("region"),
        })
        records.append(rec)
    out = pd.DataFrame(records)
    if out.empty:
        return out
    return out.sort_values(
        ["escalation_priority_rank", "created_at", "feedback_id"],
        ascending=[False, True, True],
        kind="mergesort",
    ).reset_index(drop=True)


def build_alert_recommendations(
    flags: pd.DataFrame,
    feedback: pd.DataFrame,
    predictions: pd.DataFrame,
    taxonomy: pd.DataFrame | str | Path,
    stores: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Enrich emerging-issue alerts with owner routing, severity escalation, and evidence provenance."""
    router = OwnerRouter(taxonomy)
    if flags.empty:
        return pd.DataFrame()

    fb_cols = [c for c in ("feedback_id", "store_id", "created_at", "channel", "text") if c in feedback.columns]
    fb_pred = feedback[fb_cols].merge(
        predictions[["feedback_id", "issue_type_id", "severity", "actionable"]],
        on="feedback_id",
        how="left",
        validate="one_to_one",
    )
    fb_lookup = fb_pred.set_index(fb_pred["feedback_id"].astype(str).str.upper(), drop=False).to_dict("index")

    store_meta: dict[str, dict] = {}
    if stores is not None and not stores.empty:
        for row in stores.to_dict("records"):
            store_meta[str(row["store_id"]).strip().upper()] = row

    records = []
    for row in flags.itertuples(index=False):
        store_id = str(row.store_id).strip().upper()
        issue = str(row.issue_type_id).strip().upper()
        raw_ids = [x.strip().upper() for x in str(row.evidence_feedback_ids).replace(",", ";").split(";") if x.strip()]
        cited_ids = list(dict.fromkeys(raw_ids))

        severities: list[str] = []
        actionables: list[int] = []
        quotes: list[str] = []
        provenance_parts: list[str] = []
        for fid in cited_ids:
            ev_row = fb_lookup.get(fid)
            if ev_row is None:
                provenance_parts.append(f"{fid}:missing")
                continue
            sev_norm, _ = normalize_severity(ev_row.get("severity"), default="low")
            severities.append(sev_norm)
            actionables.append(normalize_actionable(ev_row.get("actionable")))
            orig_store = str(ev_row.get("store_id") or "").strip().upper()
            prov = "provided_store_id" if orig_store else "inferred_locality"
            provenance_parts.append(f"{fid}:{prov}")
            snippet = " ".join(str(ev_row.get("text") or "").split())[:140]
            if snippet:
                quotes.append(f"[{fid}] {snippet}")

        max_sev = max(severities, key=lambda s: SEVERITY_ORDER[s]) if severities else "low"
        any_actionable = 1 if any(actionables) else 0
        rec = recommend_for_issue(
            router=router,
            issue_type_id=issue,
            severity=max_sev,
            actionable=1,  # Validated emerging alert with >=2 distinct evidence IDs
            store_id=store_id,
            supporting_feedback_ids=cited_ids,
            is_emerging_alert=True,
        )
        s_info = store_meta.get(store_id, {})
        rec.update({
            "source_type": "emerging_alert",
            "as_of_week_start": str(row.as_of_week_start),
            "store_id": store_id,
            "store_name": str(s_info.get("store_name", "")),
            "region": str(s_info.get("region", "")),
            "city": str(s_info.get("city", "")),
            "format": str(s_info.get("format", "")),
            "alert_confidence": float(row.confidence),
            "evidence_actionable_count": int(sum(actionables)),
            "evidence_any_actionable": bool(any_actionable),
            "evidence_provenance": ";".join(provenance_parts),
            "evidence_preview": " | ".join(quotes[:2]),
        })
        records.append(rec)

    out = pd.DataFrame(records)
    return out.sort_values(
        ["as_of_week_start", "escalation_priority_rank", "alert_confidence", "store_id", "issue_type_id"],
        ascending=[True, False, False, True, True],
        kind="mergesort",
    ).reset_index(drop=True)
