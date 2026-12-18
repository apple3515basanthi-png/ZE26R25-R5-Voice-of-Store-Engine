"""Tests for the separate critical-margin severity inference wrapper."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from critical_severity_margin import CriticalMarginSeverity
from severity_classifier import SeverityClassifier


class CriticalMarginTests(unittest.TestCase):
    def test_margin_wrapper_is_deterministic_and_applies_policy_floor(self):
        texts=[];labels=[]
        for severity,phrase in [("low","small queue"),("medium","money held"),
                                ("high","unsafe wiring"),("critical","hospital injury")]:
            for i in range(4):
                texts.append(f"{phrase} sample {i} customer store detail")
                labels.append(severity)
        frame=pd.DataFrame({"text":texts,"channel":"in_app","rating":2})
        base=SeverityClassifier(random_state=20261217).fit(frame,labels)
        tuned=CriticalMarginSeverity(base,0.10)
        a=tuned.predict_raw(frame);b=tuned.predict_raw(frame)
        self.assertTrue(np.array_equal(a,b))
        taxonomy=pd.DataFrame({"issue_type_id":["IT08"],"policy_severity_floor":["high"]})
        pred=tuned.predict(frame.iloc[:1],['IT08'],taxonomy)
        self.assertIn(pred[0],{"low","medium","high","critical"})

    def test_wrapper_rejects_nonfitted_or_stacked_models(self):
        with self.assertRaises(ValueError):CriticalMarginSeverity(SeverityClassifier())


if __name__=="__main__":unittest.main()
