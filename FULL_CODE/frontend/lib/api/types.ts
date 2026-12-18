/**
 * Authoritative typed contract between the Voice-of-Store Next.js frontend
 * and the Python FastAPI backend (frontend-api-contract.md, Steps 15.2–15.7).
 *
 * Conventions:
 * - JSON field names are snake_case, matching FastAPI / Pydantic directly.
 * - Live feedback is marked `live_unscored` and never mutates historical
 *   datasets, emerging alert flags, regional briefs, or evaluation snapshots.
 * - Confidence values are uncalibrated model diagnostics / heuristic scores,
 *   never calibrated probabilities.
 */

export const ALL = 'all'
export const UNRESOLVED_REGION = 'Unresolved / Chain-Wide'

export const STANDARD_CHANNELS = [
  'online_review',
  'in_app',
  'staff_shift_note',
  'call_centre_ticket',
] as const

export type StandardChannel = (typeof STANDARD_CHANNELS)[number]
/** Channel is intentionally open because preprocessing accepts unseen channel values. */
export type Channel = StandardChannel | (string & {})

export type Severity = 'low' | 'medium' | 'high' | 'critical'

export type OwnerFunction =
  | 'Store Ops'
  | 'HR'
  | 'Supply Chain'
  | 'Merchandising'
  | 'Digital'
  | 'None (not actionable)'

export type EscalationLevel =
  | 'no_action'
  | 'monitor_only'
  | 'watch_only_safety_review'
  | 'L1_routine_weekly_action'
  | 'L2_priority_queue'
  | 'L3_urgent_functional_escalation'
  | 'L4_immediate_incident_command'

export type StoreIdProvenance =
  | 'provided'
  | 'exact_locality_name'
  | 'ambiguous_exact_locality'
  | 'inferred_exact_locality' // retained for mock fixtures from the supplied frontend
  | 'no_locality_match'
  | 'no_store_master'
  | (string & {})

export type StoreRoutingStatus =
  | 'store_routed'
  | 'regional_triage'
  | 'unresolved'
  | (string & {})

export type DataSource = 'historical' | 'live' | 'all'
export type Role = 'administrator' | 'regional_manager'
export type FieldQuality = 'approximate' | 'illustrative' | 'partial'

export const MAX_CSV_BYTES = 1024 * 1024 // 1 MiB
export const MAX_CSV_ROWS = 500
export const CSV_REQUIRED_COLUMNS = ['text'] as const
export const CSV_OPTIONAL_COLUMNS = ['channel', 'rating', 'store_id', 'created_at'] as const
export const CSV_ALLOWED_COLUMNS = [...CSV_REQUIRED_COLUMNS, ...CSV_OPTIONAL_COLUMNS] as const

/* ------------------------------ Errors & pagination ------------------------------ */

export interface ApiValidationDetail {
  loc?: Array<string | number>
  msg: string
  type?: string
}

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details?: ApiValidationDetail[] | Record<string, unknown> | string | null
    request_id?: string | null
  }
}

export interface PageResponse<T> {
  items: T[]
  limit: number
  offset: number
  total: number
  next_offset: number | null
}

/* ------------------------------ Health ------------------------------ */

export interface HealthLiveResponse {
  status: string
  service: string
}

export interface HealthReadyResponse {
  status: string
  model_engine: string
  auto_rebuild_enabled: boolean
}

/* ------------------------------ Authentication ------------------------------ */

export interface AuthUser {
  user_id: string
  name: string
  email: string
  role: Role
  assigned_region: string | null
}

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginResponse {
  user: AuthUser
  authenticated: boolean
  session_expires_at: string
  csrf_token: string
}

export interface LogoutResponse {
  logged_out: boolean
}

export interface MeResponse extends AuthUser {
  authenticated: boolean
  csrf_token: string | null
}

/* ------------------------------ Filters & Stores ------------------------------ */

export interface ScopeFilters {
  region: string
  week_start: string
  store_id: string
  severity: string
  channel: string
}

export interface DashboardQuery {
  region?: string
  week_start?: string
  store_id?: string
  severity?: string
  channel?: string
  source?: DataSource
}

export interface StoreItem {
  store_id: string
  store_name: string | null
  city: string | null
  state: string | null
  region: string
  format: string | null
}

export interface StoreListResponse {
  items: StoreItem[]
  total: number
}

export interface IssueCategory {
  issue_type_id: string
  issue_type: string
  owner_function: OwnerFunction | null
}

/* ------------------------------ Feedback ------------------------------ */

export interface ConfidenceDiagnostic {
  type: string
  value: number
  calibrated: false
}

export interface FeedbackConfidence {
  issue_type: ConfidenceDiagnostic
  severity: ConfidenceDiagnostic
  actionability: ConfidenceDiagnostic
}

export interface FeedbackCreateRequest {
  text: string
  channel?: string | null
  rating?: number | null
  store_id?: string | null
  created_at?: string | null
}

