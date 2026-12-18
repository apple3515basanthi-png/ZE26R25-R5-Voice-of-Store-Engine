/**
 * Central API service layer aligned with frontend-api-contract.md (Steps 15.2–15.7).
 * UI components call only these functions.
 * - Live mode: hits http://localhost:8000 with credentials: "include" and in-memory X-CSRF-Token.
 * - Mock mode: serves typed mock data from lib/mock/* (NEXT_PUBLIC_USE_MOCK_DATA !== "false").
 */
import {
  apiConfig,
  ApiError,
  clearCsrfToken,
  http,
  mockDelay,
  resolveBackendUrl,
  setCsrfToken,
} from './client'
import type {
  AuthUser,
  DashboardQuery,
  EmergingIssuesPage,
  FeedbackCreateRequest,
  FeedbackListQuery,
  FeedbackPage,
  FeedbackPreviewResponse,
  FeedbackResponse,
  FeedbackUploadResponse,
  HealthLiveResponse,
  HealthReadyResponse,
  LoginRequest,
  LoginResponse,
  LogoutResponse,
  MeResponse,
  ModelPerformanceResponse,
  OverviewResponse,
  OwnerRoutingResponse,
  StoreListResponse,
  WeeklyBriefsPage,
  WeeklyBriefApiItem,
} from './types'
import { UNRESOLVED_REGION } from './types'
import { normalizeWeeklyBrief } from './brief-normalization'
import { normalizeModelPerformance } from './performance-normalization'
import { MOCK_ALERT_BUDGET, MOCK_ALERT_CAP_NOTE, MOCK_EMERGING_ITEMS } from '@/lib/mock/alerts'
import { MOCK_WEEKLY_BRIEFS } from '@/lib/mock/briefs'
import { mockCreateFeedback, mockPreviewFeedback, mockUploadCsv } from '@/lib/mock/classify'
import {
  MOCK_HISTORICAL_RECORDS,
  MOCK_LIVE_RECORDS,
  MOCK_ROUTING_AGGREGATE,
  recordToRoutingItem,
} from '@/lib/mock/feedback'
import { MOCK_OVERVIEW } from '@/lib/mock/overview'
import { MOCK_PERFORMANCE } from '@/lib/mock/performance'
import { MOCK_STORES } from '@/lib/mock/reference'

function clampLimit(limit?: number): number {
  if (!limit || !Number.isFinite(limit)) return 50
  return Math.max(1, Math.min(100, Math.floor(limit)))
}

function paginate<T>(items: T[], limit?: number, offset?: number) {
  const safeLimit = clampLimit(limit)
  const safeOffset = Math.max(0, Math.floor(offset ?? 0))
  const slice = items.slice(safeOffset, safeOffset + safeLimit)
  const next_offset = safeOffset + slice.length < items.length ? safeOffset + slice.length : null
  return { items: slice, limit: safeLimit, offset: safeOffset, total: items.length, next_offset }
}

function enforceMockRegion(user: AuthUser | null | undefined, requestedRegion?: string): string | undefined {
  if (user?.role === 'regional_manager') {
    if (requestedRegion && requestedRegion !== 'all' && requestedRegion !== user.assigned_region) {
      throw new ApiError(
        `Access denied for region "${requestedRegion}". Assigned region is "${user.assigned_region}".`,
        403,
        { code: 'region_access_denied' },
      )
    }
    return user.assigned_region ?? undefined
  }
  return requestedRegion && requestedRegion !== 'all' ? requestedRegion : undefined
}

function getCombinedMockRecords(source: DashboardQuery['source'] = 'live'): FeedbackResponse[] {
  if (source === 'live') return [...MOCK_LIVE_RECORDS]
  if (source === 'historical') return [...MOCK_HISTORICAL_RECORDS]
  // De-duplicate by feedback_id; historical wins collisions per contract.
  const byId = new Map<string, FeedbackResponse>()
  for (const rec of MOCK_LIVE_RECORDS) byId.set(rec.feedback_id, rec)
  for (const rec of MOCK_HISTORICAL_RECORDS) byId.set(rec.feedback_id, rec)
  return Array.from(byId.values())
}

