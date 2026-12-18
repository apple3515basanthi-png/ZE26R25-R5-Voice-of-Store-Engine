import type { BriefIssue, BriefQuote, WeeklyBriefApiItem, WeeklyBriefItem } from './types'

type RawBriefQuote = {
  feedback_id: string
  store_id: string
  store_name?: string
  channel: string
  severity: BriefQuote['severity']
  quote: string
}

type RawBriefIssue = {
  rank: number
  issue_type_id: string
  issue_type: string
  max_severity: BriefIssue['severity']
  owner_function: BriefIssue['owner_function']
  escalation_level: BriefIssue['escalation_level']
  current_unique_count: number
  current_raw_count: number
  affected_stores_count: number
  affected_store_ids: string[]
  affected_stores_display?: string
  wow_delta: number | null
  wow_pct: number | null
  trend_label?: string
  actionable_count: number
  is_emerging_alert: boolean
  emerging_alert_count: number
  emerging_alert_stores: string[]
  evidence_feedback_ids: string[]
  recommended_action: string
  suggested_response_target: string
  quotes: RawBriefQuote[]
}

function requiredNumber(value: unknown, field: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(`Regional brief field ${field} must be a finite number`)
  }
  return value
}

function requiredString(value: unknown, field: string): string {
  if (typeof value !== 'string') throw new TypeError(`Regional brief field ${field} must be a string`)
  return value
}

