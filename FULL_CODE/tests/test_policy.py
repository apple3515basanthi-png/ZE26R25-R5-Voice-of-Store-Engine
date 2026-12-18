from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from policy import (
    ISSUE_ACTION_TEMPLATES,
    OwnerRouter,
    build_alert_recommendations,
    build_feedback_recommendations,
    recommend_for_issue,
)


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.taxonomy = pd.read_csv(ROOT / "data" / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
        cls.router = OwnerRouter(cls.taxonomy)

    def test_full_taxonomy_coverage_and_official_owners(self):
        self.assertEqual(len(self.router.known_issue_types), 33)
        self.assertEqual(set(self.router.known_issue_types), set(ISSUE_ACTION_TEMPLATES.keys()))
        for row in self.taxonomy.itertuples(index=False):
            route = self.router.route_issue(row.issue_type_id, store_id="ST-1")
            self.assertEqual(route.owner_function, row.owner_function)
            self.assertEqual(route.policy_severity_floor, row.policy_severity_floor.lower())
            self.assertEqual(route.is_actionable_category, int(row.is_actionable_category))

    def test_unknown_category_and_unresolved_store_fallbacks(self):
        unknown = self.router.route_issue("IT99", store_id="")
        self.assertEqual(unknown.owner_function, "Triage / Store Ops Review")
        self.assertEqual(unknown.is_actionable_category, 0)
        self.assertEqual(unknown.mapping_source, "proposed_fallback")

        central = self.router.route_issue("IT27", store_id="")
        self.assertEqual(central.owner_function, "Digital")
        self.assertEqual(central.store_routing_status, "central_channel_routable")
        self.assertEqual(central.mapping_source, "official_taxonomy")

        missing_store = self.router.route_issue("IT10", store_id="")
        self.assertEqual(missing_store.owner_function, "Store Ops")
        self.assertEqual(missing_store.store_routing_status, "unresolved_store_needs_regional_triage")
        self.assertIn("Proposed fallback", missing_store.fallback_note)

    def test_policy_floors_and_escalation_levels(self):
        # High-floor category IT17 with low input severity is promoted to high and L3
        rec_high = recommend_for_issue(self.router, "IT17", severity="low", actionable=1, store_id="ST-1")
        self.assertEqual(rec_high["severity"], "high")
        self.assertTrue(rec_high["policy_floor_applied"])
        self.assertTrue(rec_high["is_safety_or_policy_priority"])
        self.assertEqual(rec_high["escalation_level"], "L3_urgent_functional_escalation")
        self.assertTrue(rec_high["operational_task_created"])

        # IT27 medium floor
        rec_pay = recommend_for_issue(self.router, "IT27", severity="low", actionable=1, store_id="")
        self.assertEqual(rec_pay["severity"], "medium")
        self.assertTrue(rec_pay["policy_floor_applied"])
        self.assertEqual(rec_pay["escalation_level"], "L2_priority_queue")

        # Critical escalation ranks above high, medium, low
        rec_crit = recommend_for_issue(self.router, "IT08", severity="critical", actionable=1, store_id="ST-1")
        rec_low = recommend_for_issue(self.router, "IT01", severity="low", actionable=1, store_id="ST-1")
        self.assertEqual(rec_crit["escalation_level"], "L4_immediate_incident_command")
        self.assertGreater(rec_crit["escalation_priority_rank"], rec_high["escalation_priority_rank"])
        self.assertGreater(rec_high["escalation_priority_rank"], rec_pay["escalation_priority_rank"])
        self.assertGreater(rec_pay["escalation_priority_rank"], rec_low["escalation_priority_rank"])

        # Missing/unknown severity safely falls back
        rec_bad_sev = recommend_for_issue(self.router, "IT06", severity=None, actionable=1, store_id="ST-1")
        self.assertEqual(rec_bad_sev["severity"], "high")
        self.assertTrue(rec_bad_sev["severity_fallback_applied"])

    def test_non_actionable_feedback_creates_zero_operational_tasks(self):
        # Non-issue NI01 even if accidentally passed actionable=1
        ni = recommend_for_issue(self.router, "NI01", severity="low", actionable=1, store_id="ST-1")
        self.assertEqual(ni["actionable"], 0)
        self.assertEqual(ni["escalation_level"], "no_action")
        self.assertFalse(ni["operational_task_created"])

        # Actionable=0 low severity operational category -> monitor_only
        non_act_low = recommend_for_issue(self.router, "IT01", severity="low", actionable=0, store_id="ST-1")
        self.assertEqual(non_act_low["escalation_level"], "monitor_only")
        self.assertFalse(non_act_low["operational_task_created"])

        # Actionable=0 high safety category -> watch_only_safety_review without task creation
        non_act_high = recommend_for_issue(self.router, "IT08", severity="high", actionable=0, store_id="")
        self.assertEqual(non_act_high["escalation_level"], "watch_only_safety_review")
        self.assertFalse(non_act_high["operational_task_created"])

    def test_feedback_and_alert_recommendations_deterministic_with_provenance(self):
        stores = pd.DataFrame([
            {
                "store_id": "ST-1",
                "store_name": "Saffron Market Kothrud",
                "region": "West",
                "city": "Pune",
                "format": "Market",
            }
        ])
        feedback = pd.DataFrame([
            {"feedback_id": "FB-1", "created_at": "2026-05-04T10:00:00", "channel": "in_app", "store_id": "ST-1", "text": "worm in rice"},
            {"feedback_id": "FB-2", "created_at": "2026-05-05T11:00:00", "channel": "online_review", "store_id": "", "text": "stone in dal at Kothrud"},
            {"feedback_id": "FB-3", "created_at": "2026-05-05T12:00:00", "channel": "in_app", "store_id": "ST-1", "text": "great staff"},
        ])
        preds = pd.DataFrame([
            {"feedback_id": "FB-1", "issue_type_id": "IT17", "severity": "critical", "actionable": 1},
            {"feedback_id": "FB-2", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
            {"feedback_id": "FB-3", "issue_type_id": "NI01", "severity": "low", "actionable": 0},
        ])
        flags = pd.DataFrame([
            {
                "as_of_week_start": "2026-05-04",
                "store_id": "ST-1",
                "issue_type_id": "IT17",
                "confidence": 0.610115,
                "evidence_feedback_ids": "FB-1;FB-2",
            }
        ])

        fb_a = build_feedback_recommendations(feedback, preds, self.taxonomy, stores=stores)
        fb_b = build_feedback_recommendations(feedback, preds, self.taxonomy, stores=stores)
        pd.testing.assert_frame_equal(fb_a, fb_b)
        self.assertEqual(fb_a.loc[fb_a["feedback_id"] == "FB-2", "store_id"].iloc[0], "ST-1")
        self.assertEqual(fb_a.loc[fb_a["feedback_id"] == "FB-3", "operational_task_created"].iloc[0], False)

        al_a = build_alert_recommendations(flags, feedback, preds, self.taxonomy, stores=stores)
        al_b = build_alert_recommendations(flags, feedback, preds, self.taxonomy, stores=stores)
        pd.testing.assert_frame_equal(al_a, al_b)
        self.assertEqual(al_a.iloc[0]["owner_function"], "Merchandising")
        self.assertEqual(al_a.iloc[0]["severity"], "critical")
        self.assertEqual(al_a.iloc[0]["escalation_level"], "L4_immediate_incident_command")
        self.assertEqual(al_a.iloc[0]["supporting_feedback_ids"], "FB-1;FB-2")
        self.assertIn("FB-2:inferred_locality", al_a.iloc[0]["evidence_provenance"])


if __name__ == "__main__":
    unittest.main()
