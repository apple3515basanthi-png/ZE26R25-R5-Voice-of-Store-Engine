'use client'

import { usePathname } from 'next/navigation'
import { Lock, RotateCcw, SlidersHorizontal } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import { ALL } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtChannel, SEVERITY_LABELS } from '@/lib/format'
import { useScope } from '@/lib/scope-context'

const SCOPE_EXEMPT = ['/regional-briefs', '/model-performance', '/submit-feedback']

export function ScopeBar() {
  const pathname = usePathname()
  const { assignedRegion } = useAuth()
  const { scope, setScope, resetScope, stores, availableRegions, weeks, severities, channels, isScoped } = useScope()

  if (SCOPE_EXEMPT.some((path) => pathname.startsWith(path))) return null

  const filteredStores = stores.filter((store) => scope.region === ALL || store.region === scope.region)

  return (
    <div role="group" aria-label="Scope filters" className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-2 lg:px-6">
      <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        <SlidersHorizontal aria-hidden="true" className="size-3.5" />
        Scope
      </span>
      <label className="sr-only" htmlFor="scope-region">Region</label>
      <div className="relative flex items-center gap-1">
        <NativeSelect
          id="scope-region"
          containerClassName="w-44"
          value={assignedRegion ?? scope.region}
          disabled={Boolean(assignedRegion)}
          title={assignedRegion ? `Restricted to assigned region: ${assignedRegion}` : 'Filter by region'}
          onChange={(event) => setScope('region', event.target.value)}
          options={
            assignedRegion
              ? [{ value: assignedRegion, label: assignedRegion }]
              : [
                  { value: ALL, label: 'All regions' },
                  ...availableRegions.map((region) => ({ value: region, label: region })),
                ]
          }
        />
        {assignedRegion ? (
          <span title={`Region locked to ${assignedRegion}`} className="text-muted-foreground">
            <Lock aria-hidden="true" className="size-3.5" />
          </span>
        ) : null}
      </div>
      <label className="sr-only" htmlFor="scope-week">Reporting week (Monday)</label>
      <NativeSelect
        id="scope-week"
        containerClassName="w-44"
        value={scope.week_start}
        onChange={(event) => setScope('week_start', event.target.value)}
        options={[{ value: ALL, label: 'All weeks' }, ...weeks.map((week) => ({ value: week.week_start, label: week.label }))]}
      />
      <label className="sr-only" htmlFor="scope-store">Store</label>
      <NativeSelect
        id="scope-store"
        containerClassName="w-full sm:w-56"
        value={scope.store_id}
        onChange={(event) => setScope('store_id', event.target.value)}
        options={[
          { value: ALL, label: 'All stores' },
          ...filteredStores.map((store) => ({
            value: store.store_id,
            label: store.store_name ? `${store.store_id} · ${store.store_name}` : store.store_id,
          })),
        ]}
      />
      <label className="sr-only" htmlFor="scope-severity">Severity</label>
      <NativeSelect
        id="scope-severity"
        containerClassName="w-36"
        value={scope.severity}
        onChange={(event) => setScope('severity', event.target.value)}
        options={[
          { value: ALL, label: 'All severities' },
          ...severities.map((severity) => ({ value: severity, label: SEVERITY_LABELS[severity] })),
        ]}
      />
      <label className="sr-only" htmlFor="scope-channel">Channel</label>
      <NativeSelect
        id="scope-channel"
        containerClassName="w-40"
        value={scope.channel}
        onChange={(event) => setScope('channel', event.target.value)}
        options={[
          { value: ALL, label: 'All channels' },
          ...channels.map((channel) => ({ value: channel, label: fmtChannel(channel) })),
        ]}
      />
      {isScoped ? (
        <Button variant="ghost" size="sm" onClick={resetScope} className="text-muted-foreground">
          <RotateCcw aria-hidden="true" />
          Reset
        </Button>
      ) : null}
    </div>
  )
}
