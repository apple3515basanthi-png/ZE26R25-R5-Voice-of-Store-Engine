from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from create_causal_submission import PREDICTION_COLUMNS, validate_causal_submission


class CausalSubmissionValidationTests(unittest.TestCase):
    def setUp(self):
        self.feedback = pd.DataFrame({"feedback_id": ["FB-A", "FB-B"]})
        self.taxonomy = pd.DataFrame({
            "issue_type_id": ["IT01", "NI02"],
            "policy_severity_floor": ["low", "low"],
            "is_actionable_category": ["1", "0"],
        })
        self.predictions = pd.DataFrame({
            "feedback_id": ["FB-A", "FB-B"],
            "issue_type_id": ["IT01", "NI02"],
            "severity": ["low", "low"],
            "actionable": [1, 0],
        })

    def test_valid_complete_output_passes(self):
        result = validate_causal_submission(self.predictions, self.feedback, self.taxonomy)
        self.assertEqual(self.predictions.columns.tolist(), PREDICTION_COLUMNS)
        self.assertEqual(result["records"], 2)
        self.assertTrue(result["source_order_ids_match"])
        self.assertEqual(result["severity_floor_violations"], 0)

    def test_wrong_schema_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "columns must be exactly"):
            validate_causal_submission(self.predictions.assign(extra=1), self.feedback, self.taxonomy)

    def test_missing_or_duplicate_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "match feedback.csv order"):
            validate_causal_submission(self.predictions.iloc[::-1].reset_index(drop=True), self.feedback, self.taxonomy)
        duplicated = self.predictions.copy()
        duplicated.loc[1, "feedback_id"] = "FB-A"
        with self.assertRaisesRegex(ValueError, "must be unique"):
            validate_causal_submission(duplicated, self.feedback, self.taxonomy)

    def test_invalid_values_and_policy_are_rejected(self):
        invalid = self.predictions.copy()
        invalid.loc[0, "issue_type_id"] = "BAD"
        with self.assertRaisesRegex(ValueError, "invalid issue category"):
            validate_causal_submission(invalid, self.feedback, self.taxonomy)
        invalid = self.predictions.copy()
        invalid.loc[1, "actionable"] = 1
        with self.assertRaisesRegex(ValueError, "nonactionable categories"):
            validate_causal_submission(invalid, self.feedback, self.taxonomy)


if __name__ == "__main__":
    unittest.main()
