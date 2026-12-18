from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))
from predict import MODEL_PATHS, PREDICTION_COLUMNS, PredictionEngine, rebuild_models


class PredictionEngineIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine, cls.rebuild_info = PredictionEngine.load(ROOT / "data")
        cls.source = pd.read_csv(ROOT / "data" / "feedback.csv", dtype=str,
                                 keep_default_na=False, nrows=4)

    def test_batch_prediction_schema_and_policy_enforcement(self):
        result = self.engine.predict_batch(self.source.iloc[:3])
        self.assertEqual(result.predictions.columns.tolist(), PREDICTION_COLUMNS)
        self.assertEqual(len(result.predictions), 3)
        self.assertFalse(result.predictions.feedback_id.duplicated().any())
        self.assertFalse(result.predictions.isna().any().any())
        self.assertEqual(result.predictions.attrs.get("severity_floor_violations", 0), 0)
        self.assertTrue(set(result.predictions.actionable).issubset({0, 1}))
        diag = result.diagnostics
        self.assertIn("severity_class_decision_scores_json", diag)
        self.assertTrue(diag.severity_confidence_type.eq("decision_margin_gap_not_probability").all())

    def test_single_prediction_and_missing_metadata(self):
        result = self.engine.predict_one({"text": "staff reports a problem near checkout"})
        self.assertEqual(result["feedback_id"], "__single__")
        self.assertIn(result["issue_type_id"], self.engine.issue_model.classes_)
        self.assertIn(result["severity"], {"low", "medium", "high", "critical"})
        self.assertIn(result["actionable"], {0, 1})
        self.assertEqual(result["diagnostics"]["store_id_provenance"], "no_locality_match")

    def test_public_model_rebuild_when_artifacts_are_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = {name: Path(temp) / f"{name}.joblib" for name in MODEL_PATHS}
            report = rebuild_models(ROOT / "data", paths, only_missing=True)
            self.assertEqual(set(report["rebuilt"]), set(paths))
            self.assertEqual(report["training_records"], 3000)
            rebuilt, _ = PredictionEngine.load(ROOT / "data", paths, rebuild_missing=False)
            sample = self.source.iloc[:1]
            loaded_result = rebuilt.predict_batch(sample).predictions
            production_result = self.engine.predict_batch(sample).predictions
            pd.testing.assert_frame_equal(loaded_result, production_result)


if __name__ == "__main__":
    unittest.main()