function sortNewestFirst(records: FeedbackResponse[]): FeedbackResponse[] {
  return [...records].sort((a, b) => {
    const timeCmp = b.created_at.localeCompare(a.created_at)
    if (timeCmp !== 0) return timeCmp
    return b.feedback_id.localeCompare(a.feedback_id)
  })
}

/* ------------------------------ Health ------------------------------ */

export async function getHealthLive(): Promise<HealthLiveResponse> {
  if (!apiConfig.useMock) return http.get('/health/live', undefined, { skipUnauthorizedHook: true })
  return mockDelay({ status: 'alive', service: 'zenith-rt05-api (mock)' }, 80)
}

export async function getHealthReady(): Promise<HealthReadyResponse> {
  if (!apiConfig.useMock) return http.get('/health/ready', undefined, { skipUnauthorizedHook: true })
  return mockDelay({ status: 'ready', model_engine: 'mock_placeholder', auto_rebuild_enabled: false }, 80)
}

/* ------------------------------ Auth ------------------------------ */

export const MOCK_ADMIN_USER: AuthUser = {
  user_id: 'mock-admin-001',
  name: 'Mock Administrator',
  email: 'admin@example.local',
  role: 'administrator',
  assigned_region: null,
}

export const MOCK_MANAGER_USER: AuthUser = {
  user_id: 'mock-mgr-east-001',
  name: 'Mock East Manager',
  email: 'east-manager@example.local',
  role: 'regional_manager',
  assigned_region: 'East',
}

export async function login(input: LoginRequest, mockRole?: 'administrator' | 'regional_manager'): Promise<LoginResponse> {
  if (!apiConfig.useMock) {
    const response = await http.post<LoginResponse>('/v1/auth/login', input, {
      skipCsrf: true,
      skipUnauthorizedHook: true,
    })
    setCsrfToken(response.csrf_token)
    return response
  }

  await mockDelay(null, 350)
  if (input.password === 'wrong-password') {
    throw new ApiError('Invalid username or password.', 401, { code: 'invalid_credentials' })
  }
  const role =
    mockRole ??
    (input.username.toLowerCase().includes('manager') || input.username.toLowerCase().includes('east')
      ? 'regional_manager'
      : 'administrator')
  const baseUser = role === 'regional_manager' ? MOCK_MANAGER_USER : MOCK_ADMIN_USER
  const user: AuthUser = { ...baseUser, email: input.username.trim() }
  const csrf = 'mock-csrf-token'
  setCsrfToken(csrf)
  return {
    user,
    authenticated: true,
    session_expires_at: new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString(),
    csrf_token: csrf,
  }
}

export async function logout(): Promise<LogoutResponse> {
  try {
    if (!apiConfig.useMock) {
      return await http.post<LogoutResponse>('/v1/auth/logout', {}, { skipUnauthorizedHook: true })
    }
    await mockDelay(null, 150)
    return { logged_out: true }
  } finally {
    clearCsrfToken()
  }
}

export async function getCurrentUser(): Promise<MeResponse> {
  if (!apiConfig.useMock) {
    const me = await http.get<MeResponse>('/v1/auth/me', undefined, { skipUnauthorizedHook: true })
    setCsrfToken(me.csrf_token)
    return me
  }
  return mockDelay({ ...MOCK_ADMIN_USER, authenticated: true, csrf_token: 'mock-csrf-token' }, 80)
}

/* ------------------------------ Stores ------------------------------ */

export async function getStores(region?: string, mockUser?: AuthUser | null): Promise<StoreListResponse> {
  if (!apiConfig.useMock) return http.get('/v1/stores', { region })
  const effectiveRegion = enforceMockRegion(mockUser, region)
  const items = MOCK_STORES.filter((store) => !effectiveRegion || store.region === effectiveRegion)
  return mockDelay({ items, total: items.length }, 100)
}

