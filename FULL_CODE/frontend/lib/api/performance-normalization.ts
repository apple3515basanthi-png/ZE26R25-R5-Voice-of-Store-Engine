import type {
  BaselineComparisonMetric,
  EvaluationMetricGroup,
  ModelPerformanceResponse,
  PublicIncidentMetrics,
} from './types'

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {}
}

function pick<T>(recordValue: Record<string, unknown>, ...keys: string[]): T | undefined {
  for (const key of keys) {
    const value = recordValue[key]
    if (value !== undefined && value !== null) return value as T
  }
  return undefined
}

function normalizeGroup(value: unknown, aliases: Record<string, string>): EvaluationMetricGroup {
  const source = record(value)
  const normalized: EvaluationMetricGroup = { ...source }
  for (const [viewField, snapshotField] of Object.entries(aliases)) {
    const actual = source[snapshotField]
    if (actual !== undefined && actual !== null) normalized[viewField] = actual
    else if (source[viewField] !== undefined) normalized[viewField] = source[viewField]
  }
  return normalized
}

function normalizeComparison(value: unknown): BaselineComparisonMetric[] {
  if (!Array.isArray(value)) return []
  return value.map((item) => {
    const source = record(item)
    return {
      ...source,
      metric: pick<string>(source, 'metric_name', 'metric_id', 'metric'),
      scope: pick<string>(source, 'evaluation_scope', 'scope'),
      baseline: pick<number>(source, 'baseline_value', 'baseline'),
      final: pick<number>(source, 'final_value', 'final'),
    }
  })
}

function normalizeIncident(value: unknown): PublicIncidentMetrics {
  const source = record(value)
  return {
    ...source,
    first_valid_flag: pick<string>(source, 'public_incident_first_matching_flag', 'first_valid_flag'),
    lead_weeks: pick<number>(source, 'public_incident_lead_weeks', 'lead_weeks'),
    lead_score: pick<number>(source, 'public_lead_score', 'lead_score'),
  }
}

/** Map saved API snapshot field names to the stable performance-page view model. */
export function normalizeModelPerformance(value: ModelPerformanceResponse): ModelPerformanceResponse {
  return {
    ...value,
    temporal_oof: normalizeGroup(value.temporal_oof, {
      combined_classification: 'combined_classification_score',
    }),
    official_public_causal: normalizeGroup(value.official_public_causal, {
      primary: 'primary_score',
      classification: 'classification_score',
      lead: 'lead_score',
    }),
    full_public_in_sample: normalizeGroup(value.full_public_in_sample, {
      classification: 'classification_score',
      primary: 'primary_score',
    }),
    public_incident_detection: normalizeIncident(value.public_incident_detection),
    baseline_comparison: normalizeComparison(value.baseline_comparison),
  }
}
