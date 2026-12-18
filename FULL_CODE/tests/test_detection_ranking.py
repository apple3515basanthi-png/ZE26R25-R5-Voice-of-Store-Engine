from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.ranking import (add_priority_and_confidence, rank_alert_candidates,
                               validate_candidate_evidence)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.stores = pd.DataFrame([{"store_id": "S1", "store_name": "Zenith Store Kothrud"}])
        self.feedback = pd.DataFrame([
            {"feedback_id":"F1", "created_at":"2026-01-05", "week_start":"2026-01-05",
             "store_id":"S1", "text":"machine broken"},
            {"feedback_id":"F2", "created_at":"2026-01-06", "week_start":"2026-01-05",
             "store_id":"S1", "text":"MACHINE   BROKEN"},
            {"feedback_id":"F3", "created_at":"2026-01-06", "week_start":"2026-01-05",
             "store_id":"", "text":"machine issue at Kothrud"},
            {"feedback_id":"F4", "created_at":"2026-01-12", "week_start":"2026-01-12",
             "store_id":"S1", "text":"machine broken again"},
            {"feedback_id":"F5", "created_at":"2026-01-05", "week_start":"2026-01-05",
             "store_id":"S2", "text":"machine problem"},
        ])
        self.pred = {"F1":"IT01", "F2":"IT01", "F3":"IT01", "F4":"IT01", "F5":"IT01"}
        self.candidate = {"store_id":"S1", "issue_type_id":"IT01", "week_start":"2026-01-05",
                          "supporting_feedback_ids":"F1;F2;F3", "anomaly_score":8,
                          "relative_increase":4, "current_issue_count":3,
                          "actionable_issue_count":2,"high_severity_count":1,
                          "critical_severity_count":0,"eligible_evidence_count":2,
                          "historical_store_exposure_unique":30}

    def test_evidence_requires_distinct_text_and_official_locality(self):
        result=validate_candidate_evidence(self.candidate,self.feedback,self.pred,self.stores)
        self.assertEqual(result["eligible_evidence_ids"],["F1","F3"])
        self.assertTrue(result["evidence_qualified"])
        self.assertIn("duplicate_normalized_text",result["evidence_rejection_reasons"])

    def test_bad_category_store_and_future_week_rejected(self):
        result=validate_candidate_evidence(self.candidate,self.feedback,
            {**self.pred,"F1":"IT02","F3":"IT02"},self.stores)
        self.assertFalse(result["evidence_qualified"])
        self.assertIn("other_issue_type_in_prediction_set",result["evidence_rejection_reasons"])
        bad={**self.candidate,"supporting_feedback_ids":"F4;F5"}
        rejected=validate_candidate_evidence(bad,self.feedback,self.pred,self.stores)
        self.assertFalse(rejected["evidence_qualified"])
        self.assertIn("other_week",rejected["evidence_rejection_reasons"])
        self.assertIn("provided_store_mismatch",rejected["evidence_rejection_reasons"])

    def test_insufficient_evidence_is_rejected(self):
        one={**self.candidate,"supporting_feedback_ids":"F1"}
        result=validate_candidate_evidence(one,self.feedback,self.pred,self.stores)
        self.assertFalse(result["evidence_qualified"])
        self.assertEqual(result["eligible_evidence_count"],1)

    def test_prediction_context_is_explicit(self):
        # The same IDs qualify causally, and fail under a distinct final prediction set.
        causal=validate_candidate_evidence(self.candidate,self.feedback,self.pred,self.stores)
        final=validate_candidate_evidence(self.candidate,self.feedback,
            {**self.pred,"F1":"IT02","F3":"IT02"},self.stores)
        self.assertTrue(causal["evidence_qualified"])
        self.assertFalse(final["evidence_qualified"])

    def test_confidence_bounded_and_deterministic_budget(self):
        rows=[]
        for i in range(5):
            row=dict(self.candidate,store_id=f"S{i}",issue_type_id=f"IT{i:02d}",
                     anomaly_score=10-i,current_issue_count=10-i,eligible_evidence_count=3)
            rows.append(row)
        frame=add_priority_and_confidence(pd.DataFrame(rows))
        self.assertTrue(frame.heuristic_confidence.between(0,1).all())
        a=rank_alert_candidates(frame,"statistical_only")
        b=rank_alert_candidates(frame,"statistical_only")
        op_a=rank_alert_candidates(frame,"operational_priority")
        op_b=rank_alert_candidates(frame,"operational_priority")
        self.assertEqual(a.store_id.tolist(),b.store_id.tolist())
        self.assertEqual(op_a.store_id.tolist(),op_b.store_id.tolist())
        selected=a[a.selected_within_budget]
        self.assertLessEqual(len(selected),3)
        self.assertEqual(selected.week_start.nunique(),1)
        self.assertEqual(selected.iloc[0].store_id,"S0")

    def test_duplicate_store_issue_is_not_selected_twice(self):
        frame=add_priority_and_confidence(pd.DataFrame([self.candidate,
            dict(self.candidate,anomaly_score=7)]))
        ranked=rank_alert_candidates(frame,"statistical_only")
        self.assertEqual(len(ranked),1)


if __name__ == "__main__":
    unittest.main()
