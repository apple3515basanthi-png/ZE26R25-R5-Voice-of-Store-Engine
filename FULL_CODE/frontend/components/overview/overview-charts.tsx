'use client'

import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, XAxis, YAxis } from 'recharts'
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from '@/components/ui/chart'
import { axisProps, CHART, compactNumber } from '@/components/charts/chart-theme'
import type {
  OverviewAlertSummaryPoint,
  OverviewCategoryPoint,
  OverviewDepartmentPoint,
  OverviewRegionalPoint,
  OverviewSeverityPoint,
  OverviewWeeklyPoint,
  Severity,
} from '@/lib/api/types'
import { SEVERITY_LABELS } from '@/lib/format'

export function WeeklyTrendChart({ data }: { data: OverviewWeeklyPoint[] }) {
  const config = {
    total_feedback: { label: 'Total feedback', color: CHART.deepTeal },
    operational_issues: { label: 'Operational issues', color: CHART.primary },
  } satisfies ChartConfig
  const rows = data.map((item) => ({ ...item, axisLabel: item.label ?? item.week_start }))
  return (
    <ChartContainer config={config} className="aspect-auto h-64 w-full">
      <AreaChart data={rows} margin={{ left: 4, right: 8, top: 8 }}>
        <defs>
          <linearGradient id="fill-ops" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-operational_issues)" stopOpacity={0.22} />
            <stop offset="100%" stopColor="var(--color-operational_issues)" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="axisLabel" {...axisProps} interval={2} />
        <YAxis {...axisProps} width={40} tickFormatter={compactNumber} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" />} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Area dataKey="total_feedback" type="monotone" stroke="var(--color-total_feedback)" strokeWidth={2} fill="transparent" />
        <Area dataKey="operational_issues" type="monotone" stroke="var(--color-operational_issues)" strokeWidth={2} fill="url(#fill-ops)" />
      </AreaChart>
    </ChartContainer>
  )
}

const SEV_COLOR: Record<Severity, string> = {
  critical: CHART.critical,
  high: CHART.high,
  medium: CHART.medium,
  low: CHART.low,
}

export function SeverityDistributionChart({ data }: { data: OverviewSeverityPoint[] }) {
  const config = { count: { label: 'Records', color: CHART.primary } } satisfies ChartConfig
  const rows = data.map((item) => ({ ...item, label: SEVERITY_LABELS[item.severity] }))
  return (
    <ChartContainer config={config} className="aspect-auto h-64 w-full">
      <BarChart data={rows} layout="vertical" margin={{ left: 0, right: 16 }}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" {...axisProps} tickFormatter={compactNumber} />
        <YAxis type="category" dataKey="label" {...axisProps} width={60} />
        <ChartTooltip content={<ChartTooltipContent hideIndicator />} cursor={{ fill: 'var(--muted)' }} />
        <Bar dataKey="count" radius={[0, 3, 3, 0]} barSize={22}>
          {rows.map((row) => (
            <Cell key={row.severity} fill={SEV_COLOR[row.severity]} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}

export function RegionalIssuesChart({ data }: { data: OverviewRegionalPoint[] }) {
  const config = {
    all_issues: { label: 'All operational issues', color: CHART.primary },
    high_critical: { label: 'High / critical issues', color: CHART.coral },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-64 w-full">
      <BarChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="region" {...axisProps} />
        <YAxis {...axisProps} width={40} tickFormatter={compactNumber} />
        <ChartTooltip content={<ChartTooltipContent />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="all_issues" fill="var(--color-all_issues)" radius={[3, 3, 0, 0]} barSize={20} />
        <Bar dataKey="high_critical" fill="var(--color-high_critical)" radius={[3, 3, 0, 0]} barSize={20} />
      </BarChart>
    </ChartContainer>
  )
}

export function TopCategoriesChart({ data }: { data: OverviewCategoryPoint[] }) {
  const config = { count: { label: 'Operational records', color: CHART.primary } } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 16 }}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" {...axisProps} tickFormatter={compactNumber} />
        <YAxis type="category" dataKey="issue_type_id" {...axisProps} width={44} />
        <ChartTooltip
          cursor={{ fill: 'var(--muted)' }}
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) => {
                const row = payload?.[0]?.payload as OverviewCategoryPoint | undefined
                return row ? `${row.issue_type_id} — ${row.issue_type}` : ''
              }}
            />
          }
        />
        <Bar dataKey="count" fill="var(--color-count)" radius={[0, 3, 3, 0]} barSize={16} />
      </BarChart>
    </ChartContainer>
  )
}

export function DepartmentDistributionChart({ data }: { data: OverviewDepartmentPoint[] }) {
  const config = {
    assigned: { label: 'All assigned records', color: CHART.deepTeal },
    actionable: { label: 'Actionable tasks', color: CHART.primary },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 16 }}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" {...axisProps} tickFormatter={compactNumber} />
        <YAxis type="category" dataKey="owner_function" {...axisProps} width={128} />
        <ChartTooltip content={<ChartTooltipContent />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="assigned" fill="var(--color-assigned)" radius={[0, 3, 3, 0]} barSize={10} />
        <Bar dataKey="actionable" fill="var(--color-actionable)" radius={[0, 3, 3, 0]} barSize={10} />
      </BarChart>
    </ChartContainer>
  )
}

export function AlertSummaryChart({ data }: { data: OverviewAlertSummaryPoint[] }) {
  const config = {
    critical: { label: 'Critical', color: CHART.critical },
    high: { label: 'High', color: CHART.high },
    medium: { label: 'Medium', color: CHART.medium },
    low: { label: 'Low', color: CHART.low },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full">
      <BarChart data={data} margin={{ left: 4, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="owner_function" {...axisProps} interval={0} fontSize={10} />
        <YAxis {...axisProps} width={28} allowDecimals={false} />
        <ChartTooltip content={<ChartTooltipContent />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="critical" stackId="a" fill="var(--color-critical)" barSize={36} />
        <Bar dataKey="high" stackId="a" fill="var(--color-high)" />
        <Bar dataKey="medium" stackId="a" fill="var(--color-medium)" />
        <Bar dataKey="low" stackId="a" fill="var(--color-low)" radius={[3, 3, 0, 0]} />
      </BarChart>
    </ChartContainer>
  )
}
