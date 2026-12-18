/**
 * MOCK DATA — Feedback records (historical + in-memory live_unscored) and Owner Routing.
 * Matches FeedbackResponse and OwnerRoutingResponse contracts.
 */
import type {
  EscalationLevel,
  FeedbackResponse,
  OwnerFunction,
  OwnerRoutingItem,
  OwnerRoutingResponse,
  Severity,
} from '@/lib/api/types'
import { UNRESOLVED_REGION } from '@/lib/api/types'
import { findMockCategory } from './reference'

function makeConf(issueVal: number, sevVal: number, actVal: number) {
  return {
    issue_type: { type: 'decision_margin_gap', value: issueVal, calibrated: false as const },
    severity: { type: 'decision_margin_gap_not_probability', value: sevVal, calibrated: false as const },
    actionability: { type: 'decision_score_not_probability', value: actVal, calibrated: false as const },
  }
}

function makeRecord(opts: {
  feedback_id: string
  created_at: string
  week_start?: string
  channel: string
  region: string
  store_id: string | null
  provenance_store: 'provided' | 'inferred_exact_locality' | 'no_locality_match'
  issue_type_id: string
  severity: Severity
  actionable: boolean
  escalation_level: EscalationLevel
  priority_rank: number
  text: string
  rating?: number | null
}): FeedbackResponse {
  const cat = findMockCategory(opts.issue_type_id)
  return {
    feedback_id: opts.feedback_id,
    issue_type_id: opts.issue_type_id,
    issue_type: cat?.issue_type ?? opts.issue_type_id,
    severity: opts.severity,
    actionable: opts.actionable,
    owner_function: (cat?.owner_function ?? 'Store Ops') as OwnerFunction,
    store_id_original: opts.provenance_store === 'provided' ? opts.store_id : null,
    store_id_resolved: opts.store_id,
    store_id_provenance: opts.provenance_store,
    escalation_level: opts.escalation_level,
    priority_rank: opts.priority_rank,
    operational_task_created: opts.actionable,
    recommended_action: opts.actionable ? 'Review store queue and execute standard corrective action.' : null,
    suggested_response_target: opts.actionable ? 'Review within policy SLA window.' : 'Monitor only.',
    confidence: makeConf(0.68, 0.59, opts.actionable ? 0.82 : -0.35),
    text: opts.text,
    channel: opts.channel,
    rating: opts.rating ?? null,
    created_at: opts.created_at,
    created_by: null,
    persisted: true,
    region: opts.region,
    week_start: opts.week_start ?? '2026-09-21',
    provenance: 'historical',
  }
}

