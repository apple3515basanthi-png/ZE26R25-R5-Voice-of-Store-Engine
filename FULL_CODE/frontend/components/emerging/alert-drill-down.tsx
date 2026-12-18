'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { ClipboardCheck, Quote } from 'lucide-react'
import { Skeleton } from '@/components/ui/skeleton'
import {
  CodeTag,
  DefinitionItem,
  EmptyState,
  Panel,
  SeverityBadge,
  Tag,
} from '@/components/dashboard/primitives'
import { getFeedbackById } from '@/lib/api/services'
import type { EmergingIssueItem } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtChannel, fmtEscalation, fmtStoreProvenance, fmtTimestamp } from '@/lib/format'
import { cn } from '@/lib/utils'
import { TrajectoryChart } from './emerging-charts'

export function AlertDrillDown({ alert }: { alert: EmergingIssueItem }) {
  const { user } = useAuth()
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(
    alert.evidence_feedback_ids[0] ?? null,
  )

  const activeEvidenceId =
    selectedEvidenceId && alert.evidence_feedback_ids.includes(selectedEvidenceId)
      ? selectedEvidenceId
      : (alert.evidence_feedback_ids[0] ?? null)

  const evidenceQuery = useSWR(
    activeEvidenceId ? ['feedback-detail', user?.user_id, activeEvidenceId] : null,
    () => (activeEvidenceId ? getFeedbackById(activeEvidenceId, user) : Promise.resolve(null)),
  )

  return (
    <Panel
      title="Alert drill-down & supporting evidence"
      description={`${alert.as_of_week_start} · ${alert.store_id}${alert.store_name ? ` (${alert.store_name})` : ''} · ${alert.issue_type_id}${alert.issue_type ? ` — ${alert.issue_type}` : ''}`}
      bodyClassName="flex flex-col gap-5"
    >
      <dl className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <DefinitionItem
          label="Store & region"
          value={alert.store_id}
          sub={`${alert.store_name ?? 'Store master lookup'}${alert.region ? ` (${alert.region})` : ''}`}
        />
        <DefinitionItem
          label="Severity & escalation"
          value={<SeverityBadge severity={alert.effective_severity} />}
          sub={fmtEscalation(alert.escalation_level)}
        />
        <DefinitionItem
          label="Counts & rate"
          value={<span className="tabular">{alert.current_issue_count} issues ({alert.actionable_count} actionable)</span>}
          sub={`Complaint rate: ${(alert.current_complaint_rate * 100).toFixed(2)}%`}
        />
        <DefinitionItem
          label="Heuristic score"
          value={<span className="tabular">{alert.confidence.toFixed(3)}</span>}
          sub={`${alert.confidence_type ?? 'heuristic_not_probability'} — NOT probability`}
        />
      </dl>

      {alert.recommended_action ? (
        <div className="flex flex-col gap-2 rounded-md border border-primary/20 bg-secondary px-4 py-3">
          <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-secondary-foreground">
            <ClipboardCheck aria-hidden="true" className="size-3.5" />
            Recommended operational action
          </p>
          <p className="text-sm leading-relaxed text-foreground">{alert.recommended_action}</p>
          {alert.suggested_response_target ? (
            <p className="text-xs leading-relaxed text-muted-foreground">{alert.suggested_response_target}</p>
          ) : null}
        </div>
      ) : null}

      {alert.trajectory && alert.trajectory.length > 0 ? (
        <div className="flex flex-col gap-2">
          <p className="text-xs font-medium text-muted-foreground">
            Historical trajectory — {alert.store_id} / {alert.issue_type_id}
          </p>
          <TrajectoryChart data={alert.trajectory} />
        </div>
      ) : null}

      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-medium text-muted-foreground">
            Validated evidence IDs ({alert.evidence_feedback_ids.length})
          </p>
          {alert.evidence_feedback_ids.map((id) => (
            <button
              key={id}
              type="button"
              onClick={() => setSelectedEvidenceId(id)}
              className={cn(
                'rounded border px-2 py-0.5 font-mono text-xs transition-colors',
                id === activeEvidenceId
                  ? 'border-primary bg-secondary font-medium text-secondary-foreground'
                  : 'border-border bg-card text-foreground/80 hover:bg-muted',
              )}
            >
              {id}
            </button>
          ))}
        </div>

        {alert.evidence_feedback_ids.length === 0 ? (
          <EmptyState
            title="No inline evidence IDs"
            description="Evidence feedback IDs are returned only when at least two distinct eligible records validate this alert against the published prediction set."
          />
        ) : evidenceQuery.isLoading ? (
          <Skeleton className="h-24 w-full" />
        ) : evidenceQuery.error ? (
          <p className="rounded-md border border-sev-critical/25 bg-sev-critical-soft px-3 py-2 text-xs text-foreground">
            Could not load evidence record <code className="font-mono">{activeEvidenceId}</code>: {evidenceQuery.error.message}
          </p>
        ) : evidenceQuery.data ? (
          <div className="flex flex-col gap-2 rounded-md border border-border px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span className="font-mono font-medium text-foreground">{evidenceQuery.data.feedback_id}</span>
              <span className="tabular font-mono">{fmtTimestamp(evidenceQuery.data.created_at)}</span>
              <Tag>{fmtChannel(evidenceQuery.data.channel)}</Tag>
              <CodeTag>{evidenceQuery.data.issue_type_id}</CodeTag>
              <SeverityBadge severity={evidenceQuery.data.severity} />
              <span>{evidenceQuery.data.actionable ? 'Actionable' : 'Not actionable'}</span>
              <span className="ml-auto">{fmtStoreProvenance(evidenceQuery.data.store_id_provenance)}</span>
            </div>
            <blockquote className="flex gap-2 text-sm leading-relaxed text-foreground">
              <Quote aria-hidden="true" className="mt-1 size-3.5 shrink-0 text-muted-foreground" />
              <span className="text-pretty">{evidenceQuery.data.text}</span>
            </blockquote>
          </div>
        ) : (
          <EmptyState
            title="Evidence record not found"
            description={`GET /v1/feedback/${activeEvidenceId} returned 404 (not in accessible scope).`}
          />
        )}
      </div>
    </Panel>
  )
}
