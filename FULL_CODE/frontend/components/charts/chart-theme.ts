export const CHART = {
  primary: 'var(--chart-1)',
  deepTeal: 'var(--chart-2)',
  teal: 'var(--chart-3)',
  coral: 'var(--chart-4)',
  gray: 'var(--chart-5)',
  critical: 'var(--sev-critical)',
  high: 'var(--sev-high)',
  medium: 'var(--sev-medium)',
  low: 'var(--sev-low)',
} as const

export const axisProps = {
  tickLine: false,
  axisLine: false,
  tickMargin: 8,
  fontSize: 11,
} as const

export const compactNumber = (value: number) =>
  value >= 1000 ? `${(value / 1000).toFixed(value >= 10000 ? 0 : 1)}k` : String(value)