/* ------------------------------ Overview ------------------------------ */

export async function getOverview(filters: DashboardQuery, mockUser?: AuthUser | null): Promise<OverviewResponse> {
  if (!apiConfig.useMock) {
    const api = await http.get<{
      filters: OverviewResponse['filters']
      total_feedback: number
      operational_issues: number
      actionable_feedback: number
      high_critical_feedback: number
      emerging_alerts: number
      affected_stores: number
      resolved_feedback: number
      unresolved_feedback: number
      non_issue_feedback: number
      historical_feedback_count: number
      live_feedback_count: number
      weekly_trends: Array<Record<string, unknown>>
      issue_distribution: Array<Record<string, unknown>>
      regional_comparison: Array<Record<string, unknown>>
      severity_distribution: OverviewResponse['severity_distribution']
      department_distribution: OverviewResponse['department_distribution']
      alert_summary: OverviewResponse['alert_summary']
      recent_alerts: OverviewResponse['recent_alerts']
      source: 'historical' | 'live' | 'all'
      source_provenance: Record<string, string>
      evaluation_scope: string
      evaluation_metrics: Record<string, number | string | null> | null
    }>('/v1/overview', { ...filters })
    const numberAt = (row: Record<string, unknown>, ...keys: string[]) => {
      const value = keys.map((key) => row[key]).find((item) => typeof item === 'number')
      return typeof value === 'number' ? value : undefined
    }
    const stringAt = (row: Record<string, unknown>, ...keys: string[]) => {
      const value = keys.map((key) => row[key]).find((item) => typeof item === 'string')
      return typeof value === 'string' ? value : undefined
    }
    return {
      ...api,
      source_counts: { historical: api.historical_feedback_count, live: api.live_feedback_count },
      weekly_trend: api.weekly_trends.flatMap((row) => {
        const week_start = stringAt(row, 'week_start', 'week')
        const total_feedback = numberAt(row, 'total_feedback', 'feedback_count', 'total')
        const operational_issues = numberAt(row, 'operational_issues', 'issue_count', 'operational')
        return week_start && total_feedback !== undefined && operational_issues !== undefined
          ? [{ week_start, total_feedback, operational_issues }]
          : []
      }),
      top_categories: api.issue_distribution.flatMap((row) => {
        const issue_type_id = stringAt(row, 'issue_type_id', 'code')
        const issue_type = stringAt(row, 'issue_type', 'category')
        const count = numberAt(row, 'count', 'total_feedback', 'records')
        return issue_type_id && issue_type && count !== undefined ? [{ issue_type_id, issue_type, count }] : []
      }),
      regional_issues: api.regional_comparison.flatMap((row) => {
        const region = stringAt(row, 'region')
        const all_issues = numberAt(row, 'all_issues', 'operational_issues', 'total')
        const high_critical = numberAt(row, 'high_critical', 'high_critical_feedback')
        return region && all_issues !== undefined && high_critical !== undefined
          ? [{ region, all_issues, high_critical }]
          : []
      }),
    }
  }
  const effectiveRegion = enforceMockRegion(mockUser, filters.region)
  const source = filters.source ?? 'all'
  const liveCount = MOCK_LIVE_RECORDS.filter((rec) => !effectiveRegion || rec.region === effectiveRegion).length
  const recent = MOCK_EMERGING_ITEMS.filter((item) => {
    if (effectiveRegion && item.region !== effectiveRegion) return false
    if (filters.week_start && filters.week_start !== 'all' && item.as_of_week_start !== filters.week_start) return false
    if (filters.store_id && filters.store_id !== 'all' && item.store_id !== filters.store_id) return false
    if (filters.severity && filters.severity !== 'all' && item.effective_severity !== filters.severity) return false
    return true
  })

  if (source === 'live') {
    const liveRecords = MOCK_LIVE_RECORDS.filter((rec) => {
      if (effectiveRegion && rec.region !== effectiveRegion) return false
      if (filters.store_id && filters.store_id !== 'all' && rec.store_id_resolved !== filters.store_id) return false
      if (filters.severity && filters.severity !== 'all' && rec.severity !== filters.severity) return false
      if (filters.channel && filters.channel !== 'all' && rec.channel !== filters.channel) return false
      return true
    })
    const stores = new Set(liveRecords.map((r) => r.store_id_resolved).filter(Boolean))
    return mockDelay({
      filters: {
        region: effectiveRegion ?? 'All Regions',
        week_start: filters.week_start && filters.week_start !== 'all' ? filters.week_start : 'All Weeks',
        store_id: filters.store_id && filters.store_id !== 'all' ? filters.store_id : 'All Stores',
        severity: filters.severity && filters.severity !== 'all' ? filters.severity : 'All Severities',
        channel: filters.channel && filters.channel !== 'all' ? filters.channel : 'All Channels',
        source,
      },
      total_feedback: liveRecords.length,
      operational_issues: liveRecords.filter((r) => r.issue_type_id.startsWith('IT')).length,
      actionable_feedback: liveRecords.filter((r) => r.actionable).length,
      high_critical_feedback: liveRecords.filter((r) => r.severity === 'high' || r.severity === 'critical').length,
      emerging_alerts: 0,
      affected_stores: stores.size,
      unresolved_feedback: liveRecords.filter((r) => !r.store_id_resolved).length,
      evaluation_scope: 'dashboard_counts_not_model_evaluation',
      evaluation_metrics: null,
      source_counts: { historical: 0, live: liveRecords.length },
      recent_alerts: [],
      data_source: 'mock',
    })
  }

  return mockDelay({
    ...MOCK_OVERVIEW,
    total_feedback: MOCK_OVERVIEW.total_feedback + (source === 'all' ? liveCount : 0),
    unresolved_feedback: mockUser?.role === 'regional_manager' ? 0 : MOCK_OVERVIEW.unresolved_feedback,
    filters: {
      region: effectiveRegion ?? 'All Regions',
      week_start: filters.week_start && filters.week_start !== 'all' ? filters.week_start : 'All Weeks',
      store_id: filters.store_id && filters.store_id !== 'all' ? filters.store_id : 'All Stores',
      severity: filters.severity && filters.severity !== 'all' ? filters.severity : 'All Severities',
      channel: filters.channel && filters.channel !== 'all' ? filters.channel : 'All Channels',
      source,
    },
    source_counts: { historical: MOCK_OVERVIEW.total_feedback, live: source === 'all' ? liveCount : 0 },
    recent_alerts: recent,
    data_source: 'mock',
  })
}

