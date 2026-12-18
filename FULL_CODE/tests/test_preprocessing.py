"""Synthetic unit tests for RT-05 preprocessing; no organiser data is read."""
from __future__ import annotations

import unittest
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preprocessing.data import validate_feedback
from preprocessing.features import make_feature_pipeline, prepare_feature_frame
from preprocessing.locality import add_locality_inference
from preprocessing.text import add_duplicate_groups, normalize_text, tokenize_text


def stores_fixture():
    return pd.DataFrame([
        {"store_id":"ST-A", "store_name":"Saffron Market Kothrud"},
        {"store_id":"ST-B", "store_name":"Saffron Hyper Vashi"},
        {"store_id":"ST-C", "store_name":"Saffron Express Aundh"},
    ])


class TextPreprocessingTests(unittest.TestCase):
    def test_unicode_whitespace_casefold_preserves_punctuation_emoji(self):
        source = "  ＮＯＴ   cold?! 😤  "
        result = normalize_text(source)
        self.assertEqual(result, "not cold?! 😤")
        self.assertIn("?!", result)
        self.assertIn("😤", result)

    def test_negation_multilingual_and_transliterated_tokens_are_retained(self):
        text = "not cold; doodh nahi, puzhu illa, bhaji sampla 😤"
        tokens = tokenize_text(text)
        for token in ["not", "nahi", "puzhu", "illa", "bhaji", "sampla", ";", "😤"]:
            self.assertIn(token, tokens)

    def test_duplicate_grouping_is_derived_and_does_not_drop_rows(self):
        frame = pd.DataFrame({"feedback_id":["A", "B", "C"], "text":[" SAME   text! ", "same text!", "same text?"]})
        grouped = add_duplicate_groups(frame)
        self.assertEqual(len(grouped), 3)
        self.assertEqual(grouped.normalized_duplicate_group.iloc[0], grouped.normalized_duplicate_group.iloc[1])
        self.assertNotEqual(grouped.normalized_duplicate_group.iloc[1], grouped.normalized_duplicate_group.iloc[2])
        self.assertIn("feedback_id", grouped.columns)


class ContextAndLocalityTests(unittest.TestCase):
    def test_missing_rating_has_explicit_flag_and_zero_imputation_value(self):
        frame = pd.DataFrame({"text":["payment failed"], "channel":["in_app"], "rating":[np.nan]})
        features = prepare_feature_frame(frame)
        self.assertEqual(features.rating_missing.iloc[0], 1)
        self.assertEqual(features.rating_value.iloc[0], 0.0)

    def test_exact_locality_inference_preserves_original_and_records_provenance(self):
        frame = pd.DataFrame({
            "feedback_id":["A", "B", "C", "D"],
            "store_id":["", "", "ST-B", ""],
            "text":["stock issue at KOTHRUD", "Kothrud and Vashi both mentioned", "known store", "Pothrud only"],
        })
        enriched = add_locality_inference(frame, stores_fixture())
        self.assertEqual(enriched.store_id.tolist(), frame.store_id.tolist())
        self.assertEqual(enriched.store_id_inferred.iloc[0], "ST-A")
        self.assertEqual(enriched.store_id_provenance.iloc[0], "exact_locality_name")
        self.assertTrue(pd.isna(enriched.store_id_inferred.iloc[1]))
        self.assertEqual(enriched.store_id_provenance.iloc[1], "ambiguous_exact_locality")
        self.assertEqual(enriched.store_id_resolved.iloc[2], "ST-B")
        self.assertEqual(enriched.store_id_provenance.iloc[2], "provided")
        self.assertEqual(enriched.store_id_provenance.iloc[3], "no_locality_match")

    def test_feedback_validation_accepts_missing_store_rating_and_unicode_text(self):
        frame = pd.DataFrame({
            "feedback_id":["A"], "channel":["future_channel"], "created_at":["2026-04-01T12:00:00"],
            "store_id":[""], "rating":[""], "text":["not cold 😤 தமிழ்"],
        })
        result = validate_feedback(frame)
        self.assertEqual(result.text.iloc[0], frame.text.iloc[0])
        self.assertEqual(result.store_id.iloc[0], "")


class PipelineTests(unittest.TestCase):
    def test_sparse_pipeline_fits_fold_and_handles_empty_text_missing_rating_unseen_channel(self):
        train = pd.DataFrame({
            "feedback_id":["1", "2", "3", "4"],
            "store_id":["x"] * 4,
            "created_at":["2026-01-01"] * 4,
            "channel":["in_app", "online_review", "staff_shift_note", "call_centre_ticket"],
            "rating":["1", "2", "", "5"],
            "text":["not cold freezer 😤", "பால் இல்லை", "puzhu illa!", "great service"],
        })
        pipeline = make_feature_pipeline(word_max_features=500, char_max_features=1000)
        matrix = pipeline.fit_transform(train)
        test = pd.DataFrame({
            "feedback_id":["5", "6"], "store_id":["other", ""],
            "created_at":["2026-02-01", "2026-02-01"], "channel":["new_channel", None],
            "rating":[None, "3"], "text":["", "not spoiled? 😤"],
        })
        transformed = pipeline.transform(test)
        self.assertEqual(matrix.shape[0], len(train))
        self.assertEqual(transformed.shape[0], len(test))
        self.assertGreater(matrix.shape[1], 0)
        self.assertTrue(hasattr(transformed, "tocsr"))
        prepared = pipeline.named_steps["prepare"].transform(test)
        self.assertNotIn("feedback_id", prepared.columns)
        self.assertNotIn("store_id", prepared.columns)
        self.assertNotIn("created_at", prepared.columns)


if __name__ == "__main__":
    unittest.main()
