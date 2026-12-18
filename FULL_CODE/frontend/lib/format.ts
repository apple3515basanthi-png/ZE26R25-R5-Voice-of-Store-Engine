import type { Channel, EscalationLevel, Severity, StoreIdProvenance, StoreRoutingStatus } from '@/lib/api/types'

const integer = new Intl.NumberFormat('en-US')

export const fmtInt = (value: number) => integer.format(value)
export const fmtPct = (value: number, digits = 1) => `${value.toFixed(digits)}%`
export const fmtScore = (value: number, digits = 4) => value.toFixed(digits)

export const CHANNEL_LABELS: Record<string, string> = {
  online_review: 'Online review',
  in_app: 'In-app',
  call_centre_ticket: 'Call-centre ticket',
  staff_shift_note: 'Staff shift note',
}

export function fmtChannel(channel: Channel | null | undefined): string {
  if (!channel) return '—'
  return CHANNEL_LABELS[channel] ?? channel.replace(/_/g, ' ')
}

export const SEVERITY_LABELS: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
}

export const ESCALATION_LABELS: Record<EscalationLevel, string> = {
  no_action: 'No action',
  monitor_only: 'Monitor only',
  watch_only_safety_review: 'Watch-only safety review',
  L1_routine_weekly_action: 'L1 — Routine weekly action',
  L2_priority_queue: 'L2 — Priority queue',
  L3_urgent_functional_escalation: 'L3 — Urgent functional escalation',
  L4_immediate_incident_command: 'L4 — Immediate incident command',
}

export function fmtEscalation(level: EscalationLevel | string | null | undefined): string {
  if (!level) return '—'
  return ESCALATION_LABELS[level as EscalationLevel] ?? level.replace(/_/g, ' ')
}

export const PROVENANCE_LABELS: Record<string, string> = {
  provided: 'Provided Store ID',
  exact_locality_name: 'Inferred (Exact Locality)',
  inferred_exact_locality: 'Inferred (Exact Locality)',
  ambiguous_exact_locality: 'Ambiguous Locality Match',
  no_locality_match: 'Unresolved (No Locality Match)',
  no_store_master: 'Unresolved (No Store Master)',
}

export function fmtStoreProvenance(provenance: StoreIdProvenance | string | null | undefined): string {
  if (!provenance) return '—'
  return PROVENANCE_LABELS[provenance] ?? provenance.replace(/_/g, ' ')
}

export const ROUTING_STATUS_LABELS: Record<string, string> = {
  store_routed: 'Store routed',
  regional_triage: 'Regional triage',
  unresolved: 'Unresolved',
}

export function fmtRoutingStatus(status: StoreRoutingStatus | string | null | undefined): string {
  if (!status) return '—'
  return ROUTING_STATUS_LABELS[status] ?? status.replace(/_/g, ' ')
}

export function fmtTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').replace(/Z$/, ' UTC')
}

export function fmtBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}
