/**
 * MOCK CLASSIFIER & CSV PARSER — strictly aligned with frontend-api-contract.md.
 * - Preview returns persisted: false, preview_only: true (no in-memory write).
 * - Persistent create returns persisted: true and stores in an in-memory mock list.
 * - CSV enforces max 1 MiB, max 500 rows, required `text`, allowed optional
 *   columns `channel`, `rating`, `store_id`, `created_at`, and rejects unknown columns.
 * - This keyword placeholder is NOT the trained model.
 */
import type {
  AuthUser,
  EscalationLevel,
  FeedbackCreateRequest,
  FeedbackPreviewResponse,
  FeedbackResponse,
  FeedbackUploadError,
  FeedbackUploadResponse,
  OwnerFunction,
  Severity,
} from '@/lib/api/types'
import { CSV_ALLOWED_COLUMNS, MAX_CSV_BYTES, MAX_CSV_ROWS, UNRESOLVED_REGION } from '@/lib/api/types'
import { findMockCategory, findMockStore } from './reference'

interface MockRule {
  code: string
  keywords: string[]
  severity: Severity
  escalation: EscalationLevel
  rank: number
  action: string | null
  target: string | null
}

const RULES: MockRule[] = [
  {
    code: 'IT18',
    keywords: ['allergen', 'allergy', 'allergic', 'peanut', 'ingredient', 'label'],
    severity: 'critical',
    escalation: 'L4_immediate_incident_command',
    rank: 4,
    action: 'Withdraw mislabelled product from display immediately, verify allergen/veg-dot declaration, and notify Merchandising compliance.',
    target: 'Suggested immediate same-day escalation to Store Ops / Functional Head and Safety Lead.',
  },
  {
    code: 'IT10',
    keywords: ['freezer', 'chiller', 'refrigerat', 'warm', 'melted', 'cold-chain', 'dairy'],
    severity: 'high',
    escalation: 'L3_urgent_functional_escalation',
    rank: 3,
    action: 'Check chiller/freezer temperatures immediately, quarantine compromised chilled stock, and log maintenance dispatch.',
    target: 'Suggested urgent functional review within 24 hours.',
  },
  {
    code: 'IT08',
    keywords: ['wet floor', 'wiring', 'falling', 'slipped', 'injury', 'hazard'],
    severity: 'high',
    escalation: 'L3_urgent_functional_escalation',
    rank: 3,
    action: 'Isolate the physical hazard immediately, place warning signage, and notify Store Ops safety lead.',
    target: 'Suggested urgent functional review within 24 hours.',
  },
  {
    code: 'IT23',
    keywords: ['delivery', 'delivered', 'slot', 'late'],
    severity: 'high',
    escalation: 'L3_urgent_functional_escalation',
    rank: 3,
    action: 'Review last-mile dispatch slot adherence and capacity bottlenecks with Supply Chain delivery ops.',
    target: 'Suggested urgent functional review within 24 hours.',
  },
  {
    code: 'IT28',
    keywords: ['refund', 'return', 'money back'],
    severity: 'medium',
    escalation: 'L2_priority_queue',
    rank: 2,
    action: 'Audit pending return/refund tickets and clear overdue customer refund settlements.',
    target: 'Suggested functional queue review within 48–72 hours.',
  },
  {
    code: 'IT01',
    keywords: ['queue', 'billing', 'checkout', 'counter', 'waited'],
    severity: 'medium',
    escalation: 'L2_priority_queue',
    rank: 2,
    action: 'Open additional billing counters during peak hours and verify POS scanner speed.',
    target: 'Suggested functional queue review within 48–72 hours.',
  },
  {
    code: 'IT16',
    keywords: ['expired', 'expiry'],
    severity: 'high',
    escalation: 'L3_urgent_functional_escalation',
    rank: 3,
    action: 'Audit shelf expiry dates for the cited category and pull expired units immediately.',
    target: 'Suggested urgent functional review within 24 hours.',
  },
]

const idempotencyCache = new Map<string, { fingerprint: string; response: FeedbackResponse }>()

