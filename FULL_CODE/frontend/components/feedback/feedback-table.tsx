'use client'

import { Fragment, useState } from 'react'
import { ChevronRight } from 'lucide-react'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { CodeTag, EmptyState, SeverityBadge, Tag } from '@/components/dashboard/primitives'
import type { FeedbackResponse } from '@/lib/api/types'
import { fmtChannel, fmtEscalation, fmtStoreProvenance, fmtTimestamp } from '@/lib/format'
import { cn } from '@/lib/utils'

function provenanceStyle(provenance: string) {
  if (provenance === 'provided') return 'bg-success-soft text-success'
  if (provenance === 'exact_locality_name' || provenance === 'inferred_exact_locality') return 'bg-sev-high-soft text-sev-high'
  if (provenance === 'ambiguous_exact_locality') return 'bg-sev-medium-soft text-sev-medium'
  return 'bg-muted text-muted-foreground'
}

export function FeedbackTable({ records }: { records: FeedbackResponse[] }) {
  const [expanded, setExpanded] = useState<string | null>(null)

  if (records.length === 0) {
    return (
      <EmptyState
        title="No matching records"
        description="Try widening filters, switching source (live / historical / all), or submitting new feedback."
      />
    )
  }

  return (
    <div className="overflow-x-auto">
      <Table className="text-[13px]">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="h-9 w-8"><span className="sr-only">Expand</span></TableHead>
            <TableHead className="h-9 text-xs">Feedback ID</TableHead>
            <TableHead className="h-9 text-xs">Created at</TableHead>
            <TableHead className="h-9 text-xs">Channel</TableHead>
            <TableHead className="h-9 text-xs">Store</TableHead>
            <TableHead className="h-9 text-xs">Provenance</TableHead>
            <TableHead className="h-9 text-xs">Issue</TableHead>
            <TableHead className="h-9 text-xs">Severity</TableHead>
            <TableHead className="h-9 text-xs">Owner</TableHead>
            <TableHead className="h-9 text-xs">Actionable</TableHead>
            <TableHead className="h-9 text-xs">Source</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {records.map((record) => {
            const open = expanded === record.feedback_id
            return (
              <Fragment key={record.feedback_id}>
                <TableRow className={cn(open && 'bg-muted/50')}>
                  <TableCell className="py-1.5">
                    <button
                      type="button"
                      onClick={() => setExpanded(open ? null : record.feedback_id)}
                      aria-expanded={open}
                      aria-label={`${open ? 'Hide' : 'Show'} details for ${record.feedback_id}`}
                      className="flex size-6 items-center justify-center rounded text-muted-foreground outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <ChevronRight aria-hidden="true" className={cn('size-3.5 transition-transform', open && 'rotate-90')} />
                    </button>
                  </TableCell>
                  <TableCell className="py-1.5 font-mono text-xs font-medium">{record.feedback_id}</TableCell>
                  <TableCell className="tabular py-1.5 font-mono text-xs text-muted-foreground">{fmtTimestamp(record.created_at)}</TableCell>
                  <TableCell className="py-1.5"><Tag>{fmtChannel(record.channel)}</Tag></TableCell>
                  <TableCell className="py-1.5 font-mono text-xs">{record.store_id_resolved ?? '—'}</TableCell>
                  <TableCell className="py-1.5">
                    <span className={cn('whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium', provenanceStyle(record.store_id_provenance))}>
                      {fmtStoreProvenance(record.store_id_provenance)}
                    </span>
                  </TableCell>
                  <TableCell className="py-1.5"><CodeTag>{record.issue_type_id}</CodeTag></TableCell>
                  <TableCell className="py-1.5"><SeverityBadge severity={record.severity} /></TableCell>
                  <TableCell className="py-1.5 text-xs">{record.owner_function}</TableCell>
                  <TableCell className="py-1.5 text-xs">{record.actionable ? 'Yes' : 'No'}</TableCell>
                  <TableCell className="py-1.5">
                    <Tag className={record.provenance === 'live_unscored' ? 'bg-secondary text-secondary-foreground' : undefined}>
                      {record.provenance ?? (record.created_by ? 'live_unscored' : 'historical')}
                    </Tag>
                  </TableCell>
                </TableRow>
                {open ? (
                  <TableRow className="bg-muted/50 hover:bg-muted/50">
                    <TableCell />
                    <TableCell colSpan={10} className="whitespace-normal py-3">
                      <div className="flex max-w-4xl flex-col gap-2">
                        <p className="text-pretty text-sm leading-relaxed text-foreground">{record.text}</p>
                        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                          <span><strong className="text-foreground">Issue:</strong> {record.issue_type}</span>
                          <span><strong className="text-foreground">Escalation:</strong> {fmtEscalation(record.escalation_level)} (P{record.priority_rank})</span>
                          <span><strong className="text-foreground">Rating:</strong> {record.rating ?? '—'}</span>
                          <span><strong className="text-foreground">Task recommended:</strong> {record.operational_task_created ? 'Yes' : 'No'}</span>
                        </div>
                        {record.recommended_action ? (
                          <p className="text-xs text-foreground/85">
                            <strong className="text-foreground">Action:</strong> {record.recommended_action}
                            {record.suggested_response_target ? ` — ${record.suggested_response_target}` : ''}
                          </p>
                        ) : null}
                        {record.confidence ? (
                          <p className="font-mono text-[11px] text-muted-foreground">
                            Uncalibrated diagnostics (NOT probabilities): issue {record.confidence.issue_type.value.toFixed(3)} · severity {record.confidence.severity.value.toFixed(3)} · actionability {record.confidence.actionability.value.toFixed(3)}
                          </p>
                        ) : (
                          <p className="text-[11px] text-muted-foreground">Confidence diagnostics are unavailable for this historical causal prediction.</p>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ) : null}
              </Fragment>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}
