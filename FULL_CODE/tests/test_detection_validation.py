from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.validation import (
    OFFICIAL_FLAG_COLUMNS,
    _verify_mode_evidence_consistency,
    analyze_weekly_budget_saturation,
    build_official_flags_frame,
    frozen_configuration,
    future_perturbation_check,
    run_official_evaluator_cli,
    synthetic_ranking_diagnostics,
)


class DetectionValidationTests(unittest.TestCase):
    def test_frozen_configuration_matches_pre_evaluation_choice(self):
        cfg = frozen_configuration()
        self.assertEqual(cfg["selected_ranking_strategy"], "operational_priority")
        self.assertTrue(cfg["selected_before_public_incident_evaluation"])
        self.assertEqual(cfg["qualification_thresholds"]["beta_binomial_tail_probability_max"], 0.05)
        self.assertEqual(cfg["qualification_thresholds"]["minimum_unique_issue_texts"], 2)
        self.assertEqual(cfg["weekly_budget"]["max_flags_per_week"], 3)
        self.assertAlmostEqual(sum(cfg["operational_priority_weights"].values()), 1.0)
        self.assertAlmostEqual(sum(cfg["heuristic_confidence_weights"].values()), 1.0)

    def test_future_perturbation_invariance(self):
        result = future_perturbation_check()
        self.assertTrue(result["passed"])
        self.assertEqual(result["earlier_scored_rows"], 6)

    def test_mode_evidence_consistency_uses_mode_specific_columns(self):
        candidates = pd.DataFrame([
            {
                "week_start": "2026-04-27",
                "store_id": "S1",
                "issue_type_id": "IT17",
            }
        ])
        eligible_map = pd.DataFrame([
            {
                "candidate_index": 0,
                "eligible_evidence_ids": "['FB-1', 'FB-2']",
                "eligible_distinct_texts": 2,
                "eligible_evidence_count": 2,
                "evidence_qualified": True,
            }
        ])
        selected = pd.DataFrame([
            {
                "week_start": "2026-04-27",
                "store_id": "S1",
                "issue_type_id": "IT17",
                "final_submission_eligible_evidence_ids": "FB-1;FB-2",
                "final_submission_eligible_evidence_count": 2,
            }
        ])
        audit = _verify_mode_evidence_consistency("final_submission", candidates, selected, eligible_map)
        self.assertEqual(audit["evidence_ids_column"], "final_submission_eligible_evidence_ids")
        self.assertTrue(audit["exact_id_match_with_evidence_validation"])

        mismatch = selected.copy()
        mismatch["final_submission_eligible_evidence_ids"] = "FB-1;FB-3"
        with self.assertRaises(AssertionError):
            _verify_mode_evidence_consistency("final_submission", candidates, mismatch, eligible_map)

    def test_build_official_flags_frame_schema_and_uniqueness(self):
        ranked = pd.DataFrame([
            {
                "week_start": "2026-05-04",
                "store_id": "st-d69eg",
                "issue_type_id": "it17",
                "heuristic_confidence": 0.6101147,
                "final_submission_eligible_evidence_ids": "FB-1;FB-2;FB-3",
                "selected_within_budget": True,
            },
            {
                "week_start": "2026-05-04",
                "store_id": "ST-OTHER",
                "issue_type_id": "IT01",
                "heuristic_confidence": 0.40,
                "final_submission_eligible_evidence_ids": "FB-4;FB-5",
                "selected_within_budget": False,
            },
        ])
        flags = build_official_flags_frame(ranked, "final_submission")
        self.assertEqual(list(flags.columns), OFFICIAL_FLAG_COLUMNS)
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags.iloc[0]["store_id"], "ST-D69EG")
        self.assertEqual(flags.iloc[0]["issue_type_id"], "IT17")
        self.assertEqual(flags.iloc[0]["evidence_feedback_ids"], "FB-1;FB-2;FB-3")

    def test_budget_saturation_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            rank_dir = Path(tmp)
            cands = []
            rows = []
            for w, n in (("2026-03-30", 5), ("2026-04-06", 2)):
                for i in range(n):
                    row = {
                        "week_start": w,
                        "store_id": f"S{i}",
                        "issue_type_id": "IT01",
                        "qualification_statistical": True,
                        "anomaly_score": 10.0 - i,
                        "operational_priority_score": 0.9 - 0.1 * i,
                        "heuristic_confidence": 0.8 - 0.1 * i,
                        "weekly_rank": i + 1,
                        "selected_within_budget": i < 3,
                    }
                    cands.append(row)
                    rows.append(row)
            pd.DataFrame(cands).to_csv(rank_dir / "provisional_candidates.csv", index=False)
            for mode in ("causal", "final_submission"):
                for method in ("statistical_only", "operational_priority"):
                    pd.DataFrame(rows).to_csv(rank_dir / f"{mode}_{method}_ranking.csv", index=False)
            summary, weekly = analyze_weekly_budget_saturation(rank_dir)
            self.assertEqual(summary["final_submission/operational_priority"]["weeks_saturated"], 1)
            self.assertEqual(summary["final_submission/operational_priority"]["total_unselected_overflow"], 2)
            sat_w1 = weekly[
                (weekly["evidence_mode"] == "final_submission")
                & (weekly["ranking_method"] == "operational_priority")
                & (weekly["week_start"] == "2026-03-30")
            ].iloc[0]
            self.assertAlmostEqual(sat_w1["rank3_minus_rank4_margin"], 0.1, places=6)

    def test_run_official_evaluator_cli_end_to_end_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            feedback_path = tdir / "feedback.csv"
            stores_path = tdir / "store_master.csv"
            truth_path = tdir / "feedback_labels_train.csv"
            incidents_path = tdir / "emerging_incidents_train.csv"
            pred_path = tdir / "R5_predictions.csv"

            pd.DataFrame([
                {"feedback_id": "FB-1", "created_at": "2026-05-04T10:00:00", "store_id": "ST-1", "text": "foreign object"},
                {"feedback_id": "FB-2", "created_at": "2026-05-05T11:00:00", "store_id": "ST-1", "text": "plastic in rice"},
            ]).to_csv(feedback_path, index=False)
            pd.DataFrame([
                {"store_id": "ST-1", "store_name": "Saffron Market Alpha"},
            ]).to_csv(stores_path, index=False)
            pd.DataFrame([
                {"feedback_id": "FB-1", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
                {"feedback_id": "FB-2", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
            ]).to_csv(truth_path, index=False)
            pd.DataFrame([
                {
                    "incident_id": "SYN-1",
                    "store_ids": "ST-1",
                    "store_first_week_starts": "2026-04-27",
                    "issue_type_id": "IT17",
                    "onset_week_start": "2026-04-27",
                    "naive_detect_week_start": "2026-05-18",
                    "last_week_start": "2026-06-08",
                }
            ]).to_csv(incidents_path, index=False)
            pd.DataFrame([
                {"feedback_id": "FB-1", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
                {"feedback_id": "FB-2", "issue_type_id": "IT17", "severity": "high", "actionable": 1},
            ]).to_csv(pred_path, index=False)
            flags_df = pd.DataFrame([
                {
                    "as_of_week_start": "2026-05-04",
                    "store_id": "ST-1",
                    "issue_type_id": "IT17",
                    "confidence": 0.65,
                    "evidence_feedback_ids": "FB-1;FB-2",
                }
            ])
            res = run_official_evaluator_cli(
                ROOT,
                pred_path,
                flags_df,
                truth_path=truth_path,
                incidents_path=incidents_path,
                feedback_path=feedback_path,
                stores_path=stores_path,
            )
            self.assertEqual(res["n_flags_valid"], 1)
            self.assertEqual(res["n_flags_rejected"], 0)
            self.assertEqual(res["incidents"][0]["lead_weeks"], 2)
            self.assertAlmostEqual(res["lead_score"], 4.0 / 6.0, places=6)
            self.assertAlmostEqual(res["primary_score"], 0.6 * 1.0 + 0.4 * (4.0 / 6.0), places=5)

    def test_synthetic_ranking_diagnostics_with_saved_scenarios(self):
        synth_path = ROOT / "reports" / "detection" / "statistical" / "synthetic_scenario_results.json"
        if not synth_path.exists():
            self.skipTest("saved synthetic scenario results not present")
        findings = synthetic_ranking_diagnostics(ROOT)
        self.assertTrue(findings["sudden"]["expected_alert_candidate"])
        self.assertFalse(findings["stable_rate_volume_jump"]["expected_alert_candidate"])
        self.assertFalse(findings["duplicate_inflation"]["expected_alert_candidate"])
        self.assertTrue(findings["competing_operational_priorities"]["higher_priority_fixture_first"])


if __name__ == "__main__":
    unittest.main()