function buildPrediction(
  input: FeedbackCreateRequest,
  user: AuthUser | null,
  persisted: boolean,
): FeedbackResponse | FeedbackPreviewResponse {
  const trimmed = input.text.trim()
  if (!trimmed) {
    throw Object.assign(new Error('Feedback text cannot be blank.'), { status: 422, code: 'validation_error' })
  }
  if (trimmed.toLowerCase().includes('#error')) {
    throw Object.assign(new Error('Mock classifier error triggered by "#error".'), { status: 500, code: 'mock_error' })
  }
  if (input.rating !== null && input.rating !== undefined && (!Number.isInteger(input.rating) || input.rating < 1 || input.rating > 5)) {
    throw Object.assign(new Error('Rating must be an integer between 1 and 5.'), { status: 422, code: 'validation_error' })
  }

  const store = input.store_id ? findMockStore(input.store_id) : undefined
  if (input.store_id && !store) {
    throw Object.assign(new Error(`Unknown store_id: ${input.store_id}`), { status: 422, code: 'invalid_store_id' })
  }

  if (user?.role === 'regional_manager') {
    if (!store) {
      throw Object.assign(
        new Error('Regional managers must select a store in their assigned region. Unresolved records are administrator-only.'),
        { status: 403, code: 'region_access_denied' },
      )
    }
    if (store.region !== user.assigned_region) {
      throw Object.assign(
        new Error(`Access denied for region "${store.region}". Assigned region is "${user.assigned_region}".`),
        { status: 403, code: 'region_access_denied' },
      )
    }
  }

  const lower = trimmed.toLowerCase()
  const rule = RULES.find((candidate) => candidate.keywords.some((kw) => lower.includes(kw)))
  const feedback_id = `${persisted ? 'FB-LIVE' : 'PREVIEW'}-${Math.random().toString(36).slice(2, 8).toUpperCase()}`
  const created_at = input.created_at ?? new Date().toISOString()

  const common = {
    feedback_id,
    store_id_original: input.store_id ?? null,
    store_id_resolved: store?.store_id ?? null,
    store_id_provenance: store ? ('provided' as const) : ('no_locality_match' as const),
    text: trimmed,
    channel: input.channel ?? 'in_app',
    rating: input.rating ?? null,
    created_at,
    created_by: persisted ? (user?.user_id ?? 'mock-user') : null,
    region: store?.region ?? UNRESOLVED_REGION,
    week_start: created_at.slice(0, 10),
    provenance: 'live_unscored' as const,
    confidence: {
      issue_type: { type: 'decision_margin_gap', value: rule ? 0.72 : 0.34, calibrated: false as const },
      severity: { type: 'decision_margin_gap_not_probability', value: rule ? 0.64 : 0.41, calibrated: false as const },
      actionability: { type: 'decision_score_not_probability', value: rule ? 0.88 : -0.45, calibrated: false as const },
    },
  }

  const predicted = rule
    ? (() => {
        const cat = findMockCategory(rule.code)
        return {
          issue_type_id: rule.code,
          issue_type: cat?.issue_type ?? rule.code,
          severity: rule.severity,
          actionable: true,
          owner_function: (cat?.owner_function ?? 'Store Ops') as OwnerFunction,
          escalation_level: rule.escalation,
          priority_rank: rule.rank,
          operational_task_created: true,
          recommended_action: rule.action,
          suggested_response_target: rule.target,
        }
      })()
    : {
        issue_type_id: 'NI01',
        issue_type: 'Non-issue (general praise / neutral)',
        severity: 'low' as Severity,
        actionable: false,
        owner_function: 'None (not actionable)' as OwnerFunction,
        escalation_level: 'no_action' as EscalationLevel,
        priority_rank: 0,
        operational_task_created: false,
        recommended_action: null,
        suggested_response_target: 'No operational action required.',
      }

  if (!persisted) {
    return { ...common, ...predicted, persisted: false, preview_only: true }
  }
  return { ...common, ...predicted, persisted: true }
}

export function mockPreviewFeedback(input: FeedbackCreateRequest, user: AuthUser | null): FeedbackPreviewResponse {
  return buildPrediction(input, user, false) as FeedbackPreviewResponse
}

export function mockCreateFeedback(
  input: FeedbackCreateRequest,
  user: AuthUser | null,
  idempotencyKey?: string,
): FeedbackResponse {
  const fingerprint = JSON.stringify({
    text: input.text.trim(),
    channel: input.channel ?? 'in_app',
    rating: input.rating ?? null,
    store_id: input.store_id ?? null,
  })
  if (idempotencyKey) {
    const existing = idempotencyCache.get(idempotencyKey)
    if (existing) {
      if (existing.fingerprint !== fingerprint) {
        throw Object.assign(new Error('Idempotency-Key was already used with a different request payload.'), {
          status: 409,
          code: 'idempotency_conflict',
        })
      }
      return existing.response
    }
  }
  const response = buildPrediction(input, user, true) as FeedbackResponse
  if (idempotencyKey) {
    idempotencyCache.set(idempotencyKey, { fingerprint, response })
  }
  return response
}

