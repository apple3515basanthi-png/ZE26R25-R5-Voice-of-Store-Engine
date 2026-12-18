"""Validate Step 8 policy, owner routing, escalation, and recommendations."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from policy import (
    OwnerRouter,
    build_alert_recommendations,
    build_feedback_recommendations,
)
from preprocessing.data import load_feedback, load_stores


def run_policy_validation(root: Path, out_dir: Path) -> dict:
    started = perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir = root / "data"
    sub_dir = root / "submission"

    taxonomy = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    stores = load_stores(data_dir / "store_master.csv")
    feedback = load_feedback(data_dir / "feedback.csv", data_dir / "store_master.csv")
    predictions = pd.read_csv(sub_dir / "R5_predictions.csv", dtype=str, keep_default_na=False)
    flags = pd.read_csv(sub_dir / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)

    router = OwnerRouter(taxonomy)
    routing_table = router.routing_table()
    routing_table.to_csv(out_dir / "owner_routing_table.csv", index=False)

    # Verify all 33 official categories match taxonomy exactly
    official_rows = routing_table[routing_table["mapping_source"] != "proposed_fallback"]
    if len(official_rows) != 33 or set(official_rows["issue_type_id"]) != set(taxonomy["issue_type_id"]):
        raise AssertionError("Routing table does not cover all 33 official categories")

    fb_recs = build_feedback_recommendations(feedback, predictions, taxonomy, stores=stores)
    alert_recs = build_alert_recommendations(flags, feedback, predictions, taxonomy, stores=stores)
    alert_recs.to_csv(out_dir / "alert_recommendations.csv", index=False)

    # Guard assertions on Step 8 policy invariants
    non_issue = fb_recs[fb_recs["is_actionable_category"] == 0]
    if non_issue["operational_task_created"].any():
        raise AssertionError("Non-issue feedback generated operational tasks")
    non_act = fb_recs[fb_recs["actionable"] == 0]
    if non_act["operational_task_created"].any():
        raise AssertionError("Non-actionable feedback generated operational tasks")
    if int(fb_recs["policy_floor_applied"].sum()) != 0:
        raise AssertionError("Existing R5_predictions.csv violated taxonomy severity floors")

    fb_summary = {
        "total_feedback_records": int(len(fb_recs)),
        "operational_tasks_created": int(fb_recs["operational_task_created"].sum()),
        "suppressed_non_actionable_or_non_issue": int((~fb_recs["operational_task_created"]).sum()),
        "non_issue_records": int(len(non_issue)),
        "non_issue_tasks_created": int(non_issue["operational_task_created"].sum()),
        "non_actionable_tasks_created": int(non_act["operational_task_created"].sum()),
        "policy_floor_overrides_needed": int(fb_recs["policy_floor_applied"].sum()),
        "by_owner_function": {str(k): int(v) for k, v in fb_recs["owner_function"].value_counts().items()},
        "by_escalation_level": {str(k): int(v) for k, v in fb_recs["escalation_level"].value_counts().items()},
        "by_effective_severity": {str(k): int(v) for k, v in fb_recs["severity"].value_counts().items()},
        "by_store_routing_status": {str(k): int(v) for k, v in fb_recs["store_routing_status"].value_counts().items()},
    }
    (out_dir / "feedback_routing_summary.json").write_text(json.dumps(fb_summary, indent=2), encoding="utf-8")

    alert_summary = {
        "total_emerging_alerts": int(len(alert_recs)),
        "operational_tasks_created": int(alert_recs["operational_task_created"].sum()) if len(alert_recs) else 0,
        "safety_or_policy_priority_alerts": int(alert_recs["is_safety_or_policy_priority"].sum()) if len(alert_recs) else 0,
        "by_owner_function": {str(k): int(v) for k, v in alert_recs["owner_function"].value_counts().items()},
        "by_escalation_level": {str(k): int(v) for k, v in alert_recs["escalation_level"].value_counts().items()},
        "by_effective_severity": {str(k): int(v) for k, v in alert_recs["severity"].value_counts().items()},
    }

    # Select representative examples across escalation/routing types
    examples = {
        "emerging_safety_alert_L3_or_L4": alert_recs[alert_recs["is_safety_or_policy_priority"]].head(2).to_dict("records"),
        "emerging_digital_or_supply_alert": alert_recs[alert_recs["owner_function"].isin(["Digital", "Supply Chain"])].head(2).to_dict("records"),
        "individual_critical_feedback": fb_recs[fb_recs["severity"] == "critical"].head(1).to_dict("records"),
        "individual_it27_medium_floor": fb_recs[fb_recs["issue_type_id"] == "IT27"].head(1).to_dict("records"),
        "individual_watch_only_safety_non_actionable": fb_recs[fb_recs["escalation_level"] == "watch_only_safety_review"].head(1).to_dict("records"),
        "individual_suppressed_non_issue": fb_recs[fb_recs["escalation_level"] == "no_action"].head(1).to_dict("records"),
    }

    summary = {
        "step": "8",
        "taxonomy_categories_covered": int(len(official_rows)),
        "official_owner_functions": sorted(official_rows["owner_function"].unique().tolist()),
        "proposed_fallbacks_documented": [
            "Unknown/unmapped issue_type_id -> 'Triage / Store Ops Review' (is_actionable_category=0, floor=low)",
            "Store-scoped IT01-IT22/IT30 without resolved store_id -> retains official owner_function with 'unresolved_store_needs_regional_triage' fallback note",
        ],
        "feedback_routing_summary": fb_summary,
        "alert_routing_summary": alert_summary,
        "representative_examples": examples,
        "runtime_seconds": perf_counter() - started,
    }
    (out_dir / "policy_validation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "reports" / "policy")
    args = parser.parse_args()
    summary = run_policy_validation(args.root, args.out_dir)
    print(
        f"Step 8 policy validation complete in {summary['runtime_seconds']:.2f}s: "
        f"{summary['taxonomy_categories_covered']} categories covered, "
        f"{summary['feedback_routing_summary']['operational_tasks_created']}/{summary['feedback_routing_summary']['total_feedback_records']} feedback tasks created, "
        f"{summary['alert_routing_summary']['total_emerging_alerts']} alert recommendations written to {args.out_dir}"
    )


if __name__ == "__main__":
    main()
