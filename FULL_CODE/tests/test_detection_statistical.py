from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import betabinom

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "FULL_CODE") not in sys.path:
    sys.path.insert(0, str(ROOT / "FULL_CODE"))

from detection.statistical import _synthetic_inputs, score_all_methods


def panels(store):
    region = store.groupby(["region","issue_type_id","week_start"],as_index=False).agg(
        issue_feedback_count=("issue_feedback_count","sum"),
        unique_store_feedback_volume=("unique_store_feedback_volume","sum"))
    chain = store.groupby(["issue_type_id","week_start"],as_index=False).agg(
        issue_feedback_count=("issue_feedback_count","sum"),
        unique_store_feedback_volume=("unique_store_feedback_volume","sum"))
    return region, chain


class StatisticalDetectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store, cls.region, cls.chain, cls.scenarios = _synthetic_inputs()
        cls.scored = score_all_methods(cls.store,cls.region,cls.chain,window=8)
        cls.last_week = cls.store.week_start.max().strftime("%Y-%m-%d")

    def row(self, method, store):
        frame=self.scored[method]
        return frame[(frame.week_start.eq(self.last_week))&(frame.store_id.eq(store))].iloc[0]

    def test_sudden_and_chain_wide_increases_score_above_stable_rate(self):
        stable=self.row("beta_binomial","syn_stable_volume")
        sudden=self.row("beta_binomial","syn_sudden")
        self.assertLess(stable.tail_probability,.9)
        self.assertLess(stable.anomaly_score,1.0)
        self.assertGreater(sudden.anomaly_score,stable.anomaly_score)
        self.assertLess(sudden.tail_probability,1e-6)
        for store in ("syn_chain_a","syn_chain_b","syn_chain_c"):
            self.assertLess(self.row("beta_binomial",store).tail_probability,.01)

    def test_stable_rate_with_higher_volume_does_not_look_like_rate_increase(self):
        official=self.row("official_style","syn_stable_volume")
        smoothed=self.row("smoothed_rate","syn_stable_volume")
        beta=self.row("beta_binomial","syn_stable_volume")
        self.assertGreater(official.anomaly_score,3.0)  # raw count reference is volume-sensitive
        self.assertLess(abs(smoothed.relative_increase),.03)
        self.assertGreater(beta.tail_probability,.1)

    def test_duplicate_inflation_uses_deduplicated_rate_and_count(self):
        raw=self.row("official_style","syn_duplicate")
        rate=self.row("smoothed_rate","syn_duplicate")
        beta=self.row("beta_binomial","syn_duplicate")
        self.assertEqual(raw.raw_current_issue_count,20)
        self.assertEqual(rate.current_issue_count,1)
        self.assertEqual(rate.store_feedback_volume,1)
        self.assertEqual(beta.current_issue_count,1)
        self.assertEqual(beta.supporting_evidence_count,1)

    def test_sparse_and_zero_history_are_finite_and_shrunk(self):
        sparse=self.row("beta_binomial","syn_sparse")
        zero=self.row("beta_binomial","syn_zero_history")
        self.assertTrue(np.isfinite(sparse.anomaly_score))
        self.assertTrue(np.isfinite(zero.anomaly_score))
        self.assertGreaterEqual(sparse.tail_probability,0.0)
        self.assertLessEqual(sparse.tail_probability,1.0)
        self.assertEqual(sparse.historical_store_nonzero_issue_weeks,0)
        self.assertEqual(sparse.historical_store_exposure_unique,40)
        self.assertGreater(sparse.historical_region_exposure_unique,0)

    def test_beta_binomial_tail_matches_scipy_formula(self):
        row=self.row("beta_binomial","syn_sudden")
        expected=float(betabinom.sf(int(row.current_issue_count)-1,int(row.store_feedback_volume),
                                    float(row.posterior_alpha),float(row.posterior_beta)))
        self.assertAlmostEqual(row.tail_probability,expected,places=12)
        self.assertAlmostEqual(row.anomaly_score,-np.log10(expected),places=12)

    def test_extreme_tail_is_clipped_to_finite_numerically_safe_score(self):
        store=self.store.copy()
        mask=store.store_id.eq("syn_sudden") & store.week_start.eq(store.week_start.max())
        store.loc[mask,"issue_feedback_count"]=5000
        store.loc[mask,"raw_issue_feedback_count"]=5000
        store.loc[mask,"unique_store_feedback_volume"]=5000
        store.loc[mask,"total_store_feedback_volume"]=5000
        store.loc[mask,"supporting_feedback_ids"]="a;b"
        region,chain=panels(store)
        out=score_all_methods(store,region,chain,window=8)["beta_binomial"]
        row=out[out.store_id.eq("syn_sudden") & out.week_start.eq(store.week_start.max().strftime("%Y-%m-%d"))].iloc[0]
        self.assertTrue(np.isfinite(row.tail_probability))
        self.assertGreater(row.tail_probability,0.0)
        self.assertLessEqual(row.tail_probability,1.0)
        self.assertTrue(np.isfinite(row.anomaly_score))

    def test_future_weeks_cannot_change_earlier_scores(self):
        target=self.store.week_start.sort_values().unique()[-2]
        original=score_all_methods(self.store,self.region,self.chain,window=8)
        altered=self.store.copy()
        altered.loc[altered.week_start.gt(target),"issue_feedback_count"] += 500
        altered.loc[altered.week_start.gt(target),"raw_issue_feedback_count"] += 500
        altered.loc[altered.week_start.gt(target),"unique_store_feedback_volume"] += 500
        altered.loc[altered.week_start.gt(target),"total_store_feedback_volume"] += 500
        region,chain=panels(altered)
        changed=score_all_methods(altered,region,chain,window=8)
        for method in original:
            a=original[method].loc[original[method].week_start.eq(target)].sort_values("store_id").reset_index(drop=True)
            b=changed[method].loc[changed[method].week_start.eq(target)].sort_values("store_id").reset_index(drop=True)
            pd.testing.assert_series_equal(a.anomaly_score,b.anomaly_score,check_names=False)
            pd.testing.assert_series_equal(a.historical_expected_rate,b.historical_expected_rate,check_names=False)


if __name__=="__main__":
    unittest.main()