/* ------------------------------ Emerging Issues ------------------------------ */

export async function getEmergingIssues(
  query: DashboardQuery & { limit?: number; offset?: number },
  mockUser?: AuthUser | null,
): Promise<EmergingIssuesPage> {
  if (!apiConfig.useMock) return http.get('/v1/emerging-issues', { ...query })
  const effectiveRegion = enforceMockRegion(mockUser, query.region)
  const source = query.source ?? 'historical'

  // Per contract: live feedback does not create emerging flags.
  if (source === 'live') {
    return mockDelay({
      ...paginate([], query.limit, query.offset),
      source,
      alert_cap_per_week: 3,
      cap_compliance_note: 'Live feedback is marked live_unscored and does not create emerging alert flags.',
      data_source: 'mock',
    })
  }

  const filtered = MOCK_EMERGING_ITEMS.filter((item) => {
    if (effectiveRegion && item.region !== effectiveRegion) return false
    if (query.week_start && query.week_start !== 'all' && item.as_of_week_start !== query.week_start) return false
    if (query.store_id && query.store_id !== 'all' && item.store_id !== query.store_id) return false
    if (query.severity && query.severity !== 'all' && item.effective_severity !== query.severity) return false
    return true
  })

  return mockDelay({
    ...paginate(filtered, query.limit, query.offset),
    source,
    budget: MOCK_ALERT_BUDGET,
    alert_cap_per_week: 3,
    cap_compliance_note: MOCK_ALERT_CAP_NOTE,
    field_quality: { budget: 'illustrative', items: 'partial' },
    data_source: 'mock',
  })
}

