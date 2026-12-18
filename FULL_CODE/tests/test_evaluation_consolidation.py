from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from evaluation import (
    REQUIRED_REPORT_SOURCES,
    compute_improvement,
    consolidate_evaluation,
    render_evaluation_summary_markdown,
)


class EvaluationConsolidationTests(unittest.TestCase):
    def test_compute_improvement_handles_normal_and_zero_baseline(self):
        res = compute_improvement(0.5, 0.75)
        self.assertAlmostEqual(res["absolute_delta"], 0.25, places=6)
        self.assertAlmostEqual(res["relative_pct"], 50.0, places=2)

        zero = compute_improvement(0.0, 2.0)
        self.assertAlmostEqual(zero["absolute_delta"], 2.0, places=6)
        self.assertIsNone(zero["relative_pct"])

        missing = compute_improvement(None, 1.0)
        self.assertIsNone(missing["absolute_delta"])
        self.assertIsNone(missing["relative_pct"])

    def test_missing_report_raises_clear_file_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError) as ctx:
                consolidate_evaluation(Path(tmp))
            self.assertIn("Missing required Step 10 source report", str(ctx.exception))

    def test_missing_reports_use_labeled_snapshot_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            target = tdir / "FULL_CODE" / "evaluation" / "evaluation_snapshot.json"
            target.parent.mkdir(parents=True)
            target.write_bytes((ROOT / "FULL_CODE" / "evaluation" / "evaluation_snapshot.json").read_bytes())
            consolidated, comparison = consolidate_evaluation(tdir)
            self.assertFalse(consolidated["evaluation_provenance"]["freshly_computed"])
            self.assertTrue(consolidated["evaluation_provenance"]["fallback_used"])
            self.assertAlmostEqual(
                consolidated["emerging_detection_and_official_evaluation"]["official_public_causal_submission"]["primary_score"],
                0.726525,
                places=6,
            )
            self.assertGreater(len(comparison), 0)

    def test_malformed_json_raises_value_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            first_rel = next(iter(REQUIRED_REPORT_SOURCES.values()))
            target = tdir / first_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{bad json", encoding="utf-8")
            with self.assertRaises(ValueError):
                consolidate_evaluation(tdir)

    def test_real_workspace_consolidation_keeps_scopes_separate_and_exact_deltas(self):
        # Skip gracefully only if running in an isolated test environment without generated reports
        if not (ROOT / REQUIRED_REPORT_SOURCES["briefs_generation_summary"]).exists():
            self.skipTest("Generated reports not present in workspace")

        consolidated, df = consolidate_evaluation(ROOT)
        oof = consolidated["classification_temporal_oof"]
        det = consolidated["emerging_detection_and_official_evaluation"]
        self.assertAlmostEqual(oof["combined_classification_score"], 0.905217, places=6)
        self.assertIn("Expanding-window temporal OOF validation", oof["scope"])
        self.assertEqual(det["public_incident_lead_weeks"], 2)
        self.assertAlmostEqual(det["public_lead_score"], 0.666667, places=6)
        self.assertAlmostEqual(det["official_public_causal_submission"]["primary_score"], 0.726525, places=6)
        self.assertAlmostEqual(det["full_public_in_sample_experiment"]["primary_score"], 0.866625, places=6)
        self.assertAlmostEqual(det["cross_scope_reference_oof_plus_lead"]["final_score"], 0.809797, places=6)

        # Verify scope separation in comparison table
        oof_row = df[df["metric_id"] == "oof_classification_score"].iloc[0]
        self.assertIn("Temporal OOF", oof_row["evaluation_scope"])
        self.assertAlmostEqual(oof_row["absolute_delta"], 0.905217 - 0.579841, places=5)
        insample_row = df[df["metric_id"] == "official_public_primary_score_insample"].iloc[0]
        self.assertIn("historical", insample_row["evaluation_scope"].lower())
        causal_row = df[df["metric_id"] == "official_public_primary_score_causal"].iloc[0]
        self.assertAlmostEqual(causal_row["final_value"], 0.726525, places=6)

        md = render_evaluation_summary_markdown(consolidated)
        self.assertIn("0.809797", md)
        self.assertIn("EX-1", md)
        self.assertIn("Historical full-public in-sample experiment", md)
        self.assertIn("39/39 valid", md)


if __name__ == "__main__":
    unittest.main()
