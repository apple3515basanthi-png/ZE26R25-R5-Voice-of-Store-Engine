"""Actionability model, policy constraint and leakage-safe stacking tests."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from actionability_classifier import (ActionabilityClassifier,
    enforce_actionability_constraints, actionability_metrics)
from classification.actionability_experiments import chronological_severity_crossfit


class ActionabilityClassifierTests(unittest.TestCase):
    def _frame(self):
        texts=[];labels=[];issues=[];severities=[]
        for label, phrase in [(0,"general comment praise suggestion"),(1,"specific operational issue needs action")]:
            for i in range(5):
                texts.append(f"{phrase} sample {i} details at checkout")
                labels.append(label);issues.append("NI02" if not label else "IT01")
                severities.append("low" if not label else "high")
        return pd.DataFrame({"text":texts,"channel":"in_app","rating":2}),labels,issues,severities

    def test_text_classifier_fit_predict_unseen_and_score_semantics(self):
        frame,y,_,_=self._frame()
        model=ActionabilityClassifier().fit(frame,y)
        pred=model.predict(frame.assign(text="new unseen operational query"))
        self.assertTrue(set(pred).issubset({0,1}))
        confidence=model.predict_confidence(frame.iloc[:2])
        self.assertTrue(confidence.confidence_type.eq("decision_score_not_probability").all())
        self.assertFalse(confidence.is_calibrated.any())

    def test_stacked_features_require_and_accept_predicted_categories(self):
        frame,y,issues,severities=self._frame()
        model=ActionabilityClassifier(use_stacked_features=True).fit(frame,y,issues,severities)
        pred=model.predict(frame.iloc[:2],issues[:2],severities[:2])
        self.assertEqual(len(pred),2)
        with self.assertRaises(ValueError): model.predict(frame.iloc[:2])

    def test_nonactionable_category_constraint_never_forces_positive(self):
        taxonomy=pd.DataFrame({"issue_type_id":["NI01","NI02","IT01"],
                               "is_actionable_category":[0,0,1]})
        result=enforce_actionability_constraints([1,0,1],["NI01","IT01","IT01"],taxonomy)
        self.assertEqual(result.tolist(),[0,0,1])
        self.assertEqual(enforce_actionability_constraints([0],["IT01"],taxonomy).tolist(),[0])

    def test_positive_and_high_critical_metrics(self):
        metrics,cm=actionability_metrics([1,1,0,0],[1,0,1,0],
            ["high","critical","high","low"],["high","critical","high","low"])
        self.assertEqual(metrics["positive_f1"],0.5)
        self.assertEqual(metrics["false_positive"],1)
        self.assertEqual(metrics["false_negative"],1)
        self.assertEqual(metrics["high_critical_actionable_precision"],0.5)
        self.assertEqual(metrics["high_critical_actionable_recall"],0.5)
        self.assertEqual(cm["true_negative"],1)


class FakeSeverity:
    fits=[]
    def __init__(self,**kwargs): self.train_ids=[]
    def fit(self,frame,y):
        self.train_ids=frame.feedback_id.astype(str).tolist();self.max_week=int(frame.week_index.max())
        self.fits.append((self.train_ids[:],self.max_week));return self
    def predict(self,frame):
        if int(frame.week_index.min())<=self.max_week: raise AssertionError("noncausal severity prediction")
        return np.repeat("low",len(frame))


class StackedSeverityCrossfitTests(unittest.TestCase):
    def setUp(self): FakeSeverity.fits=[]

    def _data(self):
        rows=[]
        for week in range(1,6):
            rows.append({"feedback_id":f"id-{week}","week_index":week,
                "created_at":pd.Timestamp("2026-01-05")+pd.Timedelta(days=(week-1)*7),
                "text":f"text {week}","severity":["low","medium","low","high","medium"][week-1],
                "normalized_duplicate_group":"shared" if week in (1,4) else f"g{week}"})
        return pd.DataFrame(rows)

    def test_early_rows_receive_missing_and_later_severity_is_prior_only(self):
        data=self._data();issue=pd.DataFrame({"feedback_id":data.feedback_id,"predicted_issue_type_id":"IT01"})
        tax=pd.DataFrame({"issue_type_id":["IT01"],"policy_severity_floor":["low"]})
        out=chronological_severity_crossfit(data,issue,tax,False,min_prior_weeks=3,classifier_factory=FakeSeverity)
        self.assertEqual(out.loc[out.week_index.le(3),"predicted_severity"].tolist(),["__NO_HISTORY__"]*3)
        self.assertEqual([x[1] for x in FakeSeverity.fits],[3,4])

    def test_duplicate_purged_inner_fit_drops_matching_prior_example(self):
        data=self._data();issue=pd.DataFrame({"feedback_id":data.feedback_id,"predicted_issue_type_id":"IT01"})
        tax=pd.DataFrame({"issue_type_id":["IT01"],"policy_severity_floor":["low"]})
        chronological_severity_crossfit(data,issue,tax,True,min_prior_weeks=2,classifier_factory=FakeSeverity)
        week4_train=next(ids for ids,w in FakeSeverity.fits if w==3)
        self.assertNotIn("id-1",week4_train)


if __name__=="__main__": unittest.main()
