"""Historical dashboard data and fresh app-owned live-data query composition."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from dashboard.data_loader import (
    UNRESOLVED_REGION_LABEL,
    compute_overview_kpis,
    load_dashboard_bundle,
)
from policy import OwnerRouter, recommend_for_issue


class DashboardDataService:
    """Load immutable organizer history once and query SQLite live rows per call."""

    def __init__(self, project_root: Path, feedback_store):
        self.root = Path(project_root).resolve()
        self.feedback_store = feedback_store
        self.bundle = load_dashboard_bundle(self.root)
        self.store_regions = {
            str(row.store_id).strip().upper(): str(row.region).strip()
            for row in self.bundle.stores.itertuples(index=False)
        }
        self.store_meta = self.bundle.stores.set_index(self.bundle.stores["store_id"].astype(str).str.strip().str.upper())
        self.router = OwnerRouter(self.bundle.taxonomy)

    @staticmethod
    def _historical_frame(bundle) -> pd.DataFrame:
        frame = bundle.feedback.copy()
        frame["source"] = "historical"
        frame["provenance"] = "historical_causal"
        frame["submitted_at"] = pd.NaT
        frame["persisted"] = False
        frame["created_at_dt"] = pd.to_datetime(frame["created_at"], utc=True, errors="coerce")
        frame["store_id_original"] = frame["store_id"]
        frame["severity"] = frame["effective_severity"]
        frame["actionable"] = frame["actionable_int"].astype(bool)
        frame["region"] = frame["region"].fillna(UNRESOLVED_REGION_LABEL)
        frame["store_id_resolved"] = frame["store_id_resolved_clean"].replace("", pd.NA)
        frame["confidence"] = None
        return frame

    def _live_frame(self) -> pd.DataFrame:
        rows = self.feedback_store.all_records()
        if not rows:
            # Keep an empty live source schema compatible with filters and sorting.
            frame = self._historical_frame(self.bundle).iloc[0:0].copy()
            frame["source"] = "live"
            frame["provenance"] = "live_unscored"
            frame["persisted"] = False
            return frame
        frame = pd.DataFrame(rows)
        frame["source"] = "live"
        frame["provenance"] = "live_unscored"
        frame["created_at_dt"] = pd.to_datetime(frame["created_at"], utc=True, errors="coerce")
        frame["week_start"] = (frame["created_at_dt"].dt.floor("D") - pd.to_timedelta(frame["created_at_dt"].dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")
        frame["week_index"] = pd.NA
        frame["store_id_resolved_clean"] = frame["store_id_resolved"].fillna("").astype(str).str.strip().str.upper()
        frame["has_resolved_store"] = frame["store_id_resolved_clean"].ne("") & frame["region"].notna()
        frame["region"] = frame["region"].fillna(UNRESOLVED_REGION_LABEL)
        frame["store_name"] = frame["store_id_resolved_clean"].map(
            self.bundle.stores.set_index(self.bundle.stores["store_id"].astype(str).str.strip().str.upper())["store_name"]
        ).fillna("")
        frame["store_display"] = frame.apply(
            lambda row: f"{row['store_id_resolved_clean']} — {row['store_name']}" if row["has_resolved_store"] else UNRESOLVED_REGION_LABEL,
            axis=1,
        )
        frame["issue_type_id"] = frame["issue_type_id"].astype(str).str.upper()
        frame["effective_severity"] = frame["severity"].astype(str).str.lower()
        frame["actionable_int"] = frame["actionable"].astype(bool).astype(int)
        frame["is_actionable_category"] = (~frame["issue_type_id"].str.startswith("NI")).astype(int)
        frame["is_high_critical"] = frame["effective_severity"].isin(["high", "critical"])
        frame["issue_type"] = frame["issue_type"].fillna("Unknown")
        frame["created_at"] = frame["created_at"].astype(str)
        frame["store_id_original"] = frame["store_id_original"].fillna("")
        return frame

    def records(self, source: str = "all") -> pd.DataFrame:
        historical = self._historical_frame(self.bundle)
        if source == "historical":
            return historical
        live = self._live_frame()
        if source == "live":
            return live
        combined = pd.concat([historical, live], ignore_index=True, sort=False)
        # History wins any unexpected ID collision, making combined counts deterministic.
        return combined.drop_duplicates("feedback_id", keep="first").reset_index(drop=True)

    @staticmethod
    def filter_frame(frame: pd.DataFrame, filters: dict[str, Any]) -> pd.DataFrame:
        if frame.empty:
            return frame.copy()
        mask = pd.Series(True, index=frame.index)
        if filters.get("region"):
            mask &= frame["region"].astype(str).eq(filters["region"])
        if filters.get("week_start"):
            mask &= frame["week_start"].astype(str).eq(filters["week_start"])
        if filters.get("store_id"):
            if filters["store_id"] == UNRESOLVED_REGION_LABEL:
                mask &= ~frame["has_resolved_store"].fillna(False)
            else:
                mask &= frame["store_id_resolved_clean"].astype(str).eq(filters["store_id"].strip().upper())
        if filters.get("severity"):
            mask &= frame["effective_severity"].astype(str).str.lower().eq(filters["severity"].lower())
        if filters.get("actionable") is not None:
            mask &= frame["actionable_int"].astype(int).eq(int(filters["actionable"]))
        if filters.get("channel"):
            mask &= frame["channel"].fillna("").astype(str).str.casefold().eq(filters["channel"].casefold())
        if filters.get("search"):
            term = filters["search"].casefold()
            mask &= (
                frame["text"].fillna("").astype(str).str.casefold().str.contains(re.escape(term), regex=True)
                | frame["feedback_id"].fillna("").astype(str).str.casefold().str.contains(re.escape(term), regex=True)
            )
        return frame.loc[mask].copy()

    def filtered_records(self, source: str, filters: dict[str, Any]) -> pd.DataFrame:
        return self.filter_frame(self.records(source), filters)

    def feedback_payload(self, row: pd.Series | dict) -> dict:
        """Normalize one historical or live frame row to the API feedback schema."""
        data = row.to_dict() if isinstance(row, pd.Series) else dict(row)
        source = str(data.get("source", "historical"))
        issue_id = str(data.get("issue_type_id", ""))
        severity = str(data.get("effective_severity", data.get("severity", "low"))).lower()
        actionable = bool(data.get("actionable_int", data.get("actionable", False)))
        store_resolved = _nullable(data.get("store_id_resolved"))
        if source == "live":
            recommendation = {key: data.get(key) for key in (
                "owner_function", "escalation_level", "priority_rank", "operational_task_created",
                "recommended_action", "suggested_response_target",
            )}
        else:
            recommendation = recommend_for_issue(
                self.router, issue_id, severity, actionable,
                store_id=store_resolved,
                supporting_feedback_ids=[str(data.get("feedback_id", ""))],
            )
        created_at = data.get("created_at")
        if isinstance(created_at, pd.Timestamp):
            created_at = created_at.isoformat()
        submitted_at = data.get("submitted_at")
        if isinstance(submitted_at, pd.Timestamp):
            submitted_at = submitted_at.isoformat()
        if pd.isna(submitted_at) if not isinstance(submitted_at, (dict, list)) else False:
            submitted_at = None
        rating = data.get("rating")
        if rating is None or (isinstance(rating, str) and not rating.strip()) or pd.isna(rating):
            rating = None
        elif rating is not None:
            rating = int(float(rating))
        return {
            "feedback_id": str(data["feedback_id"]), "text": str(data.get("text", "")),
            "channel": _nullable(data.get("channel")), "rating": rating,
            "created_at": created_at,
            "submitted_at": submitted_at,
            "issue_type_id": issue_id, "issue_type": str(data.get("issue_type", "Unknown")),
            "severity": severity, "actionable": actionable,
            "owner_function": str(recommendation["owner_function"]),
            "store_id_original": _nullable(data.get("store_id_original", data.get("store_id"))),
            "store_id_resolved": store_resolved,
            "store_id_provenance": str(data.get("store_id_provenance", "no_store_master")),
            "escalation_level": str(recommendation["escalation_level"]),
            "priority_rank": int(recommendation.get("priority_rank", recommendation.get("escalation_priority_rank", 0))),
            "operational_task_created": bool(recommendation["operational_task_created"]),
            "recommended_action": str(recommendation["recommended_action"]),
            "suggested_response_target": str(recommendation["suggested_response_target"]),
            "confidence": data.get("confidence") if isinstance(data.get("confidence"), dict) else None,
            "created_by": _nullable(data.get("created_by")), "persisted": source == "live",
            "region": str(data.get("region", UNRESOLVED_REGION_LABEL)),
            "provenance": str(data.get("provenance", "historical_causal")),
            "source": source,
        }

    def overview(self, source: str, filters: dict[str, Any]) -> dict:
        feedback = self.filtered_records(source, filters)
        flags = self.bundle.flags.copy()
        if source == "live":
            # Live complaints do not generate official historical emerging alerts.
            flags = flags.iloc[0:0]
        if not flags.empty:
            flag_filters = {k: v for k, v in filters.items() if k in {"region", "week_start", "store_id", "severity"}}
            if filters.get("channel"):
                accepted_ids = set(feedback["feedback_id"].astype(str))
                evidence_ids = set()
                for value in flags["evidence_feedback_ids"].fillna("").astype(str):
                    evidence_ids.update(item.strip() for item in value.replace(",", ";").split(";") if item.strip())
                evidence_by_channel = self.bundle.feedback[
                    self.bundle.feedback["feedback_id"].astype(str).isin(accepted_ids)
                    & self.bundle.feedback["channel"].astype(str).str.casefold().eq(filters["channel"].casefold())
                ]
                accepted_ids = set(evidence_by_channel["feedback_id"].astype(str))
                flags = flags[flags["evidence_feedback_ids"].fillna("").astype(str).map(
                    lambda ids: bool(set(ids.replace(",", ";").split(";")) & accepted_ids)
                )]
            if flag_filters.get("week_start"):
                flags = flags[flags["as_of_week_start"].astype(str).eq(flag_filters["week_start"])]
            if flag_filters.get("region"):
                flags = flags[flags["region"].astype(str).eq(flag_filters["region"])]
            if flag_filters.get("store_id"):
                if flag_filters["store_id"] == UNRESOLVED_REGION_LABEL:
                    flags = flags.iloc[0:0]
                else:
                    flags = flags[flags["store_id"].astype(str).eq(flag_filters["store_id"].upper())]
            if flag_filters.get("severity"):
                flags = flags[flags["effective_severity"].astype(str).str.lower().eq(flag_filters["severity"].lower())]
        kpis = compute_overview_kpis(feedback, flags)
        historical_count = int(feedback["source"].eq("historical").sum()) if not feedback.empty else 0
        live_count = int(feedback["source"].eq("live").sum()) if not feedback.empty else 0
        week_group = feedback.groupby(["week_start", "source"], dropna=False).agg(
            feedback_count=("feedback_id", "nunique"), operational_issues=("is_actionable_category", "sum"),
            actionable_feedback=("actionable_int", "sum"),
        ).reset_index() if not feedback.empty else pd.DataFrame(columns=["week_start", "source", "feedback_count", "operational_issues", "actionable_feedback"])
        weekly = []
        for week, group in week_group.groupby("week_start", sort=True):
            weekly.append({
                "week_start": str(week),
                "historical_count": int(group.loc[group["source"] == "historical", "feedback_count"].sum()),
                "live_count": int(group.loc[group["source"] == "live", "feedback_count"].sum()),
                "total_feedback": int(group["feedback_count"].sum()),
                "operational_issues": int(group["operational_issues"].sum()),
                "actionable_feedback": int(group["actionable_feedback"].sum()),
            })
        if feedback.empty:
            issue_rows, region_rows = [], []
            severity_rows, department_rows = [], []
        else:
            issue_rows = feedback.groupby(["issue_type_id", "issue_type"], dropna=False).agg(
                count=("feedback_id", "nunique"), actionable=("actionable_int", "sum"),
                high_critical=("is_high_critical", "sum"),
            ).reset_index().sort_values(["count", "issue_type_id"], ascending=[False, True]).to_dict("records")
            region_rows = feedback.groupby("region", dropna=False).agg(
                total_feedback=("feedback_id", "nunique"), operational_issues=("is_actionable_category", "sum"),
                high_critical=("is_high_critical", "sum"), actionable=("actionable_int", "sum"),
            ).reset_index().sort_values("region").to_dict("records")
            severity_rows = feedback.groupby("effective_severity")["feedback_id"].nunique().rename("count").reset_index().rename(
                columns={"effective_severity": "severity"}
            ).to_dict("records")
            department_rows = feedback.groupby("owner_function", dropna=False).agg(
                assigned=("feedback_id", "nunique"), actionable=("actionable_int", "sum"),
            ).reset_index().to_dict("records")
        if flags.empty:
            alert_summary = []
        else:
            alert_summary = flags.groupby(["owner_function", "effective_severity"], dropna=False).size().unstack(fill_value=0)
            for severity in ("critical", "high", "medium", "low"):
                if severity not in alert_summary:
                    alert_summary[severity] = 0
            alert_summary = alert_summary[["critical", "high", "medium", "low"]].reset_index().to_dict("records")
        recent_alerts = self.emerging_issues(filters, max_items=5) if source != "live" else []
        return {
            **kpis,
            "historical_feedback_count": historical_count,
            "live_feedback_count": live_count,
            "weekly_trends": weekly,
            "issue_distribution": issue_rows,
            "regional_comparison": region_rows,
            "severity_distribution": severity_rows,
            "department_distribution": department_rows,
            "alert_summary": alert_summary,
            "recent_alerts": recent_alerts,
            "source": source,
            "source_provenance": {"historical": "immutable organiser feedback joined to official causal R5_predictions.csv", "live": "SQLite app records; live_unscored and excluded from evaluation"},
        }

    def filtered_flags(self, filters: dict[str, Any]) -> pd.DataFrame:
        flags = self.bundle.flags.copy()
        if flags.empty:
            return flags
        for key, column in (("region", "region"), ("week_start", "as_of_week_start"), ("severity", "effective_severity")):
            if filters.get(key):
                val = filters[key].lower() if key == "severity" else filters[key]
                flags = flags[flags[column].astype(str).str.lower().eq(val.lower())]
        if filters.get("store_id"):
            if filters["store_id"] == UNRESOLVED_REGION_LABEL:
                return flags.iloc[0:0]
            flags = flags[flags["store_id"].astype(str).eq(filters["store_id"].strip().upper())]
        if filters.get("channel"):
            desired = filters["channel"].casefold()
            matching_ids = set(self.bundle.feedback.loc[
                self.bundle.feedback["channel"].astype(str).str.casefold().eq(desired), "feedback_id"
            ].astype(str))
            flags = flags[flags["evidence_feedback_ids"].fillna("").astype(str).map(
                lambda ids: bool(set(ids.replace(",", ";").split(";")) & matching_ids)
            )]
        return flags.copy()

    def emerging_issues(self, filters: dict[str, Any], max_items: int | None = None) -> list[dict]:
        flags = self.filtered_flags(filters)
        if max_items is not None:
            flags = flags.sort_values(
                ["as_of_week_start", "confidence", "store_id", "issue_type_id"],
                ascending=[False, False, True, True], kind="mergesort",
            ).head(max_items)
        historical = self.bundle.feedback
        output = []
        for alert in flags.itertuples(index=False):
            week = str(alert.as_of_week_start)
            store = str(alert.store_id).strip().upper()
            issue = str(alert.issue_type_id).strip().upper()
            current_store = historical[
                historical["store_id_resolved_clean"].eq(store) & historical["week_start"].astype(str).eq(week)
            ]
            current_issue = current_store[current_store["issue_type_id"].eq(issue)]
            prior_store = historical[
                historical["store_id_resolved_clean"].eq(store) & historical["week_start"].astype(str).lt(week)
            ]
            prior_issue = prior_store[prior_store["issue_type_id"].eq(issue)]
            current_volume = int(current_store["feedback_id"].nunique())
            prior_volume = int(prior_store["feedback_id"].nunique())
            evidence_ids = [part.strip() for part in str(alert.evidence_feedback_ids).replace(",", ";").split(";") if part.strip()]
            evidence = historical[historical["feedback_id"].astype(str).isin(evidence_ids)].copy()
            evidence = evidence[
                evidence["store_id_resolved_clean"].eq(store)
                & evidence["week_start"].astype(str).eq(week)
                & evidence["issue_type_id"].eq(issue)
            ]
            evidence_rows = [{
                "feedback_id": str(row.feedback_id), "text": str(row.text), "channel": str(row.channel),
                "created_at": str(row.created_at), "severity": str(row.effective_severity),
                "actionable": bool(row.actionable_int), "store_id_original": _nullable(row.store_id),
                "store_id_resolved": store, "store_id_provenance": str(row.store_id_provenance),
                "source": "historical",
            } for row in evidence.itertuples(index=False)]
            if len({item["feedback_id"] for item in evidence_rows}) < 2:
                # The official evidence validator requires two distinct eligible records.
                continue
            eligible_evidence_ids = list(dict.fromkeys(item["feedback_id"] for item in evidence_rows))
            rec = recommend_for_issue(
                self.router, issue, alert.effective_severity, 1, store_id=store,
                supporting_feedback_ids=eligible_evidence_ids, is_emerging_alert=True,
            )
            output.append({
                "as_of_week_start": week, "store_id": store,
                "store_name": str(alert.store_name), "region": str(alert.region),
                "issue_type_id": issue, "issue_type": str(alert.issue_type),
                "confidence": float(alert.confidence), "confidence_type": "heuristic_not_probability",
                "evidence_feedback_ids": eligible_evidence_ids, "evidence": evidence_rows,
                "current_issue_count": int(current_issue["feedback_id"].nunique()),
                "current_store_feedback_volume": current_volume,
                "current_complaint_rate": current_issue["feedback_id"].nunique() / current_volume if current_volume else 0.0,
                "historical_issue_count": int(prior_issue["feedback_id"].nunique()),
                "historical_feedback_volume": prior_volume,
                "historical_complaint_rate": prior_issue["feedback_id"].nunique() / prior_volume if prior_volume else None,
                "historical_support_weeks": int(prior_store["week_start"].nunique()),
                "effective_severity": str(alert.effective_severity),
                "actionable_count": int(current_issue["actionable_int"].sum()),
                "high_count": int(current_issue["effective_severity"].eq("high").sum()),
                "critical_count": int(current_issue["effective_severity"].eq("critical").sum()),
                "owner_function": rec["owner_function"], "escalation_level": rec["escalation_level"],
                "priority_rank": rec["escalation_priority_rank"],
                "recommended_action": rec["recommended_action"],
                "suggested_response_target": rec["suggested_response_target"],
                "source": "historical", "provenance": "official_causal_emerging_flags",
            })
        return output

    def owner_routing(self, source: str, filters: dict[str, Any], limit: int = 50, offset: int = 0) -> dict:
        frame = self.filtered_records(source, filters)
        if frame.empty:
            return {"total_records": 0, "actionable_tasks": 0, "watch_only_records": 0, "monitor_records": 0, "suppressed_nonissues": 0,
                    "department_distribution": [], "priority_distribution": [], "items": [], "source": source,
                    "source_counts": {"historical": 0, "live": 0}, "limit": limit, "offset": offset, "next_offset": None}
        operational = frame["is_actionable_category"].astype(int).eq(1)
        actionable = frame["actionable_int"].astype(int).eq(1)
        highcrit = frame["is_high_critical"].astype(bool)
        frame["disposition"] = "monitor_only"
        frame.loc[~operational, "disposition"] = "suppressed_nonissue"
        frame.loc[operational & ~actionable & highcrit, "disposition"] = "watch_only"
        frame.loc[operational & actionable, "disposition"] = "actionable_task"
        # Policy priority is derived for the small set of unique historical combinations.
        historical = frame[frame["source"].eq("historical")]
        priority_lookup: dict[tuple, int] = {}
        for key, group in historical.groupby(["issue_type_id", "effective_severity", "actionable_int", "has_resolved_store"], dropna=False):
            issue, severity, actionable_value, resolved = key
            store_id = str(group.iloc[0]["store_id_resolved_clean"]) if resolved else None
            recommendation = recommend_for_issue(self.router, issue, severity, actionable_value, store_id=store_id)
            priority_lookup[key] = int(recommendation["escalation_priority_rank"])
        frame["priority"] = frame.apply(
            lambda row: int(row.get("priority_rank", 0)) if row["source"] == "live" else priority_lookup[(row["issue_type_id"], row["effective_severity"], int(row["actionable_int"]), bool(row["has_resolved_store"]))],
            axis=1,
        )
        dept_counts = frame.groupby(["owner_function", "disposition"], dropna=False)["feedback_id"].nunique().unstack(fill_value=0)
        for disposition in ("actionable_task", "watch_only", "monitor_only", "suppressed_nonissue"):
            if disposition not in dept_counts:
                dept_counts[disposition] = 0
        department_distribution = [{
            "owner_function": str(owner),
            "actionable": int(row["actionable_task"]),
            "watch_only": int(row["watch_only"]),
            "monitor_only": int(row["monitor_only"]),
            "non_issue": int(row["suppressed_nonissue"]),
            "total": int(row.sum()),
        } for owner, row in dept_counts.sort_index().iterrows()]
        priority_counts = frame.groupby("priority")["feedback_id"].nunique().sort_index()
        priority_distribution = [{"priority_rank": int(priority), "label": f"P{int(priority)}", "count": int(count), "records": int(count)} for priority, count in priority_counts.items()]
        actionable_task_count = int(frame["disposition"].eq("actionable_task").sum())
        watch_only_count = int(frame["disposition"].eq("watch_only").sum())
        monitor_count = int(frame["disposition"].eq("monitor_only").sum())
        suppressed_count = int(frame["disposition"].eq("suppressed_nonissue").sum())
        frame = frame.sort_values(["created_at_dt", "feedback_id"], ascending=[False, True], kind="mergesort")
        total_records = int(frame["feedback_id"].nunique())
        source_counts = {"historical": int(frame["source"].eq("historical").sum()), "live": int(frame["source"].eq("live").sum())}
        frame = frame.iloc[offset:offset + limit]
        items = []
        for row in frame.itertuples(index=False):
            if row.source == "live":
                recommendation = {"owner_function": row.owner_function, "escalation_level": row.escalation_level,
                                  "escalation_priority_rank": row.priority, "operational_task_created": row.operational_task_created,
                                  "recommended_action": row.recommended_action, "suggested_response_target": row.suggested_response_target}
            else:
                recommendation = recommend_for_issue(self.router, row.issue_type_id, row.effective_severity,
                                                     row.actionable_int, store_id=row.store_id_resolved_clean or None,
                                                     supporting_feedback_ids=[str(row.feedback_id)])
            routing = recommend_for_issue(
                self.router, row.issue_type_id, row.effective_severity, row.actionable_int,
                store_id=row.store_id_resolved_clean or None,
                supporting_feedback_ids=[str(row.feedback_id)],
            )
            items.append({
                "feedback_id": str(row.feedback_id), "source": str(row.source), "region": str(row.region),
                "store_id_resolved": _nullable(row.store_id_resolved), "issue_type_id": str(row.issue_type_id),
                "issue_type": str(row.issue_type), "severity": str(row.effective_severity),
                "actionable": bool(row.actionable_int), "disposition": str(row.disposition),
                "store_routing_status": str(routing["store_routing_status"]),
                "owner_function": str(recommendation["owner_function"]),
                "priority_rank": int(recommendation["escalation_priority_rank"]),
                "escalation_level": str(recommendation["escalation_level"]),
                "operational_task_created": bool(recommendation["operational_task_created"]),
                "recommended_action": str(recommendation["recommended_action"]),
                "suggested_response_target": str(recommendation["suggested_response_target"]),
            })
        return {
            "total_records": total_records,
            "actionable_tasks": actionable_task_count,
            "watch_only_records": watch_only_count,
            "monitor_records": monitor_count,
            "suppressed_nonissues": suppressed_count,
            "department_distribution": department_distribution,
            "priority_distribution": priority_distribution,
            "items": items,
            "source": source,
            "source_counts": source_counts,
            "limit": limit,
            "offset": offset,
            "next_offset": offset + len(items) if offset + len(items) < total_records else None,
        }

    def brief(self, region: str, week_start: str) -> dict | None:
        bundle = self.bundle.briefs_bundle
        if not bundle or not bundle.get("briefs"):
            return None
        return next((item for item in bundle["briefs"] if item["region"] == region and item["week_start"] == week_start), None)

    def model_performance(self) -> dict:
        metrics = self.bundle.consolidated_metrics
        if not metrics:
            return {"provenance": "unavailable", "freshly_computed": False, "scopes": {"hidden_test": "unknown"}, "limitations": []}
        detector = metrics.get("emerging_detection_and_official_evaluation", {})
        provenance = metrics.get("evaluation_provenance", {})
        return {
            "provenance": provenance.get("source", "validated saved evaluation summary"),
            "freshly_computed": bool(provenance.get("freshly_computed", False)),
            "snapshot_matches_current_submission": provenance.get("matches_current_submission", None),
            "temporal_oof": metrics.get("classification_temporal_oof"),
            "baseline_comparison": metrics.get("baseline_comparison", []),
            "full_public_in_sample": detector.get("full_public_in_sample_experiment"),
            "official_public_causal": detector.get("official_public_causal_submission"),
            "public_incident_detection": {
                key: detector.get(key) for key in (
                    "public_incident_id", "public_incident_first_matching_flag",
                    "public_incident_lead_weeks", "public_lead_score",
                )
            },
            "limitations": metrics.get("limitations_and_disclosures", []),
            "hidden_test": "unknown",
        }


def _nullable(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None