function storeNamesById(display: string | undefined): Map<string, string> {
  const names = new Map<string, string>()
  for (const part of (display ?? '').split(/,\s*(?=[^,]+\s+\()/)) {
    const match = part.trim().match(/^(.+?)\s+\((.*)\)$/)
    if (match) names.set(match[1].trim(), match[2].trim())
  }
  return names
}

/** Convert the generated brief artifact's raw issue shape into the frontend view model. */
export function normalizeBriefIssue(value: unknown): BriefIssue {
  if (!value || typeof value !== 'object') throw new TypeError('Regional brief issue must be an object')
  const raw = value as RawBriefIssue
  if (!Array.isArray(raw.affected_store_ids)) {
    throw new TypeError(`Regional brief issue ${String(raw.issue_type_id)} is missing affected_store_ids`)
  }
  if (!Array.isArray(raw.quotes)) {
    throw new TypeError(`Regional brief issue ${String(raw.issue_type_id)} is missing quotes`)
  }
  if (!Array.isArray(raw.evidence_feedback_ids) || !Array.isArray(raw.emerging_alert_stores)) {
    throw new TypeError(`Regional brief issue ${String(raw.issue_type_id)} is missing evidence or emerging-store identifiers`)
  }

  const names = storeNamesById(raw.affected_stores_display)
  const stores = raw.affected_store_ids.map((storeId) => ({
    store_id: requiredString(storeId, 'affected_store_ids[]'),
    store_name: names.get(storeId) ?? storeId,
  }))
  const quotes: BriefQuote[] = raw.quotes.map((quote) => ({
    feedback_id: requiredString(quote.feedback_id, 'quotes[].feedback_id'),
    store_id: requiredString(quote.store_id, 'quotes[].store_id'),
    store_name: quote.store_name,
    channel: requiredString(quote.channel, 'quotes[].channel') as BriefQuote['channel'],
    severity: quote.severity,
    text: requiredString(quote.quote, 'quotes[].quote'),
  }))

  if (typeof raw.is_emerging_alert !== 'boolean') {
    throw new TypeError(`Regional brief issue ${raw.issue_type_id} is missing is_emerging_alert`)
  }

  return {
    rank: requiredNumber(raw.rank, 'rank'),
    issue_type_id: requiredString(raw.issue_type_id, 'issue_type_id'),
    issue_type: requiredString(raw.issue_type, 'issue_type'),
    severity: raw.max_severity,
    owner_function: raw.owner_function,
    escalation_level: raw.escalation_level,
    unique_volume: requiredNumber(raw.current_unique_count, 'current_unique_count'),
    raw_volume: requiredNumber(raw.current_raw_count, 'current_raw_count'),
    trend_delta: raw.wow_delta,
    trend_pct: raw.wow_pct === null ? null : raw.wow_pct * 100,
    trend_label: raw.trend_label,
    actionable: requiredNumber(raw.actionable_count, 'actionable_count'),
    actionable_total: requiredNumber(raw.current_unique_count, 'current_unique_count'),
    affected_stores_count: requiredNumber(raw.affected_stores_count, 'affected_stores_count'),
    stores,
    evidence_feedback_ids: raw.evidence_feedback_ids,
    emerging_alert_count: requiredNumber(raw.emerging_alert_count, 'emerging_alert_count'),
    emerging_alert_stores: raw.emerging_alert_stores,
    recommended_action: requiredString(raw.recommended_action, 'recommended_action'),
    suggested_response_target: requiredString(raw.suggested_response_target, 'suggested_response_target'),
    causal_emerging_alert: raw.is_emerging_alert,
    quotes,
  }
}

/** Normalize every API-only regional brief field used by the dashboard and print sheet. */
export function normalizeWeeklyBrief(brief: WeeklyBriefApiItem): WeeklyBriefItem {
  const summary = typeof brief.summary === 'object' && brief.summary !== null ? brief.summary : {}
  const trend = summary.operational_trend as Record<string, unknown> | undefined
  const precision = brief.precision_statement
  const precisionNote = typeof precision === 'object' && precision !== null && typeof precision.scope_note === 'string'
    ? precision.scope_note
    : 'Historical regional brief values are retrospective summaries; causal emerging alerts use as-of-week evidence.'
  const stats = {
    unique_feedback: requiredNumber(summary.unique_feedback_count, 'summary.unique_feedback_count'),
    raw_feedback: requiredNumber(summary.raw_feedback_count, 'summary.raw_feedback_count'),
    stores: requiredNumber(brief.stores_in_region, 'stores_in_region'),
    operational_issues: requiredNumber(summary.operational_unique_count, 'summary.operational_unique_count'),
    wow_delta: typeof trend?.wow_delta === 'number' ? trend.wow_delta : null,
    wow_pct: typeof trend?.wow_pct === 'number' ? trend.wow_pct * 100 : null,
    wow_label: typeof trend?.trend_label === 'string' ? trend.trend_label : undefined,
    actionable_items: requiredNumber(summary.operational_actionable_count, 'summary.operational_actionable_count'),
    categories: requiredNumber(summary.distinct_operational_issues, 'summary.distinct_operational_issues'),
    high_critical: requiredNumber(summary.high_or_critical_count, 'summary.high_or_critical_count'),
    causal_emerging_alerts: requiredNumber(summary.emerging_alerts_in_region, 'summary.emerging_alerts_in_region'),
    unresolved_chain_records: requiredNumber(
      brief.unresolved_store_context?.chain_unique_unresolved_feedback_in_week,
      'unresolved_store_context.chain_unique_unresolved_feedback_in_week',
    ),
    precision_note: precisionNote,
  }
  const summaryText = `Regional brief: ${stats.unique_feedback.toLocaleString()} unique feedback records across ${stats.stores} stores; ${stats.operational_issues} operational issues, ${stats.actionable_items} actionable.`

  return {
    ...brief,
    brief_id: brief.brief_id || `${brief.region}:${brief.week_start}`,
    summary: summaryText,
    week_number: typeof brief.week_index === 'number' ? brief.week_index : undefined,
    week_end: brief.week_end ?? undefined,
    stats,
    top_issues: (brief.top_issues ?? []).map(normalizeBriefIssue),
    preview_url: brief.preview_url || `/v1/weekly-briefs/${encodeURIComponent(brief.region)}/${encodeURIComponent(brief.week_start)}/preview`,
    download_url: brief.download_url || `/v1/weekly-briefs/${encodeURIComponent(brief.region)}/${encodeURIComponent(brief.week_start)}/download`,
  }
}
