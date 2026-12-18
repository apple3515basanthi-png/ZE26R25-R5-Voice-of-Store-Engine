import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { normalizeBriefIssue, normalizeWeeklyBrief } from '../lib/api/brief-normalization.ts'

const artifact = JSON.parse(readFileSync(new URL('../../reports/briefs/regional_weekly_briefs.json', import.meta.url), 'utf8'))
const rawBrief = artifact.briefs.find((brief) => brief.top_issues.length > 0)
const rawIssue = rawBrief.top_issues[0]

test('normalizes actual brief issue counts, store IDs, evidence, trend and owner fields', () => {
  const issue = normalizeBriefIssue(rawIssue)
  assert.equal(issue.affected_stores_count, rawIssue.affected_stores_count)
  assert.deepEqual(issue.stores.map((store) => store.store_id), rawIssue.affected_store_ids)
  assert.equal(issue.stores.length, rawIssue.affected_stores_count)
  assert.equal(issue.unique_volume, rawIssue.current_unique_count)
  assert.equal(issue.raw_volume, rawIssue.current_raw_count)
  assert.equal(issue.actionable, rawIssue.actionable_count)
  assert.equal(issue.actionable_total, rawIssue.current_unique_count)
  assert.equal(issue.severity, rawIssue.max_severity)
  assert.equal(issue.owner_function, rawIssue.owner_function)
  assert.equal(issue.escalation_level, rawIssue.escalation_level)
  assert.deepEqual(issue.evidence_feedback_ids, rawIssue.evidence_feedback_ids)
  assert.equal(issue.emerging_alert_count, rawIssue.emerging_alert_count)
  assert.equal(issue.recommended_action, rawIssue.recommended_action)
  assert.equal(issue.trend_delta, rawIssue.wow_delta)
  assert.equal(issue.trend_pct, rawIssue.wow_pct === null ? null : rawIssue.wow_pct * 100)
  assert.equal(issue.quotes[0].feedback_id, rawIssue.quotes[0].feedback_id)
  assert.equal(issue.quotes[0].text, rawIssue.quotes[0].quote)
  assert.equal(issue.quotes[0].store_id, rawIssue.quotes[0].store_id)
})

test('normalizes the full API brief summary, stores, issues and unresolved context', () => {
  const brief = normalizeWeeklyBrief(rawBrief)
  assert.equal(brief.stats.unique_feedback, rawBrief.summary.unique_feedback_count)
  assert.equal(brief.stats.raw_feedback, rawBrief.summary.raw_feedback_count)
  assert.equal(brief.stats.stores, rawBrief.stores_in_region)
  assert.equal(brief.stats.actionable_items, rawBrief.summary.operational_actionable_count)
  assert.equal(brief.stats.unresolved_chain_records, rawBrief.unresolved_store_context.chain_unique_unresolved_feedback_in_week)
  assert.equal(brief.top_issues[0].stores.length, rawIssue.affected_stores_count)
  assert.ok(brief.summary.includes(String(rawBrief.summary.unique_feedback_count)))
})

test('rejects a malformed issue instead of masking missing affected-store data', () => {
  assert.throws(
    () => normalizeBriefIssue({ ...rawIssue, affected_store_ids: undefined }),
    /missing affected_store_ids/,
  )
})