/* ------------------------------ Feedback ------------------------------ */

export async function getFeedback(query: FeedbackListQuery, mockUser?: AuthUser | null): Promise<FeedbackPage> {
  if (!apiConfig.useMock) {
    return http.get('/v1/feedback', {
      ...query,
      actionable: query.actionable === 'all' ? undefined : query.actionable,
    })
  }

  const effectiveRegion = enforceMockRegion(mockUser, query.region)
  const source = query.source ?? 'live'
  const search = query.search?.trim().toLowerCase() ?? ''

  const filtered = sortNewestFirst(getCombinedMockRecords(source)).filter((rec) => {
    if (mockUser?.role === 'regional_manager') {
      if (!rec.store_id_resolved || rec.region === UNRESOLVED_REGION || rec.region !== mockUser.assigned_region) {
        return false
      }
    } else if (effectiveRegion && rec.region !== effectiveRegion) {
      return false
    }
    if (query.week_start && query.week_start !== 'all' && rec.week_start !== query.week_start) return false
    if (query.store_id && query.store_id !== 'all' && rec.store_id_resolved !== query.store_id) return false
    if (query.severity && query.severity !== 'all' && rec.severity !== query.severity) return false
    if (query.channel && query.channel !== 'all' && rec.channel !== query.channel) return false
    if (query.actionable === true && !rec.actionable) return false
    if (query.actionable === false && rec.actionable) return false
    if (search) {
      const hay = `${rec.feedback_id} ${rec.text} ${rec.store_id_resolved ?? ''} ${rec.issue_type_id} ${rec.issue_type}`.toLowerCase()
      if (!hay.includes(search)) return false
    }
    return true
  })

  return mockDelay(paginate(filtered, query.limit, query.offset), 180)
}

