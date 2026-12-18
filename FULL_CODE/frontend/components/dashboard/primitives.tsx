import { AlertTriangle, Info, Inbox, RotateCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import type { FieldQuality, Severity } from '@/lib/api/types'
import { SEVERITY_LABELS } from '@/lib/format'
import { cn } from '@/lib/utils'

/* ------------------------------ Layout ------------------------------ */

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description: string
  actions?: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <div className="flex max-w-3xl flex-col gap-1">
        <h1 className="text-balance text-xl font-semibold tracking-tight text-foreground">{title}</h1>
        <p className="text-pretty text-sm leading-relaxed text-muted-foreground">{description}</p>
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  )
}

export function Panel({
  title,
  description,
  actions,
  quality,
  children,
  className,
  bodyClassName,
}: {
  title: string
  description?: string
  actions?: React.ReactNode
  quality?: FieldQuality
  children: React.ReactNode
  className?: string
  bodyClassName?: string
}) {
  return (
    <section className={cn('flex min-w-0 flex-col rounded-lg border border-border bg-card', className)}>
      <header className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-semibold text-foreground">{title}</h2>
            {quality ? <QualityBadge quality={quality} /> : null}
          </div>
          {description ? <p className="text-xs leading-relaxed text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </header>
      <div className={cn('flex-1 p-4', bodyClassName)}>{children}</div>
    </section>
  )
}

/* ------------------------------ KPI ------------------------------ */

type Tone = 'default' | 'primary' | 'critical' | 'high' | 'success' | 'muted'

const TONE_BAR: Record<Tone, string> = {
  default: 'bg-foreground/20',
  primary: 'bg-primary',
  critical: 'bg-sev-critical',
  high: 'bg-sev-high',
  success: 'bg-success',
  muted: 'bg-sev-low',
}

export function KpiCard({
  label,
  value,
  detail,
  tone = 'default',
  icon: Icon,
}: {
  label: string
  value: string
  detail?: React.ReactNode
  tone?: Tone
  icon?: React.ComponentType<{ className?: string }>
}) {
  return (
    <div className="relative flex min-w-0 flex-col gap-2 overflow-hidden rounded-lg border border-border bg-card px-4 py-3.5">
      <span aria-hidden="true" className={cn('absolute inset-x-0 top-0 h-0.5', TONE_BAR[tone])} />
      <div className="flex items-center justify-between gap-2">
        <p className="truncate text-xs font-medium text-muted-foreground">{label}</p>
        {Icon ? <Icon className="size-4 shrink-0 text-muted-foreground" /> : null}
      </div>
      <p className="tabular text-2xl font-semibold tracking-tight text-foreground">{value}</p>
      {detail ? <div className="text-xs leading-relaxed text-muted-foreground">{detail}</div> : null}
    </div>
  )
}

export function KpiGrid({ children, columns = 4 }: { children: React.ReactNode; columns?: 3 | 4 | 5 | 6 }) {
  const cols = {
    3: 'lg:grid-cols-3',
    4: 'lg:grid-cols-4',
    5: 'lg:grid-cols-5',
    6: 'lg:grid-cols-3 xl:grid-cols-6',
  }[columns]
  return <div className={cn('grid grid-cols-1 gap-3 sm:grid-cols-2', cols)}>{children}</div>
}

/* ------------------------------ Badges ------------------------------ */

const SEVERITY_STYLES: Record<Severity, string> = {
  critical: 'bg-sev-critical-soft text-sev-critical ring-sev-critical/20',
  high: 'bg-sev-high-soft text-sev-high ring-sev-high/20',
  medium: 'bg-sev-medium-soft text-sev-medium ring-sev-medium/20',
  low: 'bg-sev-low-soft text-sev-low ring-sev-low/20',
}

const SEVERITY_DOT: Record<Severity, string> = {
  critical: 'bg-sev-critical',
  high: 'bg-sev-high',
  medium: 'bg-sev-medium',
  low: 'bg-sev-low',
}

export function SeverityBadge({ severity }: { severity: Severity | null }) {
  if (!severity) return <span className="text-xs text-muted-foreground">—</span>
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset',
        SEVERITY_STYLES[severity],
      )}
    >
      <span aria-hidden="true" className={cn('size-1.5 rounded-full', SEVERITY_DOT[severity])} />
      {SEVERITY_LABELS[severity]}
    </span>
  )
}