export interface FeedbackBase {
  feedback_id: string
  issue_type_id: string
  issue_type: string
  severity: Severity
  actionable: boolean
  owner_function: OwnerFunction
  store_id_original: string | null
  store_id_resolved: string | null
  store_id_provenance: StoreIdProvenance
  escalation_level: EscalationLevel
  priority_rank: number
  operational_task_created: boolean
  recommended_action: string | null
  suggested_response_target: string | null
  confidence: FeedbackConfidence | null
  text: string
  channel: Channel | null
  rating: number | null
  created_at: string
  created_by: string | null
  persisted: boolean
  /** Optional metadata returned by list/combined endpoints when available. */
  region?: string | null
  week_start?: string | null
  provenance?: 'live_unscored' | 'historical_causal' | (string & {})
  source?: 'historical' | 'live'
}

export interface FeedbackPreviewResponse extends FeedbackBase {
  persisted: false
  preview_only: true
  confidence: FeedbackConfidence
}

export interface FeedbackResponse extends FeedbackBase {
  persisted: boolean
}

export type FeedbackPage = PageResponse<FeedbackResponse>

export interface FeedbackListQuery extends DashboardQuery {
  actionable?: boolean | 'all'
  search?: string
  limit?: number
  offset?: number
}

export interface FeedbackUploadError {
  row: number
  message: string
  code?: string
}

export interface FeedbackUploadResponse {
  accepted: number
  rejected: number
  items: FeedbackResponse[]
  errors: FeedbackUploadError[]
}

/* ------------------------------ Executive Overview ------------------------------ */

export interface OverviewWeeklyPoint {
  week_start: string
  label?: string
  total_feedback: number
  operational_issues: number
}

export interface OverviewSeverityPoint {
  severity: Severity
  count: number
}

export interface OverviewRegionalPoint {
  region: string
  all_issues: number
  high_critical: number
}

export interface OverviewCategoryPoint {
  issue_type_id: string
  issue_type: string
  count: number
}

export interface OverviewDepartmentPoint {
  owner_function: OwnerFunction | string
  assigned: number
  actionable: number
}

export interface OverviewAlertSummaryPoint {
  owner_function: OwnerFunction | string
  critical: number
  high: number
  medium: number
  low: number
}

export interface OverviewResponse {
  filters: {
    region: string
    week_start: string
    store_id: string
    severity: string
    channel?: string
    source?: DataSource
  }
  total_feedback: number
  operational_issues: number
  actionable_feedback: number
  high_critical_feedback: number
  emerging_alerts: number
  affected_stores: number
  unresolved_feedback: number
  resolved_feedback?: number
  non_issue_feedback?: number
  historical_feedback_count?: number
  live_feedback_count?: number
  weekly_trends?: Array<Record<string, unknown>>
  issue_distribution?: Array<Record<string, unknown>>
  regional_comparison?: Array<Record<string, unknown>>
  source?: DataSource
  source_provenance?: Record<string, string>
  evaluation_scope: string
  evaluation_metrics: Record<string, number | string | null> | null
  /** Optional chart-ready series returned when provided by the live API or mock layer. */
  weekly_trend?: OverviewWeeklyPoint[]
  severity_distribution?: OverviewSeverityPoint[]
  regional_issues?: OverviewRegionalPoint[]
  top_categories?: OverviewCategoryPoint[]
  department_distribution?: OverviewDepartmentPoint[]
  alert_summary?: OverviewAlertSummaryPoint[]
  recent_alerts?: EmergingIssueItem[]
  source_counts?: { historical: number; live: number }
  /** Present only in mock mode to disclose PDF-transcribed data quality. */
  field_quality?: Record<string, FieldQuality>
  data_source?: 'mock' | 'api'
}

/* ------------------------------ Emerging Issues ------------------------------ */

export interface EmergingIssueItem {
  as_of_week_start: string
  store_id: string
  issue_type_id: string
  confidence: number
  confidence_type?: 'heuristic_not_probability' | string
  evidence_feedback_ids: string[]
  current_issue_count: number
  current_complaint_rate: number
  effective_severity: Severity
  actionable_count: number
  /** Optional enriched display fields. */
  store_name?: string | null
  region?: string | null
  issue_type?: string | null
  owner_function?: OwnerFunction | null
  escalation_level?: EscalationLevel | null
  recommended_action?: string | null
  suggested_response_target?: string | null
  trajectory?: { week_start: string; count: number }[]
}

export interface EmergingIssuesPage extends PageResponse<EmergingIssueItem> {
  source?: DataSource
  budget?: { week_start: string; candidates: number; selected: number }[]
  alert_cap_per_week?: number
  cap_compliance_note?: string
  field_quality?: Record<string, FieldQuality>
  data_source?: 'mock' | 'api'
}

/* ------------------------------ Owner Routing ------------------------------ */

