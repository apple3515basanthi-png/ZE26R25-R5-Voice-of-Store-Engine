import { BellRing, Quote } from 'lucide-react'
import { CodeTag, SeverityBadge, Tag, TrendDelta } from '@/components/dashboard/primitives'
import type { BriefIssue, Severity } from '@/lib/api/types'
import { fmtChannel, fmtEscalation } from '@/lib/format'
import { cn } from '@/lib/utils'

const RANK_STYLE: Record<Severity, string> = {
  critical: 'bg-sev-critical text-primary-foreground',
  high: 'bg-sev-high text-primary-foreground',
  medium: 'bg-sev-medium text-primary-foreground',
  low: 'bg-sev-low text-primary-foreground',
}

export function BriefIssueCard({ issue, previousWeek }: { issue: BriefIssue; previousWeek?: number }) {
  return (
    <li className="flex gap-4 rounded-lg border border-border bg-card p-4">
      <span className={cn('tabular flex size-7 shrink-0 items-center justify-center rounded-md text-sm font-semibold', RANK_STYLE[issue.severity])}>
        {issue.rank}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <CodeTag>{issue.issue_type_id}</CodeTag>
            <h3 className="text-sm font-semibold text-foreground">{issue.issue_type}</h3>
            {issue.causal_emerging_alert ? (
              <span className="inline-flex items-center gap-1 rounded bg-sev-critical-soft px-1.5 py-0.5 text-xs font-semibold text-sev-critical">
                <BellRing aria-hidden="true" className="size-3" />
                Causal emerging alert
              </span>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
            <SeverityBadge severity={issue.severity} />
            <span>{issue.owner_function}</span>
            <span aria-hidden="true">·</span>
            <span className="font-medium text-foreground/80">{fmtEscalation(issue.escalation_level)}</span>
          </div>
        </div>

        <dl className="grid grid-cols-2 gap-3 text-xs md:grid-cols-4">
          <Stat label="Volume" value={`${issue.unique_volume} unique (${issue.raw_volume} raw)`} />
          <Stat
            label={previousWeek ? `Trend vs W${previousWeek}` : 'Trend'}
            value={issue.trend_delta !== null && issue.trend_pct !== null
              ? <TrendDelta delta={issue.trend_delta} pct={issue.trend_pct} />
              : <span>{issue.trend_label ?? 'No prior-week comparison'}</span>}
          />
          <Stat label="Actionable" value={`${issue.actionable}/${issue.actionable_total}`} />
          <Stat label="Stores affected" value={String(issue.affected_stores_count)} />
        </dl>

        <div className="flex flex-wrap gap-1.5">
          {issue.stores.map((store) => (
            <Tag key={store.store_id} className="font-normal">
              <span className="font-mono">{store.store_id}</span>
              <span className="text-muted-foreground">{store.store_name}</span>
            </Tag>
          ))}
        </div>

        <div className="rounded-md bg-muted/70 px-3 py-2.5 text-sm leading-relaxed">
          <p className="text-foreground">
            <span className="font-semibold">Recommended action: </span>
            {issue.recommended_action}
          </p>
          <p className="text-xs text-muted-foreground">{issue.suggested_response_target}</p>
        </div>

        <ul className="flex flex-col gap-2">
          {issue.quotes.map((quote) => (
            <li key={quote.feedback_id} className="flex gap-2 border-l-2 border-border pl-3 text-sm leading-relaxed">
              <Quote aria-hidden="true" className="mt-1 size-3.5 shrink-0 text-muted-foreground" />
              <div className="flex flex-col gap-0.5">
                <span className="text-xs text-muted-foreground">
                  <span className="font-mono font-medium text-foreground">{quote.feedback_id}</span> · {quote.store_id} · {fmtChannel(quote.channel)} · {quote.severity}
                </span>
                <span className="text-pretty text-foreground/90">{quote.text}</span>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </li>
  )
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="tabular font-medium text-foreground">{value}</dd>
    </div>
  )
}