export function Tag({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded bg-muted px-1.5 py-0.5 text-xs font-medium text-foreground/80',
        className,
      )}
    >
      {children}
    </span>
  )
}

export function CodeTag({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center rounded bg-secondary px-1.5 py-0.5 font-mono text-xs font-medium text-secondary-foreground">
      {children}
    </span>
  )
}

const QUALITY_COPY: Record<FieldQuality, { label: string; title: string }> = {
  approximate: { label: 'Approximate', title: 'Values read from a chart image in the source PDF; not exact.' },
  illustrative: { label: 'Illustrative', title: 'Source series is not legible; shape is a placeholder until the backend is connected.' },
  partial: { label: 'Partial', title: 'Only part of this dataset is visible in the source PDF.' },
}

export function QualityBadge({ quality }: { quality: FieldQuality }) {
  const copy = QUALITY_COPY[quality]
  return (
    <span
      title={copy.title}
      className="inline-flex items-center gap-1 rounded border border-dashed border-[#c1c9d2] px-1.5 py-px text-[11px] font-medium text-muted-foreground"
    >
      <Info aria-hidden="true" className="size-3" />
      {copy.label}
      <span className="sr-only">: {copy.title}</span>
    </span>
  )
}

export function TrendDelta({ delta, pct }: { delta: number; pct: number }) {
  const up = delta > 0
  const flat = delta === 0
  return (
    <span
      className={cn(
        'tabular inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium',
        flat ? 'bg-muted text-muted-foreground' : up ? 'bg-sev-critical-soft text-sev-critical' : 'bg-success-soft text-success',
      )}
    >
      {flat ? '±0' : up ? `▲ +${delta}` : `▼ ${delta}`} ({up ? '+' : ''}
      {pct}%)
    </span>
  )
}

/* ------------------------------ Callouts ------------------------------ */

export function Callout({
  children,
  tone = 'info',
  title,
}: {
  children: React.ReactNode
  tone?: 'info' | 'warning'
  title?: string
}) {
  const Icon = tone === 'warning' ? AlertTriangle : Info
  return (
    <div
      className={cn(
        'flex gap-3 rounded-lg border px-4 py-3 text-sm leading-relaxed',
        tone === 'warning'
          ? 'border-sev-high/25 bg-sev-high-soft text-foreground'
          : 'border-primary/20 bg-secondary text-foreground',
      )}
    >
      <Icon
        aria-hidden="true"
        className={cn('mt-0.5 size-4 shrink-0', tone === 'warning' ? 'text-sev-high' : 'text-primary')}
      />
      <div className="flex flex-col gap-0.5">
        {title ? <p className="font-semibold">{title}</p> : null}
        <div className="text-pretty text-foreground/80">{children}</div>
      </div>
    </div>
  )
}

/* ------------------------------ States ------------------------------ */

export function PageSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading…</span>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-24 rounded-lg bg-card" />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-72 rounded-lg bg-card" />
        <Skeleton className="h-72 rounded-lg bg-card" />
      </div>
      <Skeleton className="h-64 rounded-lg bg-card" />
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-3 rounded-lg border border-sev-critical/20 bg-card px-6 py-10 text-center"
    >
      <span className="flex size-10 items-center justify-center rounded-full bg-sev-critical-soft">
        <AlertTriangle aria-hidden="true" className="size-5 text-sev-critical" />
      </span>
      <div className="flex max-w-md flex-col gap-1">
        <p className="text-sm font-semibold text-foreground">Could not load this view</p>
        <p className="text-sm leading-relaxed text-muted-foreground">{message}</p>
      </div>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw aria-hidden="true" />
          Retry
        </Button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  className,
}: {
  title: string
  description: string
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center gap-2 px-6 py-10 text-center', className)}>
      <span className="flex size-10 items-center justify-center rounded-full bg-muted">
        <Inbox aria-hidden="true" className="size-5 text-muted-foreground" />
      </span>
      <p className="text-sm font-semibold text-foreground">{title}</p>
      <p className="max-w-md text-pretty text-sm leading-relaxed text-muted-foreground">{description}</p>
    </div>
  )
}

export function DefinitionItem({ label, value, sub }: { label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="text-sm font-semibold text-foreground">{value}</dd>
      {sub ? <dd className="text-xs leading-relaxed text-muted-foreground">{sub}</dd> : null}
    </div>
  )
}
