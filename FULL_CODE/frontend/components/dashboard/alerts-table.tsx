import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import type { EmergingIssueItem } from '@/lib/api/types'
import { cn } from '@/lib/utils'
import { CodeTag, EmptyState, SeverityBadge } from './primitives'

export function alertKey(alert: EmergingIssueItem) {
  return `${alert.as_of_week_start}_${alert.store_id}_${alert.issue_type_id}`
}

export function AlertsTable({
  alerts,
  selectedKey,
  onSelect,
  showSeverity = true,
  compact = false,
}: {
  alerts: EmergingIssueItem[]
  selectedKey?: string
  onSelect?: (alert: EmergingIssueItem) => void
  showSeverity?: boolean
  compact?: boolean
}) {
  if (alerts.length === 0) {
    return <EmptyState title="No alerts in scope" description="No causal emerging alerts match the current scope filters." />
  }
  return (
    <div className="overflow-x-auto">
      <Table className="text-[13px]">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <TableHead className="h-9 text-xs">Week start</TableHead>
            {compact ? null : <TableHead className="h-9 text-xs">Region</TableHead>}
            <TableHead className="h-9 text-xs">Store</TableHead>
            <TableHead className="h-9 text-xs">Issue</TableHead>
            {compact ? null : <TableHead className="h-9 text-xs">Count</TableHead>}
            {compact ? null : <TableHead className="h-9 text-xs">Heuristic</TableHead>}
            {showSeverity ? <TableHead className="h-9 text-xs">Severity</TableHead> : null}
          </TableRow>
        </TableHeader>
        <TableBody>
          {alerts.map((alert) => {
            const key = alertKey(alert)
            const selected = key === selectedKey
            return (
              <TableRow
                key={key}
                data-state={selected ? 'selected' : undefined}
                className={cn(onSelect && 'cursor-pointer', selected && 'bg-secondary hover:bg-secondary')}
                onClick={onSelect ? () => onSelect(alert) : undefined}
              >
                <TableCell className="tabular py-2 font-mono text-xs text-muted-foreground">
                  {onSelect ? (
                    <button
                      type="button"
                      className="rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      onClick={(event) => {
                        event.stopPropagation()
                        onSelect(alert)
                      }}
                      aria-pressed={selected}
                      aria-label={`Inspect alert ${alert.store_id} ${alert.issue_type_id} week ${alert.as_of_week_start}`}
                    >
                      {alert.as_of_week_start}
                    </button>
                  ) : (
                    alert.as_of_week_start
                  )}
                </TableCell>
                {compact ? null : <TableCell className="py-2">{alert.region ?? '—'}</TableCell>}
                <TableCell className="py-2">
                  <div className="flex flex-col">
                    <span className="font-medium text-foreground">{alert.store_name ?? alert.store_id}</span>
                    {alert.store_name ? (
                      <span className="font-mono text-xs text-muted-foreground">{alert.store_id}</span>
                    ) : null}
                  </div>
                </TableCell>
                <TableCell className={compact ? 'max-w-48 py-2' : 'max-w-72 py-2'}>
                  <div className={compact ? 'flex flex-col items-start gap-1' : 'flex items-center gap-2'}>
                    <CodeTag>{alert.issue_type_id}</CodeTag>
                    <span
                      className={compact ? 'w-full truncate text-xs text-muted-foreground' : 'truncate'}
                      title={alert.issue_type ?? alert.issue_type_id}
                    >
                      {alert.issue_type ?? alert.owner_function ?? '—'}
                    </span>
                  </div>
                </TableCell>
                {compact ? null : <TableCell className="tabular py-2">{alert.current_issue_count}</TableCell>}
                {compact ? null : <TableCell className="tabular py-2 font-mono text-xs">{alert.confidence.toFixed(3)}</TableCell>}
                {showSeverity ? (
                  <TableCell className="py-2">
                    <SeverityBadge severity={alert.effective_severity} />
                  </TableCell>
                ) : null}
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}