export async function getFeedbackById(feedbackId: string, mockUser?: AuthUser | null): Promise<FeedbackResponse | null> {
  if (!apiConfig.useMock) {
    try {
      return await http.get<FeedbackResponse>(`/v1/feedback/${encodeURIComponent(feedbackId)}`)
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  }

  const all = getCombinedMockRecords('all')
  const found = all.find((rec) => rec.feedback_id === feedbackId) ?? null
  if (found && mockUser?.role === 'regional_manager' && found.region !== mockUser.assigned_region) {
    throw new ApiError(`Access denied for feedback record outside ${mockUser.assigned_region}.`, 403, {
      code: 'region_access_denied',
    })
  }
  return mockDelay(found, 150)
}

/* ------------------------------ Feedback Preview / Create / Upload ------------------------------ */

export async function previewFeedback(
  input: FeedbackCreateRequest,
  mockUser?: AuthUser | null,
): Promise<FeedbackPreviewResponse> {
  if (!apiConfig.useMock) return http.post('/v1/feedback/preview', input)
  await mockDelay(null, 450)
  try {
    return mockPreviewFeedback(input, mockUser ?? null)
  } catch (error) {
    const err = error as Error & { status?: number; code?: string }
    throw new ApiError(err.message, err.status ?? 422, { code: err.code })
  }
}

export async function createFeedback(
  input: FeedbackCreateRequest,
  options: { idempotencyKey?: string; mockUser?: AuthUser | null } = {},
): Promise<FeedbackResponse> {
  if (!apiConfig.useMock) {
    return http.post('/v1/feedback', input, { idempotencyKey: options.idempotencyKey })
  }
  await mockDelay(null, 500)
  try {
    const created = mockCreateFeedback(input, options.mockUser ?? null, options.idempotencyKey)
    if (!MOCK_LIVE_RECORDS.some((item) => item.feedback_id === created.feedback_id)) {
      MOCK_LIVE_RECORDS.unshift(created)
    }
    return created
  } catch (error) {
    const err = error as Error & { status?: number; code?: string }
    throw new ApiError(err.message, err.status ?? 422, { code: err.code })
  }
}

export async function uploadFeedbackCsv(
  file: File,
  options: { idempotencyKey?: string; mockUser?: AuthUser | null } = {},
): Promise<FeedbackUploadResponse> {
  if (!apiConfig.useMock) {
    const formData = new FormData()
    formData.append('file', file)
    const response = await http.upload<Omit<FeedbackUploadResponse, 'errors'> & {
      errors: Array<{ row: number; error: string; code?: string }>
    }>('/v1/feedback/upload', formData, { idempotencyKey: options.idempotencyKey })
    return {
      ...response,
      errors: response.errors.map(({ row, error, code }) => ({ row, message: error, code })),
    }
  }
  const text = await file.text()
  await mockDelay(null, 450)
  try {
    const result = mockUploadCsv(file, text, options.mockUser ?? null, options.idempotencyKey)
    for (const item of result.items) {
      if (!MOCK_LIVE_RECORDS.some((existing) => existing.feedback_id === item.feedback_id)) {
        MOCK_LIVE_RECORDS.unshift(item)
      }
    }
    return result
  } catch (error) {
    const err = error as Error & { status?: number; code?: string }
    throw new ApiError(err.message, err.status ?? 422, { code: err.code })
  }
}

/* ------------------------------ Owner Routing ------------------------------ */

export async function getOwnerRouting(
  query: DashboardQuery & { actionable?: boolean | 'all'; search?: string; limit?: number; offset?: number },
  mockUser?: AuthUser | null,
): Promise<OwnerRoutingResponse> {
  if (!apiConfig.useMock) {
    return http.get('/v1/owner-routing', {
      ...query,
      actionable: query.actionable === 'all' ? undefined : query.actionable,
    })
  }
  const effectiveRegion = enforceMockRegion(mockUser, query.region)
  const source = query.source ?? 'all'
  const search = query.search?.trim().toLowerCase() ?? ''

  const records = sortNewestFirst(getCombinedMockRecords(source)).filter((rec) => {
    if (mockUser?.role === 'regional_manager' && rec.region !== mockUser.assigned_region) return false
    if (effectiveRegion && rec.region !== effectiveRegion) return false
    if (query.week_start && query.week_start !== 'all' && rec.week_start !== query.week_start) return false
    if (query.store_id && query.store_id !== 'all' && rec.store_id_resolved !== query.store_id) return false
    if (query.severity && query.severity !== 'all' && rec.severity !== query.severity) return false
    if (query.channel && query.channel !== 'all' && rec.channel !== query.channel) return false
    if (query.actionable === true && !rec.actionable) return false
    if (query.actionable === false && rec.actionable) return false
    if (search) {
      const hay = `${rec.feedback_id} ${rec.issue_type_id} ${rec.owner_function} ${rec.text}`.toLowerCase()
      if (!hay.includes(search)) return false
    }
    return true
  })

  const routedItems = records.map(recordToRoutingItem)
  const page = paginate(routedItems, query.limit, query.offset)

  if (source === 'live') {
    const deptMap = new Map<string, { actionable: number; watch_only: number; monitor_only: number; non_issue: number }>()
    const prioMap = new Map<number, number>()
    let actionable = 0
    let watchOnly = 0
    let monitor = 0
    let suppressed = 0

    for (const r of records) {
      const entry = deptMap.get(r.owner_function) ?? { actionable: 0, watch_only: 0, monitor_only: 0, non_issue: 0 }
      if (r.escalation_level === 'no_action') {
        entry.non_issue += 1
        suppressed += 1
      } else if (r.actionable) {
        entry.actionable += 1
        actionable += 1
      } else if (r.severity === 'high' || r.severity === 'critical') {
        entry.watch_only += 1
        watchOnly += 1
      } else {
        entry.monitor_only += 1
        monitor += 1
      }
      deptMap.set(r.owner_function, entry)
      prioMap.set(r.priority_rank, (prioMap.get(r.priority_rank) ?? 0) + 1)
    }

    return mockDelay({
      total_records: records.length,
      actionable_tasks: actionable,
      watch_only_records: watchOnly,
      monitor_records: monitor,
      suppressed_nonissues: suppressed,
      department_distribution: Array.from(deptMap.entries()).map(([owner_function, counts]) => ({
        owner_function,
        ...counts,
        total: counts.actionable + counts.watch_only + counts.monitor_only + counts.non_issue,
      })),
      priority_distribution: Array.from(prioMap.entries())
        .sort((a, b) => b[0] - a[0])
        .map(([priority_rank, count]) => ({ priority_rank, label: `P${priority_rank}`, count })),
      source,
      source_counts: { historical: 0, live: records.length },
      data_source: 'mock',
      ...page,
    })
  }

  return mockDelay({
    ...MOCK_ROUTING_AGGREGATE,
    source,
    source_counts: {
      historical: MOCK_ROUTING_AGGREGATE.total_records,
      live: source === 'all' ? MOCK_LIVE_RECORDS.length : 0,
    },
    ...page,
  })
}

/* ------------------------------ Weekly Briefs ------------------------------ */

export async function getWeeklyBriefs(
  query: { region?: string; week_start?: string; limit?: number; offset?: number },
  mockUser?: AuthUser | null,
): Promise<WeeklyBriefsPage> {
  if (!apiConfig.useMock) {
    const page = await http.get<{ items: WeeklyBriefApiItem[]; limit: number; offset: number; total: number; next_offset: number | null }>('/v1/weekly-briefs', { ...query })
    // Older running API processes omit stores_in_region from the brief response.
    // Use the authenticated store reference endpoint to recover its exact value;
    // never infer this region-wide total from the subset of stores in issue rows.
    const regionsNeedingStoreCount = [...new Set(page.items
      .filter((brief) => typeof brief.stores_in_region !== 'number')
      .map((brief) => brief.region))]
    const storeCounts = new Map(await Promise.all(regionsNeedingStoreCount.map(async (region) => {
      const stores = await getStores(region)
      return [region, stores.total] as const
    })))
    return {
      ...page,
      items: page.items.map((brief) => normalizeWeeklyBrief({
        ...brief,
        stores_in_region: brief.stores_in_region ?? storeCounts.get(brief.region),
      })),
    }
  }
  const effectiveRegion = enforceMockRegion(mockUser, query.region)
  const filtered = MOCK_WEEKLY_BRIEFS.filter((brief) => {
    if (effectiveRegion && brief.region !== effectiveRegion) return false
    if (query.week_start && query.week_start !== 'all' && brief.week_start !== query.week_start) return false
    return true
  })
  return mockDelay({ ...paginate(filtered, query.limit, query.offset), data_source: 'mock' }, 180)
}

export function getBriefAssetUrl(pathOrUrl: string): string {
  return resolveBackendUrl(pathOrUrl)
}

/* ------------------------------ Model Performance ------------------------------ */

export async function getModelPerformance(): Promise<ModelPerformanceResponse> {
  if (!apiConfig.useMock) {
    const response = await http.get<ModelPerformanceResponse>('/v1/model-performance')
    return normalizeModelPerformance(response)
  }
  return normalizeModelPerformance(await mockDelay(MOCK_PERFORMANCE, 180))
}
