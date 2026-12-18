from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
import tomllib

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from dashboard import load_dashboard_bundle


class DashboardFullAppTests(unittest.TestCase):
    def test_dashboard_uses_current_causal_metrics_snapshot(self):
        bundle = load_dashboard_bundle(ROOT)
        self.assertIsNotNone(bundle.consolidated_metrics)
        det = bundle.consolidated_metrics["emerging_detection_and_official_evaluation"]
        self.assertAlmostEqual(det["official_public_causal_submission"]["primary_score"], 0.726525, places=6)
        self.assertEqual(det["evidence_validity_vs_R5_predictions"]["rejected_flags"], 0)
        self.assertTrue(bundle.consolidated_metrics["evaluation_provenance"]["matches_current_submission"])
        self.assertFalse(bundle.consolidated_metrics["evaluation_provenance"]["freshly_computed"])
        self.assertEqual(len(bundle.flags), 78)

    def test_theme_config_is_project_local(self):
        config_path = ROOT / "FULL_CODE" / ".streamlit" / "config.toml"
        config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["theme"]["base"], "light")
        self.assertEqual(config["theme"]["primaryColor"], "#D97706")

    def test_all_six_pages_render_without_exception(self):
        at = AppTest.from_file(str(ROOT / "FULL_CODE" / "app.py"), default_timeout=60)
        at.run()
        self.assertFalse(at.exception, msg=f"Initial Executive Overview failed: {at.exception}")

        for page_name in (
            "Emerging Issues",
            "Feedback Explorer",
            "Owner Routing",
            "Regional Weekly Briefs",
            "Model Performance",
        ):
            at.sidebar.radio[0].set_value(page_name).run()
            self.assertFalse(at.exception, msg=f"Page {page_name!r} raised exception: {at.exception}")

    def test_filters_and_empty_states_across_pages(self):
        at = AppTest.from_file(str(ROOT / "FULL_CODE" / "app.py"), default_timeout=60)
        at.run()

        # Filter to a week + region + severity with sparse/empty flags on Emerging Issues
        at.sidebar.radio[0].set_value("Emerging Issues").run()
        at.sidebar.selectbox[0].set_value("East").run()
        at.sidebar.selectbox[1].set_value("2026-03-30").run()
        at.sidebar.selectbox[3].set_value("Critical").run()
        self.assertFalse(at.exception, msg=f"Emerging Issues empty filter failed: {at.exception}")

        # Feedback Explorer search query + empty match state
        at.sidebar.radio[0].set_value("Feedback Explorer").run()
        at.text_input[0].set_value("zzzz_no_such_feedback_token_12345").run()
        self.assertFalse(at.exception, msg=f"Feedback Explorer empty search failed: {at.exception}")
        at.text_input[0].set_value("").run()
        self.assertFalse(at.exception)

        # Owner Routing preview buckets
        at.sidebar.radio[0].set_value("Owner Routing").run()
        self.assertFalse(at.exception)

        # Regional Weekly Briefs selection & download button present
        at.sidebar.radio[0].set_value("Regional Weekly Briefs").run()
        self.assertFalse(at.exception)
        self.assertGreaterEqual(len(at.get("download_button")), 1)

    def test_missing_optional_reports_handled_on_reports_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            shutil.copytree(ROOT / "data", tdir / "data")
            shutil.copytree(ROOT / "submission", tdir / "submission")
            bundle = load_dashboard_bundle(tdir)
            self.assertIsNone(bundle.consolidated_metrics)
            self.assertIsNone(bundle.briefs_bundle)
            self.assertIsNone(bundle.final_fold_metrics)
            self.assertIsNone(bundle.weekly_budget_saturation)
            self.assertGreaterEqual(len(bundle.missing_optional_artifacts), 2)


if __name__ == "__main__":
    unittest.main()