export const MOCK_HISTORICAL_RECORDS: FeedbackResponse[] = [
  makeRecord({
    feedback_id: 'FB-YMWH82ER',
    created_at: '2026-09-26T14:39:53Z',
    channel: 'in_app',
    region: 'Central',
    store_id: 'ST-XAHPU',
    provenance_store: 'provided',
    issue_type_id: 'IT18',
    severity: 'critical',
    actionable: true,
    escalation_level: 'L4_immediate_incident_command',
    priority_rank: 4,
    rating: 1,
    text: 'SAFFRON SELECT MULTIGRAIN COOKIES MEN PEANUT HAI PAR LABEL PE KAHIN NAHI LIKHA, MERE BACHCHE KO ALLERGY HAIN. Aapki MP Nagar branch ki baat hai.',
  }),
  makeRecord({
    feedback_id: 'FB-3TO6YXAJ',
    created_at: '2026-09-25T21:26:01Z',
    channel: 'in_app',
    region: 'Central',
    store_id: 'ST-XAHPU',
    provenance_store: 'provided',
    issue_type_id: 'IT18',
    severity: 'critical',
    actionable: true,
    escalation_level: 'L4_immediate_incident_command',
    priority_rank: 4,
    rating: 1,
    text: 'My son broke out in rashes after Saffron Select Multigrain Cookies, the pack does not declare peanut at all. So frustrating.',
  }),
  makeRecord({
    feedback_id: 'FB-NX2ENHOE',
    created_at: '2026-09-25T20:12:17Z',
    channel: 'online_review',
    region: 'Central',
    store_id: 'ST-XAHPU',
    provenance_store: 'inferred_exact_locality',
    issue_type_id: 'IT18',
    severity: 'critical',
    actionable: true,
    escalation_level: 'L4_immediate_incident_command',
    priority_rank: 4,
    rating: 1,
    text: 'Yeh MP Nagar wale store ki baat hai. Butter cookies ki ingredient list mein peanut nahi likha, khaane ke baad mujhe allergic reaction ho gaya.',
  }),
  makeRecord({
    feedback_id: 'FB-CSDLZAYV',
    created_at: '2026-09-25T09:53:59Z',
    channel: 'online_review',
    region: 'Central',
    store_id: 'ST-XAHPU',
    provenance_store: 'provided',
    issue_type_id: 'IT18',
    severity: 'critical',
    actionable: true,
    escalation_level: 'L4_immediate_incident_command',
    priority_rank: 4,
    rating: 1,
    text: 'Bahut nirasha hui. Saffron Select Multigrain Cookies ki ingredient list mein peanut nahi likha, khaane ke baad allergic reaction ho gaya.',
  }),
  makeRecord({
    feedback_id: 'FB-YSORXWS6',
    created_at: '2026-09-27T23:53:08Z',
    channel: 'online_review',
    region: UNRESOLVED_REGION,
    store_id: null,
    provenance_store: 'no_locality_match',
    issue_type_id: 'IT23',
    severity: 'high',
    actionable: true,
    escalation_level: 'L3_urgent_functional_escalation',
    priority_rank: 3,
    rating: 2,
    text: 'Mock sample: unresolved-store online delivery delay record (visible to administrators only).',
  }),
  makeRecord({
    feedback_id: 'FB-RZCKH4X7',
    created_at: '2026-09-27T23:52:22Z',
    channel: 'online_review',
    region: 'South',
    store_id: 'ST-BLYKN',
    provenance_store: 'provided',
    issue_type_id: 'IT01',
    severity: 'medium',
    actionable: true,
    escalation_level: 'L2_priority_queue',
    priority_rank: 2,
    rating: 2,
    text: 'Mock sample: checkout queue waited over 25 minutes during evening rush.',
  }),
  makeRecord({
    feedback_id: 'FB-LHFE639X',
    created_at: '2026-09-27T23:46:13Z',
    channel: 'in_app',
    region: 'East',
    store_id: 'ST-H0PEI',
    provenance_store: 'provided',
    issue_type_id: 'IT10',
    severity: 'high',
    actionable: true,
    escalation_level: 'L3_urgent_functional_escalation',
    priority_rank: 3,
    rating: 1,
    text: 'Mock sample: chilled dairy cabinet temperature felt noticeably warm.',
  }),
  makeRecord({
    feedback_id: 'FB-EWTSRDOR',
    created_at: '2026-09-27T23:44:48Z',
    channel: 'online_review',
    region: 'East',
    store_id: 'ST-D69EG',
    provenance_store: 'provided',
    issue_type_id: 'IT14',
    severity: 'medium',
    actionable: true,
    escalation_level: 'L2_priority_queue',
    priority_rank: 2,
    rating: 3,
    text: 'Mock sample: staple pantry shelves were empty by Sunday afternoon.',
  }),
  makeRecord({
    feedback_id: 'FB-5MD23ZRL',
    created_at: '2026-09-27T23:43:26Z',
    channel: 'online_review',
    region: 'North',
    store_id: 'ST-NPYQ5',
    provenance_store: 'provided',
    issue_type_id: 'IT28',
    severity: 'medium',
    actionable: true,
    escalation_level: 'L2_priority_queue',
    priority_rank: 2,
    rating: 2,
    text: 'Mock sample: refund for returned item has not posted after 5 days.',
  }),
  makeRecord({
    feedback_id: 'FB-T6TZM2OF',
    created_at: '2026-09-27T23:33:53Z',
    channel: 'staff_shift_note',
    region: 'South',
    store_id: 'ST-KXEU6',
    provenance_store: 'provided',
    issue_type_id: 'IT08',
    severity: 'high',
    actionable: false,
    escalation_level: 'watch_only_safety_review',
    priority_rank: 3,
    rating: null,
    text: 'Mock sample: brief floor spill reported near produce aisle; cleared pending review.',
  }),
  makeRecord({
    feedback_id: 'FB-MWQLGE62',
    created_at: '2026-09-27T23:15:05Z',
    channel: 'staff_shift_note',
    region: 'Central',
    store_id: 'ST-XAHPU',
    provenance_store: 'provided',
    issue_type_id: 'NI01',
    severity: 'low',
    actionable: false,
    escalation_level: 'no_action',
    priority_rank: 0,
    rating: 5,
    text: 'Mock sample: positive customer compliment on fast staff assistance.',
  }),
]

