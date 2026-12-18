'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { BellRing, Gauge, ShieldAlert, Store } from 'lucide-react'
import { NativeSelect } from '@/components/ui/native-select'
import { AlertsTable, alertKey } from '@/components/dashboard/alerts-table'
import { DataView } from '@/components/dashboard/data-view'
import { PaginationBar } from '@/components/dashboard/pagination-bar'
import { Callout, EmptyState, KpiCard, KpiGrid, PageHeader, Panel } from '@/components/dashboard/primitives'
import { getEmergingIssues } from '@/lib/api/services'
import type { DataSource, EmergingIssueItem } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtInt } from '@/lib/format'
import { describeScope, useScope } from '@/lib/scope-context'
import { AlertBudgetChart } from './emerging-charts'
import { AlertDrillDown } from './alert-drill-down'

const PAGE_LIMIT = 50

export function EmergingView() {
  const { scope } = useScope()
  const { user } = useAuth()
  const [source, setSource] = useState<DataSource>('historical')
  const [offset, setOffset] = useState(0)
  const [selectedKey, setSelectedKey] = useState<string | null>(null)

  const query = useSWR(['emerging', user?.user_id, scope, source, offset], () =>
    getEmergingIssues({ ...scope, source, limit: PAGE_LIMIT, offset }, user),
  )

  return (
    <>
      <PageHeader
        title="Emerging Issues"
        description="Causal early-warning alerts from the historical hierarchical beta-binomial detector. Live feedback (live_unscored) never creates emerging alert flags."
        actions={
          <div className="flex items-center gap-2">
            <label htmlFor="emerging-source" className="text-xs font-medium text-muted-foreground">Source</label>
            <NativeSelect
              id="emerging-source"
              containerClassName="w-40"
              value={source}
              onChange={(event) => {
                setSource(event.target.value as DataSource)
                setOffset(0)
                setSelectedKey(null)
              }}
              options={[
                { value: 'historical', label: 'Historical (default)' },
                { value: 'all', label: 'All (hist + live)' },
                { value: 'live', label: 'Live only (empty)' },
              ]}
            />
          </div>
        }
      />
      <DataView query={query}>
        {(data) => {
          const items = data.items
          const activeAlert: EmergingIssueItem | undefined =
            items.find((item) => alertKey(item) === selectedKey) ?? items[0]
          const activeKey = activeAlert ? alertKey(activeAlert) : undefined
          const highCriticalCount = items.filter(
            (item) => item.effective_severity === 'high' || item.effective_severity === 'critical',
          ).length
          const meanConfidence =
            items.length > 0
              ? items.reduce((sum, item) => sum + item.confidence, 0) / items.length
              : 0
          const storesFlagged = new Set(items.map((item) => item.store_id)).size
          const q = data.field_quality ?? {}

          return (
            <>
              <KpiGrid>
                <KpiCard label="Total alerts in scope" value={fmtInt(data.total)} icon={BellRing} tone="primary" detail="Causal as-of store spikes" />
                <KpiCard label="High / critical (page)" value={fmtInt(highCriticalCount)} icon={ShieldAlert} tone="critical" detail="Policy floors enforced" />
                <KpiCard label="Mean heuristic (page)" value={meanConfidence.toFixed(3)} icon={Gauge} tone="high" detail="Heuristic score — NOT probability" />
                <KpiCard label="Stores flagged (page)" value={fmtInt(storesFlagged)} icon={Store} tone="success" detail={describeScope(scope).split(' · ').slice(0, 2).join(' · ')} />
              </KpiGrid>

              {source === 'live' ? (
                <Panel title="Live feedback does not generate emerging flags">
                  <EmptyState
                    title="0 live emerging alerts"
                    description="Per the backend contract, live feedback is marked live_unscored and is excluded from causal emerging-issue detection. Switch Source to Historical to inspect published alerts."
                  />
                </Panel>
              ) : (
                <div className="grid gap-4 xl:grid-cols-5">
                  <Panel
                    className="xl:col-span-2"
                    title="Alert queue"
                    description={`Showing ${items.length} of ${fmtInt(data.total)} alerts. Select one to inspect.`}
                    quality={q.items}
                    bodyClassName="flex flex-col p-0"
                  >
                    <AlertsTable
                      alerts={items}
                      selectedKey={activeKey}
                      onSelect={(alert) => setSelectedKey(alertKey(alert))}
                      compact
                    />
                    <PaginationBar
                      limit={data.limit}
                      offset={data.offset}
                      total={data.total}
                      nextOffset={data.next_offset}
                      itemCount={items.length}
                      onChangeOffset={(next) => {
                        setOffset(next)
                        setSelectedKey(null)
                      }}
                    />
                  </Panel>
                  <div className="xl:col-span-3">
                    {activeAlert ? (
                      <AlertDrillDown alert={activeAlert} />
                    ) : (
                      <Panel title="Alert drill-down">
                        <EmptyState title="No alert selected" description="Adjust filters to view emerging alerts in scope." />
                      </Panel>
                    )}
                  </div>
                </div>
              )}

              {data.budget && data.budget.length > 0 ? (
                <Panel
                  title="Weekly alert budget & candidate pool saturation"
                  description={`Evidence-qualified candidates vs selected alerts (cap = ${data.alert_cap_per_week ?? 3}/week)`}
                  quality={q.budget}
                  bodyClassName="flex flex-col gap-4"
                >
                  <AlertBudgetChart data={data.budget} />
                  {data.cap_compliance_note ? <Callout>{data.cap_compliance_note}</Callout> : null}
                </Panel>
              ) : null}
            </>
          )
        }}
      </DataView>
    </>
  )
}
