/**
 * MOCK DATA — Model Performance & Validation Evidence matching ModelPerformanceResponse.
 * Clearly separates temporal OOF, official public causal submission, full-public
 * in-sample experiment, public incident detection, and hidden_test = "unknown".
 */
import type { ModelPerformanceResponse } from '@/lib/api/types'

export const MOCK_PERFORMANCE: ModelPerformanceResponse = {
  provenance: 'versioned public evaluation snapshot (mock copy)',
  freshly_computed: false,
  snapshot_matches_current_submission: true,
  temporal_oof: {
    scope: 'expanding-window temporal OOF (weeks 7–13, n=1,686; fold 4 previously inspected)',
    combined_classification: 0.905217,
    issue_macro_f1: 0.8918,
    severity_weighted_f1: 0.915,
    actionability_f1: 0.9223,
    actionable_precision: 0.91334,
    high_critical_actionable_precision: 0.9144,
    high_critical_severity_recall: 0.862,
    critical_precision: 1.0,
    critical_recall: 0.429,
    critical_support: 21,
    folds: [
      { fold: 'fold_1', validation_weeks: 'W7–W8', records: 448, baseline_combined: 0.5701, final_combined: 0.8812, issue_macro_f1: 0.8518, severity_weighted_f1: 0.8824, actionability_f1: 0.9389, actionable_precision: 0.9472 },
      { fold: 'fold_2', validation_weeks: 'W9–W10', records: 504, baseline_combined: 0.5829, final_combined: 0.8998, issue_macro_f1: 0.8875, severity_weighted_f1: 0.9105, actionability_f1: 0.9138, actionable_precision: 0.8978 },
      { fold: 'fold_3', validation_weeks: 'W11', records: 259, baseline_combined: 0.5403, final_combined: 0.9233, issue_macro_f1: 0.9156, severity_weighted_f1: 0.9403, actionability_f1: 0.9215, actionable_precision: 0.9 },
      { fold: 'fold_4', validation_weeks: 'W12–W13', records: 475, baseline_combined: 0.5807, final_combined: 0.9147, issue_macro_f1: 0.9043, severity_weighted_f1: 0.9352, actionability_f1: 0.915, actionable_precision: 0.9036 },
    ],
  },
  official_public_causal: {
    scope: 'official evaluator on causal submission (3,000 public labels, weeks 1–13)',
    classification: 0.76643,
    lead: 0.666667,
    primary: 0.726525,
    scored_valid_flags: 39,
    scored_total_flags: 39,
    scored_rejected_flags: 0,
    note: 'Uses public labels only — not hidden-test performance.',
  },
  full_public_in_sample: {
    scope: 'historical full-public in-sample experiment (NOT current submission)',
    classification: 0.99993,
    primary: 0.866625,
    note: 'Fitted and scored on the same 3,000 public labels. Retained strictly as a historical experiment.',
  },
  public_incident_detection: {
    incident: 'EX-1 (IT17 at ST-D69EG)',
    lead_weeks: 2,
    lead_score: 0.6667,
    first_valid_flag: '2026-05-04',
    runtime_limit_seconds: 600,
    all_weeks_runtime_seconds: 157.6,
    detectors: [
      { detector: 'Official Baseline', first_valid_flag: '2026-05-18', lead_vs_naive: '0 weeks', lead_score: 0.3333, scored_half_valid_flags: '27 / 27 (0 rejected)', flood_factor: 1 },
      { detector: 'Causal Statistical-Only', first_valid_flag: '2026-05-18', lead_vs_naive: '0 weeks', lead_score: 0.3333, scored_half_valid_flags: '39 / 39 (0 rejected)', flood_factor: 1 },
      { detector: 'Final Causal Operational-Priority', first_valid_flag: '2026-05-04', lead_vs_naive: '+2 weeks', lead_score: 0.6667, scored_half_valid_flags: '39 / 39 (0 rejected)', flood_factor: 1 },
    ],
  },
  baseline_comparison: [
    { metric: 'Combined Classification Score', scope: 'Temporal OOF (n=1,686)', baseline: 0.5798, final: 0.9052 },
    { metric: 'Issue Type Macro-F1', scope: 'Temporal OOF (n=1,686)', baseline: 0.5611, final: 0.8918 },
    { metric: 'Severity Weighted-F1', scope: 'Temporal OOF (n=1,686)', baseline: 0.4444, final: 0.915 },
    { metric: 'Actionability F1', scope: 'Temporal OOF (n=1,686)', baseline: 0.7528, final: 0.9223 },
    { metric: 'Actionable Precision', scope: 'Temporal OOF (n=1,686)', baseline: 0.6866, final: 0.9133 },
    { metric: 'High/Critical Actionable Precision', scope: 'Temporal OOF (n=1,686)', baseline: 0.7355, final: 0.9144 },
    { metric: 'High/Critical Severity Recall', scope: 'Temporal OOF (n=1,686)', baseline: 0.4201, final: 0.862 },
    { metric: 'Official Public Primary Score (causal)', scope: 'Official evaluator (public truth)', baseline: 0.4808, final: 0.726525 },
  ],
  limitations: [
    { title: 'Public lead-time evaluation covers one worked incident (EX-1)', body: 'Hidden-test performance on the 3 planted incidents in weeks 14–26 is unobserved.' },
    { title: 'Historical in-sample experiment is separate from current causal submission', body: 'The prior 0.999930 classification / 0.866625 primary score was in-sample on the same 3,000 public labels and is not the current submission metric.' },
    { title: 'Critical severity recall remains modest (42.9% OOF)', body: 'On 21 critical OOF records, precision is 100.0% and recall is 42.9% (9/21); combined high/critical recall is 86.2%.' },
    { title: 'Weekly 3-flag budget is 100% saturated', body: 'All 26/26 weeks hit the 3-flag cap (mean 49.42 candidates/week; median rank-3 minus rank-4 priority margin 0.0122).' },
    { title: 'Unresolved store attribution on missing-store feedback', body: '7,349 of 10,999 blank store_id rows have no unambiguous locality match and remain administrator-only.' },
    { title: 'Hidden-test performance is unknown', body: 'Hidden labels and planted incidents for weeks 14–26 are held by the organisers.' },
  ],
  hidden_test: 'unknown',
  data_source: 'mock',
}
