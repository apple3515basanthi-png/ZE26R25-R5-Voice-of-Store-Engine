from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from dashboard import (
    compute_overview_kpis,
    filter_dashboard_data,
    human_escalation_label,
    load_dashboard_bundle,
    reconcile_source_counts,
)


class DashboardPart1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = load_dashboard_bundle(ROOT)

    def test_kpi_reconciliation_against_sources(self):
        checks = reconcile_source_counts(self.bundle)
        self.assertEqual(checks["feedback_rows"], 39769)
        self.assertEqual(checks["emerging_flags"], 78)
        self.assertEqual(checks["unresolved_feedback"], 7349)
        self.assertEqual(checks["resolved_stores_with_ops"], 60)
        if "matches_consolidated_total_feedback" in checks:
            self.assertTrue(checks["matches_consolidated_total_feedback"])
            self.assertTrue(checks["matches_consolidated_unresolved"])
            self.assertTrue(checks["matches_consolidated_flags"])

    def test_region_week_store_and_severity_filters(self):
        fb_w, fl_w, ctx = filter_dashboard_data(
            self.bundle,
            region="West",
            week_start="2026-05-04",
            severity="High",
        )
        self.assertTrue((fb_w["region"] == "West").all())
        self.assertTrue((fb_w["week_start"] == "2026-05-04").all())
        self.assertTrue((fb_w["effective_severity"] == "high").all())
        self.assertGreater(ctx["unresolved_in_active_time_severity_slice"], 0)
        self.assertEqual(ctx["unresolved_in_filtered_rows"], 0)

        kpis = compute_overview_kpis(fb_w, fl_w)
        self.assertEqual(kpis["total_feedback"], len(fb_w))
        self.assertEqual(kpis["high_critical_feedback"], len(fb_w))
        self.assertEqual(kpis["emerging_alerts"], len(fl_w))

        # Store filter isolates ST-D69EG EX-1 week
        fb_s, fl_s, _ = filter_dashboard_data(
            self.bundle,
            region="All Regions",
            week_start="2026-05-04",
            store_id="ST-D69EG",
            severity="All Severities",
        )
        self.assertTrue((fb_s["store_id_resolved_clean"] == "ST-D69EG").all())
        self.assertIn("IT17", set(fl_s["issue_type_id"]))

        # Unresolved region filter works explicitly
        fb_u, _, _ = filter_dashboard_data(self.bundle, region="Unresolved / Chain-Wide")
        self.assertEqual(len(fb_u), 7349)

    def test_missing_optional_artifacts_handled_gracefully(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            shutil.copytree(ROOT / "data", tdir / "data")
            shutil.copytree(ROOT / "submission", tdir / "submission")
            b = load_dashboard_bundle(tdir)
            self.assertIsNone(b.consolidated_metrics)
            self.assertIsNone(b.briefs_bundle)
            self.assertGreaterEqual(len(b.missing_optional_artifacts), 3)
            self.assertTrue(any("consolidate_evaluation.py" in m["command"] for m in b.missing_optional_artifacts))

    def test_human_escalation_labels(self):
        self.assertEqual(human_escalation_label("L4_immediate_incident_command"), "L4 — Immediate Incident Command")
        self.assertEqual(human_escalation_label("watch_only_safety_review"), "Watch-Only Safety Review (Unconfirmed)")

    def test_streamlit_apptest_renders_overview_filters_and_placeholders(self):
        at = AppTest.from_file(str(ROOT / "FULL_CODE" / "app.py"), default_timeout=60)
        at.run()
        self.assertFalse(at.exception, msg=f"AppTest raised exception on initial run: {at.exception}")
        self.assertGreaterEqual(len(at.dataframe), 1)

        # Apply representative Region and Week filters
        at.sidebar.selectbox[0].set_value("West").run()
        at.sidebar.selectbox[1].set_value("2026-05-04").run()
        self.assertFalse(at.exception, msg=f"AppTest raised exception after filter change: {at.exception}")

        # Navigate to a Part 2 placeholder page
        at.sidebar.radio[0].set_value("Emerging Issues").run()
        self.assertFalse(at.exception, msg=f"AppTest raised exception on placeholder page: {at.exception}")


if __name__ == "__main__":
    unittest.main()