function parseCsvLine(line: string): string[] {
  const cells: string[] = []
  let current = ''
  let inQuotes = false
  for (let i = 0; i < line.length; i += 1) {
    const char = line[i]
    if (char === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"'
        i += 1
      } else {
        inQuotes = !inQuotes
      }
    } else if (char === ',' && !inQuotes) {
      cells.push(current)
      current = ''
    } else {
      current += char
    }
  }
  cells.push(current)
  return cells
}

export function mockUploadCsv(
  file: File,
  text: string,
  user: AuthUser | null,
  idempotencyKey?: string,
): FeedbackUploadResponse {
  if (file.size > MAX_CSV_BYTES) {
    throw Object.assign(new Error('File exceeds the 1 MiB (1,048,576 byte) CSV upload limit.'), {
      status: 413,
      code: 'payload_too_large',
    })
  }
  const lines = text.split(/\r?\n/).filter((line) => line.trim().length > 0)
  if (lines.length < 2) {
    throw Object.assign(
      new Error(`"${file.name}" has no data rows. Expected a header row containing "text" followed by up to ${MAX_CSV_ROWS} rows.`),
      { status: 422, code: 'validation_error' },
    )
  }
  const dataLines = lines.slice(1)
  if (dataLines.length > MAX_CSV_ROWS) {
    throw Object.assign(
      new Error(`CSV contains ${dataLines.length} rows, exceeding the maximum of ${MAX_CSV_ROWS} rows.`),
      { status: 413, code: 'too_many_rows' },
    )
  }

  const header = parseCsvLine(lines[0]).map((col) => col.trim().toLowerCase())
  if (!header.includes('text')) {
    throw Object.assign(new Error('Missing required column: text.'), {
      status: 422,
      code: 'validation_error',
    })
  }
  const unknownColumns = header.filter((col) => !CSV_ALLOWED_COLUMNS.includes(col as (typeof CSV_ALLOWED_COLUMNS)[number]))
  if (unknownColumns.length > 0) {
    throw Object.assign(
      new Error(`Unknown column(s) rejected: ${unknownColumns.join(', ')}. Allowed columns: ${CSV_ALLOWED_COLUMNS.join(', ')}.`),
      { status: 422, code: 'unknown_columns' },
    )
  }

  const idx = (name: string) => header.indexOf(name)
  const items: FeedbackResponse[] = []
  const errors: FeedbackUploadError[] = []

  dataLines.forEach((line, index) => {
    const rowNumber = index + 2
    const cells = parseCsvLine(line)
    const rowText = (cells[idx('text')] ?? '').trim()
    const rowChannel = idx('channel') >= 0 ? (cells[idx('channel')] ?? '').trim() || undefined : undefined
    const rawRating = idx('rating') >= 0 ? (cells[idx('rating')] ?? '').trim() : ''
    const rowStore = idx('store_id') >= 0 ? (cells[idx('store_id')] ?? '').trim() || null : null
    const rowDate = idx('created_at') >= 0 ? (cells[idx('created_at')] ?? '').trim() || null : null

    if (!rowText) {
      errors.push({ row: rowNumber, message: 'Feedback text cannot be blank.', code: 'validation_error' })
      return
    }

    let rating: number | null = null
    if (rawRating) {
      const parsed = Number(rawRating)
      if (!Number.isInteger(parsed) || parsed < 1 || parsed > 5) {
        errors.push({ row: rowNumber, message: 'rating must be an integer between 1 and 5.', code: 'validation_error' })
        return
      }
      rating = parsed
    }

    try {
      const rowKey = idempotencyKey ? `${idempotencyKey}:row:${rowNumber}` : undefined
      const created = mockCreateFeedback(
        { text: rowText, channel: rowChannel, rating, store_id: rowStore, created_at: rowDate },
        user,
        rowKey,
      )
      items.push(created)
    } catch (error) {
      const err = error as Error & { code?: string }
      errors.push({ row: rowNumber, message: err.message, code: err.code })
    }
  })

  return {
    accepted: items.length,
    rejected: errors.length,
    items,
    errors,
  }
}
