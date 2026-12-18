'use client'

import { useDeferredValue, useState } from 'react'
import useSWR from 'swr'
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from 'recharts'
import { ClipboardList, EyeOff, ScanEye, Search, ShieldAlert } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from '@/components/ui/chart'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { axisProps, CHART, compactNumber } from '@/components/charts/chart-theme'
import { DataView } from '@/components/dashboard/data-view'
import { PaginationBar } from '@/components/dashboard/pagination-bar'
import { CodeTag, EmptyState, KpiCard, KpiGrid, PageHeader, Panel, SeverityBadge, Tag } from '@/components/dashboard/primitives'
import { getOwnerRouting } from '@/lib/api/services'
import type { DataSource, DepartmentDistributionRow } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtEscalation, fmtInt, fmtRoutingStatus } from '@/lib/format'
import { useScope } from '@/lib/scope-context'

const PAGE_LIMIT = 50

export function RoutingView() {
  const { scope } = useScope()
  const { user } = useAuth()
  const [source, setSource] = useState<DataSource>('all')
  const [actionable, setActionable] = useState<'all' | 'true' | 'false'>('all')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const deferredSearch = useDeferredValue(search)

  const actionableParam = actionable === 'all' ? 'all' : actionable === 'true'

  const query = useSWR(
    ['owner-routing', user?.user_id, scope, source, actionable, deferredSearch, offset],
    () =>
      getOwnerRouting(
        {
          ...scope,
          source,
          actionable: actionableParam,
          search: deferredSearch,
          limit: PAGE_LIMIT,
          offset,
        },
        user,
      ),
    { keepPreviousData: true },
  )

  return (
    <>
      <PageHeader
        title="Owner Routing & Operational Policy"
        description="Deterministic functional ownership across the 33-category taxonomy, separating actionable tasks, watch-only safety signals, monitor-only items, and suppressed non-issues."
        actions={
          <div className="flex items-center gap-2">
            <label htmlFor="routing-source" className="text-xs font-medium text-muted-foreground">Source</label>
            <NativeSelect
              id="routing-source"
              containerClassName="w-40"
              value={source}
              onChange={(event) => {
                setSource(event.target.value as DataSource)
                setOffset(0)
              }}
              options={[
                { value: 'all', label: 'All (hist + live)' },
                { value: 'historical', label: 'Historical only' },
                { value: 'live', label: 'Live only' },
              ]}
            />
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-border bg-card p-3 md:grid-cols-[2fr_1fr]">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="routing-search" className="text-xs font-medium text-muted-foreground">Search feedback ID, issue, or owner</label>
          <div className="relative">
            <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="routing-search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value)
                setOffset(0)
              }}
              placeholder="e.g. IT10, Store Ops, FB-…"
              className="h-8 pl-8"
            />
          </div>
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor="routing-actionable" className="text-xs font-medium text-muted-foreground">Actionability</label>
          <NativeSelect
            id="routing-actionable"
            value={actionable}
            onChange={(event) => {
              setActionable(event.target.value as 'all' | 'true' | 'false')
              setOffset(0)
            }}
            options={[
              { value: 'all', label: 'All records' },
              { value: 'true', label: 'Actionable tasks' },
              { value: 'false', label: 'Non-actionable' },
            ]}
          />
        </div>
      </div>

      <DataView query={query}>
        {(data) => {
          const q = data.field_quality ?? {}
          const hasStackedDept = data.department_distribution.some(
            (row) => row.actionable !== undefined || row.watch_only !== undefined,
          )
          return (
            <>
              <KpiGrid>
                <KpiCard label="Actionable tasks" value={fmtInt(data.actionable_tasks)} icon={ClipboardList} tone="success" detail={`${fmtInt(data.source_counts.historical)} hist · ${fmtInt(data.source_counts.live)} live`} />
                <KpiCard label="Watch-only safety" value={fmtInt(data.watch_only_records)} icon={ShieldAlert} tone="critical" detail="High/critical with actionable=false" />
                <KpiCard label="Monitor only" value={fmtInt(data.monitor_records)} icon={ScanEye} tone="primary" detail="Low/medium operational" />
                <KpiCard label="Suppressed non-issues" value={fmtInt(data.suppressed_nonissues)} icon={EyeOff} tone="muted" detail={`Out of ${fmtInt(data.total_records)} filtered`} />
              </KpiGrid>

              <div className="grid gap-4 xl:grid-cols-3">
                <Panel className="xl:col-span-2" title="Department workload by disposition" description="Computed across filtered result set" quality={q.department_distribution}>
                  {data.department_distribution.length > 0 ? (
                    hasStackedDept ? (
                      <WorkloadChart data={data.department_distribution} />
                    ) : (
                      <SimpleDepartmentTable rows={data.department_distribution} />
                    )
                  ) : (
                    <EmptyState title="No department distribution" description="No routing records match the current source and filters." />
                  )}
                </Panel>
                <Panel title="Priority distribution" description="By policy priority rank (P0–P4)">
                  {data.priority_distribution.length > 0 ? (
                    <ul className="divide-y divide-border">
                      {data.priority_distribution.map((row, index) => (
                        <li key={row.label ?? row.escalation_level ?? row.priority_rank ?? index} className="flex items-center justify-between gap-3 py-2 text-sm">
                          <span className="text-foreground">
                            {row.label ?? (row.escalation_level ? fmtEscalation(row.escalation_level) : `Priority P${row.priority_rank ?? index}`)}
                          </span>
                          <span className="tabular font-semibold">{fmtInt(row.count)}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <EmptyState title="No priority counts" description="Submit feedback or switch to Historical/All to view priority breakdown." />
                  )}
                </Panel>
              </div>

              <Panel
                title="Routed records"
                description={`Showing ${data.items.length} of ${fmtInt(data.total)} items (source=${data.source}, limit=${data.limit}).`}
                quality={q.items}
                bodyClassName="flex flex-col p-0"
              >
                {data.items.length === 0 ? (
                  <EmptyState title="No routed items" description="No records match the current filters and source." />
                ) : (
                  <div className="overflow-x-auto">
                    <Table className="text-[13px]">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <TableHead className="h-9 text-xs">Feedback ID</TableHead>
                          <TableHead className="h-9 text-xs">Issue</TableHead>
                          <TableHead className="h-9 text-xs">Owner function</TableHead>
                          <TableHead className="h-9 text-xs">Routing status</TableHead>
                          <TableHead className="h-9 text-xs">Escalation</TableHead>
                          <TableHead className="h-9 text-xs">Priority</TableHead>
                          <TableHead className="h-9 text-xs">Severity</TableHead>
                          <TableHead className="h-9 text-xs">Task</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {data.items.map((item) => (
                          <TableRow key={item.feedback_id}>
                            <TableCell className="py-2 font-mono text-xs">{item.feedback_id}</TableCell>
                            <TableCell className="py-2"><CodeTag>{item.issue_type_id}</CodeTag></TableCell>
                            <TableCell className="py-2 font-medium">{item.owner_function}</TableCell>
                            <TableCell className="py-2"><Tag>{fmtRoutingStatus(item.store_routing_status ?? (item.disposition === 'unresolved' ? 'unresolved' : item.store_id_resolved ? 'store_routed' : 'regional_triage'))}</Tag></TableCell>
                            <TableCell className="py-2 text-xs">{fmtEscalation(item.escalation_level)}</TableCell>
                            <TableCell className="tabular py-2 font-mono text-xs">P{item.priority_rank}</TableCell>
                            <TableCell className="py-2">
                              {item.severity ? <SeverityBadge severity={item.severity} /> : <span className="text-muted-foreground">—</span>}
                            </TableCell>
                            <TableCell className="py-2 text-xs">{item.operational_task_created ? 'Yes' : 'No'}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
                <PaginationBar
                  limit={data.limit}
                  offset={data.offset}
                  total={data.total}
                  nextOffset={data.next_offset}
                  itemCount={data.items.length}
                  onChangeOffset={setOffset}
                />
              </Panel>
            </>
          )
        }}
      </DataView>
    </>
  )
}

function WorkloadChart({ data }: { data: DepartmentDistributionRow[] }) {
  const config = {
    actionable: { label: 'Actionable task', color: CHART.primary },
    watch_only: { label: 'Watch-only safety', color: CHART.critical },
    monitor_only: { label: 'Monitor only', color: CHART.teal },
    non_issue: { label: 'Non-issue (suppressed)', color: CHART.gray },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 16 }}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" {...axisProps} tickFormatter={compactNumber} />
        <YAxis type="category" dataKey="owner_function" {...axisProps} width={132} />
        <ChartTooltip content={<ChartTooltipContent />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="actionable" stackId="a" fill="var(--color-actionable)" barSize={22} />
        <Bar dataKey="watch_only" stackId="a" fill="var(--color-watch_only)" />
        <Bar dataKey="monitor_only" stackId="a" fill="var(--color-monitor_only)" />
        <Bar dataKey="non_issue" stackId="a" fill="var(--color-non_issue)" radius={[0, 3, 3, 0]} />
      </BarChart>
    </ChartContainer>
  )
}

function SimpleDepartmentTable({ rows }: { rows: DepartmentDistributionRow[] }) {
  return (
    <Table className="text-[13px]">
      <TableHeader>
        <TableRow>
          <TableHead className="h-9 text-xs">Owner function</TableHead>
          <TableHead className="h-9 text-right text-xs">Records</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.owner_function}>
            <TableCell className="py-2 font-medium">{row.owner_function}</TableCell>
            <TableCell className="tabular py-2 text-right">{fmtInt(row.total ?? row.count ?? 0)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
