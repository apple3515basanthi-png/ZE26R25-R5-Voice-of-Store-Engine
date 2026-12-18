"""Step 9.1 & 9.2: Causal regional weekly aggregation, Top-5 ranking, trends, and evidence."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from detection.foundation import _calendar, week_start_for_dates
from policy import OwnerRouter, SEVERITY_ORDER, recommend_for_issue
from policy.escalation import normalize_actionable, normalize_severity
from preprocessing.data import load_feedback, load_stores
from preprocessing.locality import add_locality_inference
from preprocessing.text import normalized_duplicate_group_id, normalize_text

# Default validated temporal OOF precision (weeks 7-13, n=1,686) from Step 5.
VALIDATED_OOF_PRECISION = {
    "source": "reports/classification/actionability/actionability_summary.json",
    "mode": "temporal",
    "n_records": 1686,
    "escalated_records_oof": 1027,
    "truly_actionable_among_escalated_oof": 938,
    "actionable_precision": 0.913340,
    "high_critical_actionable_precision": 0.914397,
    "actionable_f1": 0.922321,
}

RANKING_METHODOLOGY = {
    "name": "policy_aware_regional_priority_v1",
    "description": (
        "Ranks operational categories (IT01-IT30) per region and week using a deterministic composite "
        "priority score combining emerging-alert status, policy-floored severity counts, actionability, "
        "affected-store breadth, and deduplicated feedback frequency—rather than raw complaint volume alone."
    ),
    "weights": {
        "emerging_alert_count": 2.0,
        "critical_severity_count": 4.0,
        "high_severity_count": 2.5,
        "medium_severity_count": 1.25,
        "low_severity_count": 0.5,
        "actionable_count": 1.0,
        "affected_stores_count": 1.2,
    },
    "tie_breakers": [
        "priority_score DESC",
        "emerging_alert_count DESC",
        "max_severity_rank DESC",
        "actionable_count DESC",
        "affected_stores_count DESC",
        "unique_count DESC",
        "issue_type_id ASC",
    ],
    "deduplication_and_locality": (
        "Conservative exact-locality resolution (only unambiguous store locality matches on missing store_id); "
        "identical nonempty normalized texts within the same (store_or_unresolved, week) collapse to one record; "
        "unresolved-store rows are excluded from geographic region counts and reported separately."
    ),
}


def load_validated_oof_precision(root: Path | None = None) -> dict:
    """Load validated temporal OOF actionable precision metrics when available."""
    if root is not None:
        summary_path = root / "reports" / "classification" / "actionability" / "actionability_summary.json"
        if summary_path.exists():
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            for row in data.get("selected_oof_metrics", []):
                if row.get("mode") == "temporal" and row.get("constraint_state") == "nonactionable_category_rule":
                    tp = int(row.get("true_positive", 0))
                    fp = int(row.get("false_positive", 0))
                    return {
                        "source": str(summary_path),
                        "mode": "temporal",
                        "n_records": int(row.get("n_records", 1686)),
                        "escalated_records_oof": tp + fp,
                        "truly_actionable_among_escalated_oof": tp,
                        "actionable_precision": float(row.get("actionable_precision", VALIDATED_OOF_PRECISION["actionable_precision"])),
                        "high_critical_actionable_precision": float(
                            row.get("high_critical_actionable_precision", VALIDATED_OOF_PRECISION["high_critical_actionable_precision"])
                        ),
                        "actionable_f1": float(row.get("positive_f1", VALIDATED_OOF_PRECISION["actionable_f1"])),
                    }
    return dict(VALIDATED_OOF_PRECISION)


def _dedup_key(text: object, feedback_id: object) -> str:
    norm = normalize_text(text)
    return normalized_duplicate_group_id(norm) if norm else f"EMPTY:{feedback_id}"


def _format_quote(text: object, max_chars: int = 165) -> str:
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= max_chars:
        return collapsed
    return collapsed[: max_chars - 3].rstrip() + "..."


def _trend_fields(current_count: int, prev_count: int | None, prev_week_index: int | None) -> dict:
    if prev_count is None:
        return {
            "previous_week_count": None,
            "wow_delta": None,
            "wow_pct": None,
            "trend_arrow": "•",
            "trend_direction": "baseline",
            "trend_label": "Baseline week (no prior week)",
        }
    delta = int(current_count - prev_count)
    label_suffix = f"W{prev_week_index}" if prev_week_index is not None else "prev"
    if prev_count == 0:
        pct = None
        if current_count == 0:
            arrow, direction, label = "▬", "flat", f"0 vs 0 ({label_suffix})"
        else:
            arrow, direction, label = "▲", "up", f"New (+{delta} vs 0 in {label_suffix})"
    else:
        pct = delta / float(prev_count)
        if delta > 0:
            arrow, direction, label = "▲", "up", f"+{delta} ({pct:+.0%}) vs {label_suffix}"
        elif delta < 0:
            arrow, direction, label = "▼", "down", f"{delta} ({pct:+.0%}) vs {label_suffix}"
        else:
            arrow, direction, label = "▬", "flat", f"0 (0%) vs {label_suffix}"
    return {
        "previous_week_count": int(prev_count),
        "wow_delta": delta,
        "wow_pct": round(float(pct), 4) if pct is not None else None,
        "trend_arrow": arrow,
        "trend_direction": direction,
        "trend_label": label,
    }


def _compute_priority_score(
    emerging_alert_count: int,
    sev_counts: dict[str, int],
    actionable_count: int,
    affected_stores_count: int,
) -> float:
    return round(
        2.0 * emerging_alert_count
        + 4.0 * sev_counts["critical"]
        + 2.5 * sev_counts["high"]
        + 1.25 * sev_counts["medium"]
        + 0.5 * sev_counts["low"]
        + 1.0 * actionable_count
        + 1.2 * affected_stores_count,
        4,
    )


def _prepare_feedback_frame(
    feedback: pd.DataFrame,
    predictions: pd.DataFrame,
    stores: pd.DataFrame,
    taxonomy: pd.DataFrame,
    calendar: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Join feedback, predictions, store/region metadata, and deduplicate conservatively."""
    cal = _calendar(calendar)
    fb = feedback.copy()
    fb["created_at_dt"] = pd.to_datetime(fb["created_at"], errors="raise")
    fb["week_start_dt"] = week_start_for_dates(fb["created_at_dt"])
    fb["week_start"] = fb["week_start_dt"].dt.strftime("%Y-%m-%d")
    cal_join = cal[["week_start", "week_index", "week_end"]].copy()
    cal_join["week_start"] = cal_join["week_start"].dt.strftime("%Y-%m-%d")
    fb = fb.merge(cal_join, on="week_start", how="left", validate="many_to_one")
    if fb["week_index"].isna().any():
        raise ValueError("Feedback timestamps do not align with week_calendar.csv")

    preds = predictions[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    if preds["feedback_id"].duplicated().any():
        raise ValueError("predictions feedback_id values must be unique")
    fb = fb.merge(preds, on="feedback_id", how="inner", validate="one_to_one")
    if len(fb) != len(feedback):
        raise ValueError("Every feedback row must have a matching prediction")

    # Apply conservative locality inference only within opened stores up to each week's Sunday.
    stores_copy = stores.copy()
    if "opened_date" in stores_copy.columns:
        stores_copy["opened_date_dt"] = pd.to_datetime(stores_copy["opened_date"], errors="coerce")
    resolved_parts = []
    for monday_str, part in fb.groupby("week_start", sort=True):
        if "opened_date_dt" in stores_copy.columns:
            sunday = pd.Timestamp(monday_str) + pd.Timedelta(days=6)
            eligible = stores_copy[stores_copy["opened_date_dt"].isna() | stores_copy["opened_date_dt"].le(sunday)]
        else:
            eligible = stores_copy
        resolved_parts.append(add_locality_inference(part, eligible))
    fb = pd.concat(resolved_parts, axis=0).sort_index() if resolved_parts else add_locality_inference(fb, stores_copy)

    fb["store_id_resolved_clean"] = fb["store_id_resolved"].fillna("").astype(str).str.strip().str.upper()
    store_meta = stores_copy[["store_id", "store_name", "region", "city", "format"]].drop_duplicates("store_id").copy()
    store_meta["store_id_upper"] = store_meta["store_id"].astype(str).str.strip().str.upper()
    fb = fb.merge(
        store_meta[["store_id_upper", "store_name", "region", "city", "format"]],
        left_on="store_id_resolved_clean",
        right_on="store_id_upper",
        how="left",
    )
    fb["region_resolved"] = fb["region"].fillna("Unresolved / Chain-Wide").astype(str)
    fb["store_name_resolved"] = fb["store_name"].fillna("").astype(str)
    fb["has_resolved_store"] = fb["store_id_resolved_clean"].ne("")

    tax_meta = taxonomy[["issue_type_id", "issue_type", "description", "is_actionable_category", "policy_severity_floor"]].copy()
    tax_meta["issue_type_id"] = tax_meta["issue_type_id"].astype(str).str.strip().str.upper()
    tax_meta["is_actionable_category"] = pd.to_numeric(tax_meta["is_actionable_category"], errors="coerce").fillna(0).astype(int)
    fb["issue_type_id"] = fb["issue_type_id"].fillna("").astype(str).str.strip().str.upper()
    fb = fb.merge(tax_meta, on="issue_type_id", how="left")
    fb["is_actionable_category"] = fb["is_actionable_category"].fillna(0).astype(int)

    # Normalize severity with official policy floors preserved.
    eff_sevs = []
    for raw_s, floor_s, code in zip(fb["severity"], fb["policy_severity_floor"], fb["issue_type_id"]):
        r_sev, _ = normalize_severity(raw_s, default="low")
        f_sev, _ = normalize_severity(floor_s, default="low")
        if code == "IT27" and SEVERITY_ORDER[f_sev] < SEVERITY_ORDER["medium"]:
            f_sev = "medium"
        eff_sevs.append(f_sev if SEVERITY_ORDER[r_sev] < SEVERITY_ORDER[f_sev] else r_sev)
    fb["effective_severity"] = eff_sevs
    fb["severity_rank"] = fb["effective_severity"].map(SEVERITY_ORDER).astype(int)
    fb["actionable_int"] = [
        0 if cat == 0 else normalize_actionable(act)
        for cat, act in zip(fb["is_actionable_category"], fb["actionable"])
    ]

    fb["_dedup_key"] = [_dedup_key(t, fid) for t, fid in zip(fb["text"], fb["feedback_id"])]
    fb["_store_scope"] = np.where(fb["has_resolved_store"], fb["store_id_resolved_clean"], "UNRESOLVED")
    fb_sorted = fb.sort_values(["created_at_dt", "feedback_id"], kind="mergesort")
    dedup = fb_sorted.drop_duplicates(["_store_scope", "week_start", "_dedup_key"], keep="first").copy()
    return fb, dedup


def build_regional_weekly_briefs(
    feedback: pd.DataFrame | Path,
    predictions: pd.DataFrame | Path,
    flags: pd.DataFrame | Path,
    stores: pd.DataFrame | Path,
    taxonomy: pd.DataFrame | Path,
    calendar: pd.DataFrame | Path,
    oof_precision: dict | None = None,
    regions: list[str] | None = None,
    weeks: list[str] | None = None,
    top_n: int = 5,
) -> tuple[list[dict], dict]:
    """Build structured weekly regional brief payloads without using future feedback."""
    fb_df = load_feedback(feedback) if isinstance(feedback, (str, Path)) else feedback.copy()
    pred_df = pd.read_csv(predictions, dtype=str, keep_default_na=False) if isinstance(predictions, (str, Path)) else predictions.copy()
    flags_df = pd.read_csv(flags, dtype=str, keep_default_na=False) if isinstance(flags, (str, Path)) else flags.copy()
    stores_df = load_stores(stores) if isinstance(stores, (str, Path)) else stores.copy()
    tax_df = pd.read_csv(taxonomy, dtype=str, keep_default_na=False) if isinstance(taxonomy, (str, Path)) else taxonomy.copy()
    cal_df = pd.read_csv(calendar, dtype=str, keep_default_na=False) if isinstance(calendar, (str, Path)) else calendar.copy()

    precision_ref = oof_precision or dict(VALIDATED_OOF_PRECISION)
    router = OwnerRouter(tax_df)
    cal_norm = _calendar(cal_df)
    cal_norm["week_start_str"] = cal_norm["week_start"].dt.strftime("%Y-%m-%d")
    cal_norm["week_end_str"] = cal_norm["week_end"].dt.strftime("%Y-%m-%d")
    all_weeks = cal_norm["week_start_str"].tolist()
    week_meta_map = cal_norm.set_index("week_start_str").to_dict("index")

    raw_fb, dedup_fb = _prepare_feedback_frame(fb_df, pred_df, stores_df, tax_df, cal_df)

    # Map emerging flags to store region & week.
    store_region_map = dict(
        zip(
            stores_df["store_id"].astype(str).str.strip().str.upper(),
            stores_df["region"].astype(str).str.strip(),
        )
    )
    store_name_map = dict(
        zip(
            stores_df["store_id"].astype(str).str.strip().str.upper(),
            stores_df["store_name"].astype(str).str.strip(),
        )
    )
    flags_clean = flags_df.copy()
    if not flags_clean.empty:
        flags_clean["as_of_week_start"] = pd.to_datetime(flags_clean["as_of_week_start"]).dt.strftime("%Y-%m-%d")
        flags_clean["store_id"] = flags_clean["store_id"].astype(str).str.strip().str.upper()
        flags_clean["issue_type_id"] = flags_clean["issue_type_id"].astype(str).str.strip().str.upper()
        flags_clean["region"] = flags_clean["store_id"].map(store_region_map).fillna("Unresolved / Chain-Wide")
        flags_clean["confidence_num"] = pd.to_numeric(flags_clean["confidence"], errors="coerce").fillna(0.0)

    official_regions = sorted(stores_df["region"].astype(str).str.strip().unique().tolist())
    target_regions = regions if regions is not None else official_regions
    target_weeks = weeks if weeks is not None else all_weeks

    # Precompute strictly causal per-(region, week, issue) deduplicated counts for fast prior-week lookup.
    region_dedup = dedup_fb[dedup_fb["has_resolved_store"]].copy()
    counts_lookup = (
        region_dedup.groupby(["region_resolved", "week_start", "issue_type_id"], sort=False)
        .size()
        .to_dict()
    )

    briefs: list[dict] = []
    for week_str in target_weeks:
        if week_str not in week_meta_map:
            raise ValueError(f"Requested week {week_str!r} is absent from week_calendar.csv")
        w_idx_pos = all_weeks.index(week_str)
        prev_week_str = all_weeks[w_idx_pos - 1] if w_idx_pos > 0 else None
        w_meta = week_meta_map[week_str]
        prev_w_idx = int(week_meta_map[prev_week_str]["week_index"]) if prev_week_str else None

        # Only rows up to this week's Sunday are visible; current brief only inspects week_str and prev_week_str.
        raw_w = raw_fb[raw_fb["week_start"] == week_str]
        dedup_w = dedup_fb[dedup_fb["week_start"] == week_str]
        unresolved_w = raw_w[~raw_w["has_resolved_store"]]
        unresolved_dedup_w = dedup_w[~dedup_w["has_resolved_store"]]
        flags_w = flags_clean[flags_clean["as_of_week_start"] == week_str] if not flags_clean.empty else pd.DataFrame()

        for region in target_regions:
            reg_raw = raw_w[raw_w["region_resolved"] == region]
            reg_dedup = dedup_w[dedup_w["region_resolved"] == region]
            reg_ops = reg_dedup[reg_dedup["is_actionable_category"] == 1]
            reg_flags = flags_w[flags_w["region"] == region] if not flags_w.empty else pd.DataFrame()
            reg_stores_total = int(stores_df[stores_df["region"] == region]["store_id"].nunique())

            issue_rows = []
            for issue_id, grp in reg_ops.groupby("issue_type_id", sort=True):
                raw_cnt = int(len(reg_raw[reg_raw["issue_type_id"] == issue_id]))
                uniq_cnt = int(len(grp))
                act_cnt = int(grp["actionable_int"].sum())
                sev_vc = grp["effective_severity"].value_counts().to_dict()
                sev_counts = {lvl: int(sev_vc.get(lvl, 0)) for lvl in ("critical", "high", "medium", "low")}
                max_sev = max(
                    [lvl for lvl, cnt in sev_counts.items() if cnt > 0] or ["low"],
                    key=lambda s: SEVERITY_ORDER[s],
                )
                affected_ids = sorted(grp["store_id_resolved_clean"].unique().tolist())
                affected_labels = [
                    f"{sid} ({store_name_map.get(sid, sid)})" for sid in affected_ids
                ]
                matching_flags = (
                    reg_flags[reg_flags["issue_type_id"] == issue_id]
                    if not reg_flags.empty
                    else pd.DataFrame()
                )
                emerging_cnt = int(len(matching_flags))
                emerging_stores = sorted(matching_flags["store_id"].unique().tolist()) if emerging_cnt else []
                max_flag_conf = float(matching_flags["confidence_num"].max()) if emerging_cnt else None

                priority_score = _compute_priority_score(
                    emerging_alert_count=emerging_cnt,
                    sev_counts=sev_counts,
                    actionable_count=act_cnt,
                    affected_stores_count=len(affected_ids),
                )

                prev_cnt = (
                    int(counts_lookup.get((region, prev_week_str, issue_id), 0))
                    if prev_week_str is not None
                    else None
                )
                trend = _trend_fields(uniq_cnt, prev_cnt, prev_w_idx)

                # Deterministic representative quotes from actual deduplicated rows (highest severity/actionability first).
                quote_df = grp.sort_values(
                    ["severity_rank", "actionable_int", "created_at_dt", "feedback_id"],
                    ascending=[False, False, True, True],
                    kind="mergesort",
                ).head(2)
                quotes = [
                    {
                        "feedback_id": str(q.feedback_id),
                        "store_id": str(q.store_id_resolved_clean),
                        "store_name": str(q.store_name_resolved),
                        "channel": str(q.channel),
                        "severity": str(q.effective_severity),
                        "actionable": int(q.actionable_int),
                        "quote": _format_quote(q.text),
                    }
                    for q in quote_df.itertuples(index=False)
                ]

                rec = recommend_for_issue(
                    router=router,
                    issue_type_id=issue_id,
                    severity=max_sev,
                    actionable=1 if (act_cnt > 0 or emerging_cnt > 0) else 0,
                    store_id=affected_ids[0] if affected_ids else None,
                    supporting_feedback_ids=[q["feedback_id"] for q in quotes],
                    is_emerging_alert=emerging_cnt > 0,
                )
                recommended_action = rec["recommended_action"]
                if rec["escalation_level"] == "watch_only_safety_review":
                    recommended_action = (
                        f"Conditional verification required before dispatch (unconfirmed actionable=0 signal): "
                        f"{recommended_action}"
                    )

                tax_row = grp.iloc[0]
                issue_rows.append({
                    "issue_type_id": issue_id,
                    "issue_type": str(tax_row.get("issue_type") or rec["issue_type"]),
                    "issue_description": str(tax_row.get("description") or ""),
                    "priority_score": priority_score,
                    "current_unique_count": uniq_cnt,
                    "current_raw_count": raw_cnt,
                    "duplicate_collapsed_count": max(0, raw_cnt - uniq_cnt),
                    "affected_stores_count": len(affected_ids),
                    "affected_store_ids": affected_ids,
                    "affected_stores_display": ", ".join(affected_labels),
                    **trend,
                    "severity_counts": sev_counts,
                    "max_severity": rec["severity"],
                    "max_severity_rank": SEVERITY_ORDER[rec["severity"]],
                    "actionable_count": act_cnt,
                    "actionable_rate": round(act_cnt / uniq_cnt, 4) if uniq_cnt else 0.0,
                    "is_emerging_alert": emerging_cnt > 0,
                    "emerging_alert_count": emerging_cnt,
                    "emerging_alert_stores": emerging_stores,
                    "emerging_alert_max_confidence": round(max_flag_conf, 4) if max_flag_conf is not None else None,
                    "owner_function": rec["owner_function"],
                    "escalation_level": rec["escalation_level"],
                    "escalation_priority_rank": rec["escalation_priority_rank"],
                    "operational_task_created": rec["operational_task_created"],
                    "recommended_action": recommended_action,
                    "suggested_response_target": rec["suggested_response_target"],
                    "quotes": quotes,
                    "evidence_feedback_ids": [q["feedback_id"] for q in quotes],
                })

            issue_rows.sort(
                key=lambda r: (
                    -r["priority_score"],
                    -r["emerging_alert_count"],
                    -r["max_severity_rank"],
                    -r["actionable_count"],
                    -r["affected_stores_count"],
                    -r["current_unique_count"],
                    r["issue_type_id"],
                )
            )
            top_issues = issue_rows[:top_n]
            for idx, item in enumerate(top_issues, start=1):
                item["rank"] = idx

            reg_prev_total = (
                sum(
                    cnt
                    for (r_name, w_name, _), cnt in counts_lookup.items()
                    if r_name == region and w_name == prev_week_str
                )
                if prev_week_str is not None
                else None
            )
            reg_total_trend = _trend_fields(int(len(reg_ops)), reg_prev_total, prev_w_idx)

            briefs.append({
                "region": region,
                "week_index": int(w_meta["week_index"]),
                "week_start": week_str,
                "week_end": w_meta["week_end_str"],
                "labelled_period": str(w_meta.get("labelled_period", "")),
                "stores_in_region": reg_stores_total,
                "is_quiet_week": len(top_issues) == 0,
                "summary": {
                    "raw_feedback_count": int(len(reg_raw)),
                    "unique_feedback_count": int(len(reg_dedup)),
                    "operational_unique_count": int(len(reg_ops)),
                    "operational_actionable_count": int(reg_ops["actionable_int"].sum()) if len(reg_ops) else 0,
                    "non_issue_count": int((reg_dedup["is_actionable_category"] == 0).sum()) if len(reg_dedup) else 0,
                    "high_or_critical_count": int(reg_ops["effective_severity"].isin(["high", "critical"]).sum()) if len(reg_ops) else 0,
                    "emerging_alerts_in_region": int(len(reg_flags)),
                    "distinct_operational_issues": int(len(issue_rows)),
                    "operational_trend": reg_total_trend,
                },
                "emerging_alerts_detail": [
                    {
                        "store_id": str(f.store_id),
                        "store_name": store_name_map.get(str(f.store_id), str(f.store_id)),
                        "issue_type_id": str(f.issue_type_id),
                        "confidence": round(float(f.confidence_num), 4),
                        "evidence_feedback_ids": str(f.evidence_feedback_ids),
                    }
                    for f in reg_flags.itertuples(index=False)
                ]
                if not reg_flags.empty
                else [],
                "unresolved_store_context": {
                    "chain_raw_unresolved_feedback_in_week": int(len(unresolved_w)),
                    "chain_unique_unresolved_feedback_in_week": int(len(unresolved_dedup_w)),
                    "central_digital_unresolved_count": int(
                        unresolved_dedup_w["issue_type_id"].isin([f"IT{i:02d}" for i in range(23, 30)]).sum()
                    )
                    if len(unresolved_dedup_w)
                    else 0,
                    "store_scoped_unresolved_count": int(
                        unresolved_dedup_w["issue_type_id"].isin([f"IT{i:02d}" for i in range(1, 23)] + ["IT30"]).sum()
                    )
                    if len(unresolved_dedup_w)
                    else 0,
                    "note": (
                        "Feedback without a provided or unambiguous locality-matched store_id is excluded from "
                        "regional store counts to avoid cross-region misattribution."
                    ),
                },
                "top_issues": top_issues,
                "escalation_rule": {
                    "policy_floors": "IT04, IT06, IT08, IT10, IT16, IT17, IT18 >= high; IT27 >= medium.",
                    "tiers": (
                        "L4: actionable critical (same-day escalation); L3: actionable high / safety floor (24h target); "
                        "L2: actionable medium or validated emerging alert (48-72h target); L1: actionable low (weekly review); "
                        "Watch-Only: unconfirmed safety signal (actionable=0, requires verification before dispatch)."
                    ),
                },
                "precision_statement": {
                    **precision_ref,
                    "scope_note": (
                        "Actionable precision is measured on expanding-window temporal OOF validation (weeks 7-13, n=1,686; "
                        "fold 4 was previously inspected during model confirmation), NOT in-sample training scores. Weekly feedback counts and severity breakdowns use retrospective full-period "
                        "predictions (R5_predictions.csv), whereas emerging-issue flags (R5_emerging_flags.csv) are generated strictly causally."
                    ),
                },
            })

    metadata = {
        "regions": target_regions,
        "weeks": target_weeks,
        "brief_count": len(briefs),
        "top_n": top_n,
        "ranking_methodology": RANKING_METHODOLOGY,
        "precision_statement": precision_ref,
    }
    return briefs, metadata
