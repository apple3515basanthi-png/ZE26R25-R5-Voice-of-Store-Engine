import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { normalizeModelPerformance } from '../lib/api/performance-normalization.ts'

const snapshot = JSON.parse(readFileSync(new URL('../../FULL_CODE/evaluation/evaluation_snapshot.json', import.meta.url), 'utf8'))
const metrics = snapshot.dashboard_metrics
const detection = metrics.emerging_detection_and_official_evaluation
const incident = detection.public_incident_detection
const apiResponse = {
  provenance: 'versioned public evaluation snapshot',
  freshly_computed: false,
  snapshot_matches_current_submission: true,
  temporal_oof: metrics.classification_temporal_oof,
  baseline_comparison: metrics.baseline_comparison,
  full_public_in_sample: detection.full_public_in_sample_experiment,
  official_public_causal: detection.official_public_causal_submission,
  public_incident_detection: {
    public_incident_id: detection.public_incident_id,
    public_incident_first_matching_flag: detection.public_incident_first_matching_flag,
    public_incident_lead_weeks: detection.public_incident_lead_weeks,
    public_lead_score: detection.public_lead_score,
  },
  limitations: metrics.limitations_and_disclosures,
  hidden_test: 'unknown',
}

test('maps saved evaluation snapshot fields to dynamic performance page fields', () => {
  const normalized = normalizeModelPerformance(apiResponse)
  assert.equal(normalized.temporal_oof.combined_classification, metrics.classification_temporal_oof.combined_classification_score)
  assert.equal(normalized.official_public_causal.primary, detection.official_public_causal_submission.primary_score)
  assert.equal(normalized.official_public_causal.classification, detection.official_public_causal_submission.classification_score)
  assert.equal(normalized.official_public_causal.lead, detection.official_public_causal_submission.lead_score)
  assert.equal(normalized.public_incident_detection.lead_weeks, detection.public_incident_lead_weeks)
  assert.equal(normalized.public_incident_detection.first_valid_flag, detection.public_incident_first_matching_flag)
  assert.equal(normalized.public_incident_detection.lead_score, detection.public_lead_score)
  assert.equal(normalized.full_public_in_sample.classification, detection.full_public_in_sample_experiment.classification_score)
  assert.equal(normalized.full_public_in_sample.primary, detection.full_public_in_sample_experiment.primary_score)
  assert.equal(normalized.baseline_comparison[0].metric, metrics.baseline_comparison[0].metric_name)
  assert.equal(normalized.baseline_comparison[0].baseline, metrics.baseline_comparison[0].baseline_value)
  assert.equal(normalized.baseline_comparison[0].final, metrics.baseline_comparison[0].final_value)
  assert.equal(normalized.hidden_test, 'unknown')
  assert.equal(normalized.freshly_computed, false)
})
