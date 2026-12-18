"""Synthetic interface tests; no organizer feedback is used or model saved."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from issue_classifier import IssueTypeClassifier, VALID_ISSUE_TYPES


def frame(texts, channels=None):
    return pd.DataFrame({
        "text":texts,
        "channel":channels or ["in_app"]*len(texts),
        "rating":[""]*len(texts),
        "feedback_id":[f"SYN-{i}" for i in range(len(texts))],
        "store_id":[""]*len(texts),
        "created_at":["2026-01-01"]*len(texts),
    })


class IssueClassifierTests(unittest.TestCase):
    def test_fit_predict_and_all_valid_categories(self):
        labels=sorted(VALID_ISSUE_TYPES)
        texts=[]
        expanded_labels=[]
        for i,label in enumerate(labels):
            for variant in range(2):
                texts.append(f"synthetic distinctive phrase category {label} item {i} variation {variant}")
                expanded_labels.append(label)
        data=frame(texts)
        model=IssueTypeClassifier(feature_set="word_char_context",random_state=7,max_iter=300)
        model.fit(data,expanded_labels)
        output=model.predict(data)
        self.assertEqual(len(output),len(texts))
        self.assertEqual(set(model.classes_),set(VALID_ISSUE_TYPES))
        self.assertTrue(set(output).issubset(VALID_ISSUE_TYPES))

    def test_unseen_and_empty_text_predict_safely(self):
        train=frame(["freezer is not cold", "frzr not cooling", "payment failed", "money debited failed"])
        model=IssueTypeClassifier(feature_set="word_char_context",random_state=13,max_iter=300)
        model.fit(train,["IT10","IT10","IT27","IT27"])
        test=frame(["novel unknown phrasing 😤", ""] , channels=["new_channel",None])
        predictions=model.predict(test)
        self.assertEqual(len(predictions),2)
        self.assertTrue(set(predictions).issubset(VALID_ISSUE_TYPES))

    def test_logistic_confidence_is_explicitly_uncalibrated_probability(self):
        data=frame(["queue is too long", "long line at counter", "payment failed", "money was debited"])
        model=IssueTypeClassifier(model_type="logistic_regression",feature_set="word_char",random_state=42,max_iter=300)
        model.fit(data,["IT01","IT01","IT27","IT27"])
        result=model.predict_confidence(data.iloc[:2])
        self.assertTrue(result.confidence_type.eq("uncalibrated_probability").all())
        self.assertFalse(result.is_calibrated.any())
        self.assertTrue(((result.confidence_value>=0)&(result.confidence_value<=1)).all())
        self.assertTrue(all(abs(sum(scores.values())-1)<1e-6 for scores in result.class_scores))

    def test_linear_svm_confidence_is_decision_margin_not_probability(self):
        data=frame(["wet floor slip risk", "water on floor dangerous", "wrong bill weight", "double scan billed"])
        model=IssueTypeClassifier(model_type="linear_svm",feature_set="char",random_state=42,max_iter=500)
        model.fit(data,["IT08","IT08","IT30","IT30"])
        result=model.predict_confidence(data.iloc[:2])
        self.assertTrue(result.confidence_type.eq("decision_margin_gap").all())
        self.assertFalse(result.is_calibrated.any())

    def test_deterministic_predictions_with_fixed_seed(self):
        data=frame(["produce is rotten", "vegetables are stale", "great fresh produce", "excellent fresh produce"])
        labels=["IT15","IT15","NI01","NI01"]
        first=IssueTypeClassifier(random_state=991,feature_set="word_char",max_iter=300).fit(data,labels)
        second=IssueTypeClassifier(random_state=991,feature_set="word_char",max_iter=300).fit(data,labels)
        self.assertEqual(first.predict(data).tolist(),second.predict(data).tolist())

    def test_exact_lookup_confidence_uses_support_count_not_probability(self):
        data=frame(["same exact report", "same exact report", "different payment failure", "another payment failure"])
        model=IssueTypeClassifier(feature_set="word_char",enable_exact_lookup=True,lookup_min_count=2,max_iter=300)
        model.fit(data,["IT10","IT10","IT27","IT27"])
        result=model.predict_confidence(data.iloc[:1])
        self.assertEqual(result.issue_type_id.iloc[0],"IT10")
        self.assertEqual(result.prediction_source.iloc[0],"exact_text_lookup")
        self.assertEqual(result.confidence_type.iloc[0],"lookup_support_count")
        self.assertEqual(result.confidence_value.iloc[0],2)
        self.assertFalse(result.is_calibrated.iloc[0])


if __name__ == "__main__":
    unittest.main()
