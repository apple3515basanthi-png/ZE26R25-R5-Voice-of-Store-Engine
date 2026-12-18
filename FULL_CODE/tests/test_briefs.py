from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from briefs import build_regional_weekly_briefs, render_brief_html, write_brief_bundle


def _fixtures():
    stores = pd.DataFrame([
        {
            "store_id": "ST-W1",
            "store_name": "Saffron Market Alpha",
            "city": "Pune",
            "state": "MH",
            "region": "West",
            "format": "Market",
            "size_sqft": "12000",
            "avg_weekly_footfall": "4000",
            "opened_date": "2025-01-01",
        },
        {
            "store_id": "ST-W2",
            "store_name": "Saffron Express Beta",
            "city": "Pune",
            "state": "MH",
            "region": "West",
            "format": "Express",
            "size_sqft": "4000",
            "avg_weekly_footfall": "1500",
            "opened_date": "2025-01-01",
        },
        {
            "store_id": "ST-N1",
            "store_name": "Saffron Hyper Gamma",
            "city": "Delhi",
            "state": "DL",
            "region": "North",
            "format": "Hyper",
            "size_sqft": "20000",
            "avg_weekly_footfall": "8000",
            "opened_date": "2025-01-01",
        },
    ])
    taxonomy = pd.read_csv(ROOT / "data" / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    calendar = pd.DataFrame([
        {"week_index": 1, "week_start": "2026-03-30", "week_end": "2026-04-05", "labelled_period": "train"},
        {"week_index": 2, "week_start": "2026-04-06", "week_end": "2026-04-12", "labelled_period": "train"},
        {"week_index": 3, "week_start": "2026-04-13", "week_end": "2026-04-19", "labelled_period": "train"},
    ])
    feedback = pd.DataFrame([
        # Week 1 West: 1 IT01, 1 IT17
        {"feedback_id": "F1", "channel": "in_app", "created_at": "2026-03-30T10:00:00", "store_id": "ST-W1", "rating": "2", "text": "long queue at billing"},
        {"feedback_id": "F2", "channel": "online_review", "created_at": "2026-03-31T10:00:00", "store_id": "ST-W1", "rating": "1", "text": "stone in dal"},
        # Week 2 West: duplicate IT01 texts (collapse to 1), 2 IT17 (one via locality), 6 different IT01..IT14 to test top-5 cap, plus HTML chars
        {"feedback_id": "F3", "channel": "in_app", "created_at": "2026-04-06T09:00:00", "store_id": "ST-W1", "rating": "1", "text": "Billing queue slow"},
        {"feedback_id": "F4", "channel": "in_app", "created_at": "2026-04-06T10:00:00", "store_id": "ST-W1", "rating": "1", "text": "  billing   queue   slow "},
        {"feedback_id": "F5", "channel": "online_review", "created_at": "2026-04-07T11:00:00", "store_id": "", "rating": "1", "text": "worm found in Beta <script>alert(1)</script> rice"},
        {"feedback_id": "F6", "channel": "staff_shift_note", "created_at": "2026-04-07T12:00:00", "store_id": "ST-W1", "rating": "", "text": "metal piece in Alpha pack"},
        {"feedback_id": "F7", "channel": "in_app", "created_at": "2026-04-07T13:00:00", "store_id": "ST-W1", "rating": "2", "text": "ac broken"},
        {"feedback_id": "F8", "channel": "in_app", "created_at": "2026-04-07T14:00:00", "store_id": "ST-W2", "rating": "2", "text": "carry bag charged"},
        {"feedback_id": "F9", "channel": "in_app", "created_at": "2026-04-07T15:00:00", "store_id": "ST-W1", "rating": "2", "text": "parking full"},
        {"feedback_id": "F10", "channel": "in_app", "created_at": "2026-04-07T16:00:00", "store_id": "ST-W1", "rating": "2", "text": "milk out of stock"},
        # Unresolved store row (must NOT pollute West or North counts)
        {"feedback_id": "F11", "channel": "online_review", "created_at": "2026-04-07T17:00:00", "store_id": "", "rating": "1", "text": "generic complaint no store"},
        # Non-actionable safety signal in Week 2 North
        {"feedback_id": "F12", "channel": "online_review", "created_at": "2026-04-08T10:00:00", "store_id": "ST-N1", "rating": "1", "text": "wet floor mentioned vaguely"},
    ])
    predictions = pd.DataFrame([
        {"feedback_id": "F1", "issue_type_id": "IT01", "severity": "low", "actionable": 1},
        {"feedback_id": "F2", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
        {"feedback_id": "F3", "issue_type_id": "IT01", "severity": "low", "actionable": 1},
        {"feedback_id": "F4", "issue_type_id": "IT01", "severity": "low", "actionable": 1},
        {"feedback_id": "F5", "issue_type_id": "IT17", "severity": "critical", "actionable": 1},
        {"feedback_id": "F6", "issue_type_id": "IT17", "severity": "low", "actionable": 1},  # floor must lift to high
        {"feedback_id": "F7", "issue_type_id": "IT11", "severity": "low", "actionable": 1},
        {"feedback_id": "F8", "issue_type_id": "IT12", "severity": "low", "actionable": 1},
        {"feedback_id": "F9", "issue_type_id": "IT13", "severity": "low", "actionable": 1},
        {"feedback_id": "F10", "issue_type_id": "IT14", "severity": "medium", "actionable": 1},
        {"feedback_id": "F11", "issue_type_id": "IT07", "severity": "low", "actionable": 0},
        {"feedback_id": "F12", "issue_type_id": "IT08", "severity": "low", "actionable": 0},  # floor lifts to high, watch-only
    ])
    flags = pd.DataFrame([
        {
            "as_of_week_start": "2026-04-06",
            "store_id": "ST-W1",
            "issue_type_id": "IT17",
            "confidence": 0.85,
            "evidence_feedback_ids": "F5;F6",
        }
    ])
    return feedback, predictions, flags, stores, taxonomy, calendar


class RegionalBriefTests(unittest.TestCase):
    def test_aggregation_top5_trends_quotes_and_unresolved_isolation(self):
        feedback, predictions, flags, stores, taxonomy, calendar = _fixtures()
        briefs_a, meta = build_regional_weekly_briefs(feedback, predictions, flags, stores, taxonomy, calendar)
        briefs_b, _ = build_regional_weekly_briefs(feedback, predictions, flags, stores, taxonomy, calendar)
        self.assertEqual(briefs_a, briefs_b)
        self.assertEqual(meta["brief_count"], 6)  # 2 regions x 3 weeks

        west_w2 = next(b for b in briefs_a if b["region"] == "West" and b["week_start"] == "2026-04-06")
        self.assertEqual(len(west_w2["top_issues"]), 5)
        # F3 and F4 collapse to 1 unique IT01; total unique in West W2 = 7 (F3/F4, F5, F6, F7, F8, F9, F10)
        self.assertEqual(west_w2["summary"]["raw_feedback_count"], 8)
        self.assertEqual(west_w2["summary"]["unique_feedback_count"], 7)
        self.assertEqual(west_w2["unresolved_store_context"]["chain_unique_unresolved_feedback_in_week"], 1)

        # IT17 ranks #1 due to emerging alert + critical/high severity + 2 stores (including locality-inferred ST-W2)
        top1 = west_w2["top_issues"][0]
        self.assertEqual(top1["issue_type_id"], "IT17")
        self.assertEqual(top1["rank"], 1)
        self.assertEqual(top1["current_unique_count"], 2)
        self.assertEqual(top1["affected_stores_count"], 2)
        self.assertEqual(top1["previous_week_count"], 1)
        self.assertEqual(top1["wow_delta"], 1)
        self.assertEqual(top1["trend_arrow"], "▲")
        self.assertTrue(top1["is_emerging_alert"])
        self.assertEqual(top1["owner_function"], "Merchandising")
        self.assertEqual(top1["escalation_level"], "L4_immediate_incident_command")
        self.assertEqual(set(top1["evidence_feedback_ids"]), {"F5", "F6"})
        self.assertIn("F5", [q["feedback_id"] for q in top1["quotes"]])

        # IT01 had 2 raw records (F3, F4) collapsed to 1 unique, matching Week 1 count of 1 -> flat
        it01 = next(x for x in west_w2["top_issues"] if x["issue_type_id"] == "IT01")
        self.assertEqual(it01["current_raw_count"], 2)
        self.assertEqual(it01["current_unique_count"], 1)
        self.assertEqual(it01["trend_arrow"], "▬")

    def test_watch_only_conditional_and_quiet_week_and_no_future_leakage(self):
        feedback, predictions, flags, stores, taxonomy, calendar = _fixtures()
        briefs, _ = build_regional_weekly_briefs(feedback, predictions, flags, stores, taxonomy, calendar)

        north_w2 = next(b for b in briefs if b["region"] == "North" and b["week_start"] == "2026-04-06")
        it08 = north_w2["top_issues"][0]
        self.assertEqual(it08["max_severity"], "high")
        self.assertEqual(it08["escalation_level"], "watch_only_safety_review")
        self.assertFalse(it08["operational_task_created"])
        self.assertIn("Conditional verification required", it08["recommended_action"])

        # Week 3 has zero feedback -> quiet week
        west_w3 = next(b for b in briefs if b["region"] == "West" and b["week_start"] == "2026-04-13")
        self.assertTrue(west_w3["is_quiet_week"])
        self.assertEqual(west_w3["top_issues"], [])

        # Future perturbation in week 3 must not alter week 2 brief
        fb_mod = pd.concat([
            feedback,
            pd.DataFrame([
                {"feedback_id": "F99", "channel": "in_app", "created_at": "2026-04-14T10:00:00", "store_id": "ST-W1", "rating": "1", "text": "future issue"}
            ]),
        ], ignore_index=True)
        pred_mod = pd.concat([
            predictions,
            pd.DataFrame([{"feedback_id": "F99", "issue_type_id": "IT01", "severity": "critical", "actionable": 1}]),
        ], ignore_index=True)
        briefs_mod, _ = build_regional_weekly_briefs(fb_mod, pred_mod, flags, stores, taxonomy, calendar)
        west_w2_orig = next(b for b in briefs if b["region"] == "West" and b["week_start"] == "2026-04-06")
        west_w2_mod = next(b for b in briefs_mod if b["region"] == "West" and b["week_start"] == "2026-04-06")
        self.assertEqual(west_w2_orig, west_w2_mod)

    def test_html_rendering_escaping_and_required_sections(self):
        feedback, predictions, flags, stores, taxonomy, calendar = _fixtures()
        briefs, meta = build_regional_weekly_briefs(feedback, predictions, flags, stores, taxonomy, calendar)
        west_w2 = next(b for b in briefs if b["region"] == "West" and b["week_start"] == "2026-04-06")
        html = render_brief_html(west_w2)
        # Escaped raw script tag from quote text
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        # Required sections & OOF precision statement
        for expected_fragment in (
            "@page { size: A4 portrait;",
            "Top 5 Prioritised Operational Issues",
            "Routing, Escalation Rule",
            "Precision Statement",
            "heuristic confidence=0.85; not calibrated",
            "91.3%",
            "F5",
            "Merchandising",
        ):
            self.assertIn(expected_fragment, html)

        with tempfile.TemporaryDirectory() as tmp:
            bundle = write_brief_bundle(briefs, meta, Path(tmp))
            self.assertEqual(bundle["briefs_written"], 6)
            self.assertTrue(Path(bundle["json_bundle"]).exists())
            self.assertTrue(Path(bundle["index_html"]).exists())


if __name__ == "__main__":
    unittest.main()
