'use client'

import { Bar, BarChart, CartesianGrid, Cell, XAxis, YAxis } from 'recharts'
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from '@/components/ui/chart'
import { axisProps, CHART } from '@/components/charts/chart-theme'
import type { EmergingIssueItem } from '@/lib/api/types'

export function AlertBudgetChart({
  data,
}: {
  data: { week_start: string; candidates: number; selected: number }[]
}) {
  const config = {
    candidates: { label: 'Evidence-qualified candidates', color: CHART.gray },
    selected: { label: 'Selected alerts', color: CHART.primary },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-60 w-full">
      <BarChart data={data} margin={{ left: 4, right: 8, top: 8 }} barGap={2}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="week_start" {...axisProps} interval={1} />
        <YAxis {...axisProps} width={32} />
        <ChartTooltip content={<ChartTooltipContent />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="candidates" fill="var(--color-candidates)" radius={[3, 3, 0, 0]} barSize={12} />
        <Bar dataKey="selected" fill="var(--color-selected)" radius={[3, 3, 0, 0]} barSize={12} />
      </BarChart>
    </ChartContainer>
  )
}

export function TrajectoryChart({
  data,
}: {
  data: NonNullable<EmergingIssueItem['trajectory']>
}) {
  const config = { count: { label: 'Store issue count', color: CHART.primary } } satisfies ChartConfig
  const peak = Math.max(...data.map((item) => item.count))
  return (
    <ChartContainer config={config} className="aspect-auto h-44 w-full">
      <BarChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="week_start" {...axisProps} />
        <YAxis {...axisProps} width={24} allowDecimals={false} />
        <ChartTooltip content={<ChartTooltipContent hideIndicator />} cursor={{ fill: 'var(--muted)' }} />
        <Bar dataKey="count" radius={[3, 3, 0, 0]} barSize={22}>
          {data.map((item) => (
            <Cell
              key={item.week_start}
              fill={item.count === peak ? CHART.critical : CHART.primary}
              fillOpacity={item.count === peak ? 1 : 0.55}
            />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}
