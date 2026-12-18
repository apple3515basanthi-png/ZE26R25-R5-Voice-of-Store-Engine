import type { WeeklyBriefItem } from '@/lib/api/types'
import { fmtEscalation } from '@/lib/format'
import { cn } from '@/lib/utils'

const BORDER: Record<string, string> = {
  critical: 'border-l-sev-critical',
  high: 'border-l-sev-high',
  medium: 'border-l-sev-medium',
  low: 'border-l-sev-low',
}

export function BriefPrintSheet({ brief }: { brief: WeeklyBriefItem }) {
  const s = brief.stats
  return (
    <article
      aria-label="A4 print preview"
      className="w-full max-w-[794px] rounded-sm border border-border bg-card px-10 py-9 text-[11px] leading-snug text-foreground shadow-sm"
      style={{ aspectRatio: '210 / 297' }}
    >
      <header className="mb-3 flex items-start justify-between border-b border-border pb-2">
        <div>
          <h2 className="text-base font-semibold">Regional Weekly Brief — {brief.region}</h2>
          <p className="text-muted-foreground">
            {brief.week_number ? `Week ${brief.week_number}: ` : ''}{brief.week_start}{brief.week_end ? ` to ${brief.week_end}` : ''}
          </p>
        </div>
        <p className="text-right text-muted-foreground">Saffron Retail Group<br />Voice-of-Store Intelligence Engine</p>
      </header>

      {s ? (
        <div className="mb-3 grid grid-cols-5 gap-2">
          {[
            ['Unique feedback', s.unique_feedback, `${s.raw_feedback} raw · ${s.stores} stores`],
            ['Operational issues', s.operational_issues, s.wow_delta !== null && s.wow_pct !== null
              ? `${s.wow_delta} (${s.wow_pct}%) WoW`
              : s.wow_label ?? 'No prior-week comparison'],
            ['Actionable', s.actionable_items, `${s.categories} categories`],
            ['High / critical', s.high_critical, 'Policy floors enforced'],
            ['Emerging alerts', s.causal_emerging_alerts, brief.week_start],
          ].map(([label, value, sub]) => (
            <div key={label as string} className="rounded border border-border px-2 py-1.5">
              <p className="text-muted-foreground">{label}</p>
              <p className="tabular text-sm font-semibold text-primary-strong">{value}</p>
              <p className="text-[10px] text-muted-foreground">{sub}</p>
            </div>
          ))}
        </div>
      ) : (
        <p className="mb-3 rounded border border-border p-2">{brief.summary}</p>
      )}

      {brief.top_issues && brief.top_issues.length > 0 ? (
        <ol className="flex flex-col gap-1.5">
          {brief.top_issues.map((issue) => (
            <li key={issue.issue_type_id} className={cn('rounded border border-l-[3px] border-border px-2 py-1.5', BORDER[issue.severity])}>
              <p className="font-semibold">
                #{issue.rank} {issue.issue_type_id} — {issue.issue_type}
                {issue.causal_emerging_alert ? <span className="ml-1 text-sev-critical">[Causal emerging alert]</span> : null}
              </p>
              <p className="text-muted-foreground">
                {issue.severity.toUpperCase()} · {issue.owner_function} · {fmtEscalation(issue.escalation_level)} · {issue.unique_volume} unique · trend {issue.trend_delta !== null && issue.trend_pct !== null
                  ? `${issue.trend_delta >= 0 ? '+' : ''}${issue.trend_delta} (${issue.trend_pct}%)`
                  : issue.trend_label ?? 'No prior-week comparison'} · actionable {issue.actionable}/{issue.actionable_total} · {issue.affected_stores_count} stores
              </p>
              <p>
                <span className="font-medium">Action:</span> {issue.recommended_action}
              </p>
              {issue.quotes[0] ? (
                <p className="truncate text-muted-foreground">
                  “{issue.quotes[0].text}” — {issue.quotes[0].feedback_id}
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      ) : null}

      {s ? (
        <footer className="mt-3 border-t border-border pt-2 text-[10px] text-muted-foreground">
          {s.precision_note} Unresolved-store chain records: {s.unresolved_chain_records} unique (excluded from region totals).
        </footer>
      ) : null}
    </article>
  )
}
