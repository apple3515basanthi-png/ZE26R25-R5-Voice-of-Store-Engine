'use client'

import { Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts'
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from '@/components/ui/chart'
import { axisProps, CHART } from '@/components/charts/chart-theme'

export interface BaselineBarRow {
  metric: string
  baseline: number
  final: number
}

export interface FoldLineRow {
  fold: string
  final_combined: number
  issue_macro_f1: number
  severity_weighted_f1: number
  actionability_f1: number
}

const score = (value: number) => value.toFixed(4)

export function BaselineVsFinalChart({ data }: { data: BaselineBarRow[] }) {
  const config = {
    baseline: { label: 'Official baseline', color: CHART.gray },
    final: { label: 'Final system (OOF)', color: CHART.primary },
  } satisfies ChartConfig
  return (
    <ChartContainer config={config} className="aspect-auto h-80 w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 16 }} barGap={2}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" domain={[0, 1]} {...axisProps} tickFormatter={(value: number) => value.toFixed(1)} />
        <YAxis type="category" dataKey="metric" {...axisProps} width={180} fontSize={11} />
        <ChartTooltip content={<ChartTooltipContent formatter={formatRow} />} cursor={{ fill: 'var(--muted)' }} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        <Bar dataKey="baseline" fill="var(--color-baseline)" radius={[0, 3, 3, 0]} barSize={10} />
        <Bar dataKey="final" fill="var(--color-final)" radius={[0, 3, 3, 0]} barSize={10} />
      </BarChart>
    </ChartContainer>
  )
}

export function FoldProgressionChart({ data }: { data: FoldLineRow[] }) {
  const config = {
    actionability_f1: { label: 'Actionability F1', color: CHART.deepTeal },
    final_combined: { label: 'Combined classification', color: CHART.primary },
    issue_macro_f1: { label: 'Issue macro-F1', color: CHART.teal },
    severity_weighted_f1: { label: 'Severity weighted-F1', color: CHART.coral },
  } satisfies ChartConfig
  const rows = data.map((fold, index) => ({ ...fold, label: `Fold ${index + 1}` }))
  return (
    <ChartContainer config={config} className="aspect-auto h-80 w-full">
      <LineChart data={rows} margin={{ left: 4, right: 16, top: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="label" {...axisProps} />
        <YAxis domain={[0.84, 0.96]} {...axisProps} width={40} tickFormatter={(value: number) => value.toFixed(2)} />
        <ChartTooltip content={<ChartTooltipContent formatter={formatRow} />} />
        <ChartLegend content={<ChartLegendContent />} verticalAlign="top" />
        {(['actionability_f1', 'final_combined', 'issue_macro_f1', 'severity_weighted_f1'] as const).map((key) => (
          <Line key={key} dataKey={key} type="linear" stroke={`var(--color-${key})`} strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 4 }} />
        ))}
      </LineChart>
    </ChartContainer>
  )
}

function formatRow(value: unknown, name: unknown, item: { color?: string }) {
  return (
    <div className="flex w-full items-center justify-between gap-3">
      <span className="flex items-center gap-1.5 text-muted-foreground">
        <span className="size-2 rounded-[2px]" style={{ backgroundColor: item.color }} />
        {String(name)}
      </span>
      <span className="tabular font-mono font-medium text-foreground">{score(Number(value))}</span>
    </div>
  )
}