/** In-memory store for newly created mock live_unscored feedback. */
export const MOCK_LIVE_RECORDS: FeedbackResponse[] = []

export function recordToRoutingItem(rec: FeedbackResponse): OwnerRoutingItem {
  return {
    feedback_id: rec.feedback_id,
    issue_type_id: rec.issue_type_id,
    issue_type: rec.issue_type,
    owner_function: rec.owner_function,
    store_routing_status: rec.store_id_resolved ? 'store_routed' : 'regional_triage',
    escalation_level: rec.escalation_level,
    priority_rank: rec.priority_rank,
    operational_task_created: rec.operational_task_created,
    recommended_action: rec.recommended_action,
    suggested_response_target: rec.suggested_response_target,
    store_id: rec.store_id_resolved,
    region: rec.region,
    week_start: rec.week_start,
    severity: rec.severity,
    actionable: rec.actionable,
    source: rec.provenance === 'live_unscored' ? 'live' : 'historical',
  }
}

export const MOCK_ROUTING_AGGREGATE: Omit<OwnerRoutingResponse, 'items' | 'limit' | 'offset' | 'total' | 'next_offset' | 'source' | 'source_counts'> = {
  total_records: 39769,
  actionable_tasks: 24548,
  watch_only_records: 834,
  monitor_records: 6499,
  suppressed_nonissues: 7888,
  department_distribution: [
    { owner_function: 'Supply Chain', actionable: 6900, watch_only: 210, monitor_only: 2590, non_issue: 0, total: 9700 },
    { owner_function: 'Store Ops', actionable: 7300, watch_only: 360, monitor_only: 1440, non_issue: 0, total: 9100 },
    { owner_function: 'None (not actionable)', actionable: 0, watch_only: 0, monitor_only: 0, non_issue: 7888, total: 7888 },
    { owner_function: 'Digital', actionable: 4400, watch_only: 70, monitor_only: 1330, non_issue: 0, total: 5800 },
    { owner_function: 'Merchandising', actionable: 3600, watch_only: 164, monitor_only: 736, non_issue: 0, total: 4500 },
    { owner_function: 'HR', actionable: 2100, watch_only: 30, monitor_only: 403, non_issue: 0, total: 2533 },
  ],
  priority_distribution: [
    { priority_rank: 4, label: 'P4 · Immediate incident command', count: 163 },
    { priority_rank: 3, label: 'P3 · Urgent functional / watch-only', count: 5243 },
    { priority_rank: 2, label: 'P2 · Priority queue', count: 9840 },
    { priority_rank: 1, label: 'P1 · Routine weekly action', count: 9302 },
    { priority_rank: 0, label: 'P0 · Monitor / non-issue', count: 15221 },
  ],
  field_quality: {
    department_distribution: 'approximate',
    items: 'partial',
  },
  data_source: 'mock',
}