export interface OwnerRoutingItem {
  feedback_id: string
  issue_type_id: string
  owner_function: OwnerFunction
  /** Present in the mock view model; live OpenAPI exposes `disposition`. */
  store_routing_status?: StoreRoutingStatus
  disposition?: string
  escalation_level: EscalationLevel
  priority_rank: number
  operational_task_created: boolean
  recommended_action: string | null
  suggested_response_target: string | null
  /** Optional enriched fields when provided. */
  issue_type?: string | null
  store_id?: string | null
  store_id_resolved?: string | null
  region?: string | null
  week_start?: string | null
  severity?: Severity | null
  actionable?: boolean | null
  source?: 'historical' | 'live' | string
}

export interface DepartmentDistributionRow {
  owner_function: string
  actionable?: number
  watch_only?: number
  monitor_only?: number
  non_issue?: number
  count?: number
  total?: number
}

export interface PriorityDistributionRow {
  priority_rank?: number
  escalation_level?: string
  label?: string
  count: number
}

export interface OwnerRoutingResponse extends PageResponse<OwnerRoutingItem> {
  total_records: number
  actionable_tasks: number
  watch_only_records: number
  monitor_records: number
  suppressed_nonissues: number
  department_distribution: DepartmentDistributionRow[]
  priority_distribution: PriorityDistributionRow[]
  source: DataSource
  source_counts: { historical: number; live: number }
  field_quality?: Record<string, FieldQuality>
  data_source?: 'mock' | 'api'
}

/* ------------------------------ Regional Weekly Briefs ------------------------------ */

export interface BriefQuote {
  feedback_id: string
  store_id: string
  store_name?: string
  channel: Channel
  severity: Severity
  text: string
}

export interface BriefIssue {
  rank: number
  issue_type_id: string
  issue_type: string
  severity: Severity
  owner_function: OwnerFunction
  escalation_level: EscalationLevel
  unique_volume: number
  raw_volume: number
  trend_delta: number | null
  trend_pct: number | null
  trend_label?: string
  actionable: number
  actionable_total: number
  affected_stores_count: number
  stores: { store_id: string; store_name: string }[]
  evidence_feedback_ids?: string[]
  emerging_alert_count?: number
  emerging_alert_stores?: string[]
  recommended_action: string
  suggested_response_target: string
  causal_emerging_alert: boolean
  quotes: BriefQuote[]
}

export interface WeeklyBriefItem {
  brief_id: string
  region: string
  week_start: string
  is_quiet_week: boolean
  summary: string
  preview_url: string
  download_url: string
  /** Optional structured detail fields (provided in mock mode). */
  week_end?: string
  week_number?: number
  stats?: {
    unique_feedback: number
    raw_feedback: number
    stores: number
    operational_issues: number
    wow_delta: number | null
    wow_pct: number | null
    wow_label?: string
    actionable_items: number
    categories: number
    high_critical: number
    causal_emerging_alerts: number
    unresolved_chain_records: number
    precision_note: string
  }
  top_issues?: BriefIssue[]
}

/** Raw generated-brief wire shape; normalized before it reaches the page components. */
export interface WeeklyBriefApiItem {
  brief_id: string | null
  region: string
  week_start: string
  is_quiet_week: boolean
  summary: string | Record<string, any>
  stores_in_region?: number
  unresolved_store_context?: Record<string, any>
  preview_url: string | null
  download_url: string | null
  week_end?: string | null
  week_index?: number | null
  precision_statement?: string | Record<string, unknown> | null
  top_issues?: Record<string, any>[]
}

export interface WeeklyBriefsPage extends PageResponse<WeeklyBriefItem> {
  data_source?: 'mock' | 'api'
}

/* ------------------------------ Model Performance ------------------------------ */

export interface ModelPerformanceResponse {
  provenance: string
  freshly_computed: boolean
  snapshot_matches_current_submission: boolean | null
  temporal_oof: EvaluationMetricGroup | null
  baseline_comparison: BaselineComparisonMetric[]
  full_public_in_sample: EvaluationMetricGroup | null
  official_public_causal: EvaluationMetricGroup | null
  public_incident_detection: PublicIncidentMetrics
  limitations: Array<{ title?: string; body?: string } | string>
  hidden_test: string
  data_source?: 'mock' | 'api'
}

export interface EvaluationMetricGroup extends Record<string, unknown> {
  scope?: string
  combined_classification_score?: number
  combined_classification?: number
  classification_score?: number
  classification?: number
  primary_score?: number
  primary?: number
  lead_score?: number
  lead?: number
}

export interface BaselineComparisonMetric extends Record<string, unknown> {
  metric_id?: string
  metric_name?: string
  evaluation_scope?: string
  baseline_value?: number
  final_value?: number
  metric?: string
  scope?: string
  baseline?: number
  final?: number
}

export interface PublicIncidentMetrics extends Record<string, unknown> {
  public_incident_id?: string
  public_incident_first_matching_flag?: string
  public_incident_lead_weeks?: number
  public_lead_score?: number
  first_valid_flag?: string
  lead_weeks?: number
  lead_score?: number
}
