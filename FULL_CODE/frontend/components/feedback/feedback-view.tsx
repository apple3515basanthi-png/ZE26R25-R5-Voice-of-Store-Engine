'use client'

import { useDeferredValue, useState } from 'react'
import useSWR from 'swr'
import { CircleHelp, Gauge, MapPinned, MessagesSquare, Search } from 'lucide-react'
import { Input } from '@/components/ui/input'
import { NativeSelect } from '@/components/ui/native-select'
import { DataView } from '@/components/dashboard/data-view'
import { PaginationBar } from '@/components/dashboard/pagination-bar'
import { KpiCard, KpiGrid, PageHeader, Panel } from '@/components/dashboard/primitives'
import { getFeedback } from '@/lib/api/services'
import type { DataSource } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtInt } from '@/lib/format'
import { describeScope, useScope } from '@/lib/scope-context'
import { FeedbackTable } from './feedback-table'

const PAGE_LIMIT = 50

export function FeedbackView() {
  const { scope } = useScope()
  const { user, isRegionalManager, assignedRegion } = useAuth()
  const [source, setSource] = useState<DataSource>('live')
  const [search, setSearch] = useState('')
  const [actionable, setActionable] = useState<'all' | 'true' | 'false'>('all')
  const [offset, setOffset] = useState(0)
  const deferredSearch = useDeferredValue(search)

  const actionableParam = actionable === 'all' ? 'all' : actionable === 'true'

  const query = useSWR(
    ['feedback', user?.user_id, scope, source, deferredSearch, actionable, offset],
    () =>
      getFeedback(
        {
          region: scope.region,
          week_start: scope.week_start,
          store_id: scope.store_id,
          severity: scope.severity,
          channel: scope.channel,
          source,
          search: deferredSearch,
          actionable: actionableParam,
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
        title="Feedback Explorer"
        description={
          isRegionalManager
            ? `Search and inspect feedback resolved to ${assignedRegion}. Unresolved-store records are restricted to administrators.`
            : 'Search and inspect live_unscored and historical feedback records with provenance, policy-floored severity, and uncalibrated diagnostics.'
        }
      />

      <div className="grid grid-cols-1 gap-3 rounded-lg border border-border bg-card p-3 md:grid-cols-2 xl:grid-cols-[2fr_1fr_1fr]">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="fb-search" className="text-xs font-medium text-muted-foreground">Search text or feedback ID</label>
          <div className="relative">
            <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="fb-search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value)
                setOffset(0)
              }}
              placeholder="e.g. freezer, allergen, FB-…"
              className="h-8 pl-8"
            />
          </div>
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor="fb-source" className="text-xs font-medium text-muted-foreground">Source</label>
          <NativeSelect
            id="fb-source"
            value={source}
            onChange={(event) => {
              setSource(event.target.value as DataSource)
              setOffset(0)
            }}
            options={[
              { value: 'live', label: 'Live (default)' },
              { value: 'historical', label: 'Historical' },
              { value: 'all', label: 'All (hist wins)' },
            ]}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-1.5">
          <label htmlFor="fb-actionable" className="text-xs font-medium text-muted-foreground">Actionability</label>
          <NativeSelect
            id="fb-actionable"
            value={actionable}
            onChange={(event) => {
              setActionable(event.target.value as 'all' | 'true' | 'false')
              setOffset(0)
            }}
            options={[
              { value: 'all', label: 'All' },
              { value: 'true', label: 'Actionable' },
              { value: 'false', label: 'Not actionable' },
            ]}
          />
        </div>
      </div>

      <DataView query={query}>
        {(data) => {
          const inferred = data.items.filter((r) => ['exact_locality_name', 'inferred_exact_locality'].includes(r.store_id_provenance)).length
          const unresolved = data.items.filter((r) => !r.store_id_resolved).length
          const actionableCount = data.items.filter((r) => r.actionable).length
          return (
            <>
              <KpiGrid>
                <KpiCard label="Total matching" value={fmtInt(data.total)} icon={MessagesSquare} tone="primary" detail={describeScope(scope).split(' · ').slice(0, 2).join(' · ')} />
                <KpiCard label="Locality-inferred (page)" value={fmtInt(inferred)} icon={MapPinned} tone="high" detail="Exact unambiguous match" />
                <KpiCard label="Unresolved store (page)" value={fmtInt(unresolved)} icon={CircleHelp} tone="muted" detail={isRegionalManager ? 'Admin-only' : 'Retained without guessing'} />
                <KpiCard label="Actionable (page)" value={fmtInt(actionableCount)} icon={Gauge} tone="success" detail="Routable items on this page" />
              </KpiGrid>

              <Panel
                title="Feedback records"
                description={`Newest first · source=${source} · page limit=${data.limit} (max 100). Expand a row for text, routing action, and uncalibrated diagnostics.`}
                bodyClassName="flex flex-col p-0"
              >
                <FeedbackTable records={data.items} />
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
