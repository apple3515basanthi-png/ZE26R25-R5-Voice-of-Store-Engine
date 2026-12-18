'use client'

import { useState } from 'react'
import Link from 'next/link'
import useSWR from 'swr'
import { ArrowRight, BellRing, Gauge, MessagesSquare, ShieldAlert, Store, Wrench } from 'lucide-react'
import { NativeSelect } from '@/components/ui/native-select'
import { AlertsTable } from '@/components/dashboard/alerts-table'
import { DataView } from '@/components/dashboard/data-view'
import { Callout, EmptyState, KpiCard, KpiGrid, PageHeader, Panel } from '@/components/dashboard/primitives'
import { getOverview } from '@/lib/api/services'
import type { DataSource } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { fmtInt, fmtPct } from '@/lib/format'
import { describeScope, useScope } from '@/lib/scope-context'
import {
  AlertSummaryChart,
  DepartmentDistributionChart,
  RegionalIssuesChart,
  SeverityDistributionChart,
  TopCategoriesChart,
  WeeklyTrendChart,
} from './overview-charts'

export function OverviewView() {
  const { scope } = useScope()
  const { user } = useAuth()
  const [source, setSource] = useState<DataSource>('all')

  const query = useSWR(['overview', user?.user_id, scope, source], () =>
    getOverview({ ...scope, source }, user),
  )

  return (
    <>
      <PageHeader
        title="Executive Overview"
        description="Operational counts across historical organiser data and live_unscored feedback. Dashboard counts are distinct from model evaluation metrics."
        actions={
          <div className="flex items-center gap-2">
            <label htmlFor="overview-source" className="text-xs font-medium text-muted-foreground">Source</label>
            <NativeSelect
              id="overview-source"
              containerClassName="w-40"
              value={source}
              onChange={(event) => setSource(event.target.value as DataSource)}
              options={[
                { value: 'all', label: 'All (hist + live)' },
                { value: 'historical', label: 'Historical only' },
                { value: 'live', label: 'Live only' },
              ]}
            />
          </div>
        }
      />
      <DataView query={query}>
        {(data) => {
          const q = data.field_quality ?? {}
          const opsShare = data.total_feedback > 0 ? (data.operational_issues / data.total_feedback) * 100 : 0
          const actShare = data.operational_issues > 0 ? (data.actionable_feedback / data.operational_issues) * 100 : 0
          const hcShare = data.total_feedback > 0 ? (data.high_critical_feedback / data.total_feedback) * 100 : 0
          return (
            <>
              <p className="rounded-md border border-border bg-card px-3 py-2 text-xs leading-relaxed text-muted-foreground">
                <span className="font-medium text-foreground">Active scope</span> · {describeScope(scope)} · Source:{' '}
                <span className="font-mono text-foreground">{source}</span>
                {data.source_counts ? (
                  <>
                    {' '}({fmtInt(data.source_counts.historical)} historical · {fmtInt(data.source_counts.live)} live_unscored)
                  </>
                ) : null}
                {' · '}Evaluation scope: <span className="font-mono text-foreground">{data.evaluation_scope}</span>
              </p>

              <KpiGrid columns={6}>
                <KpiCard label="Total feedback" value={fmtInt(data.total_feedback)} icon={MessagesSquare} tone="primary" detail={`${fmtInt(data.unresolved_feedback)} unresolved store`} />
                <KpiCard label="Operational issues" value={fmtInt(data.operational_issues)} icon={Wrench} detail={`${fmtPct(opsShare)} of stream`} />
                <KpiCard label="Actionable feedback" value={fmtInt(data.actionable_feedback)} icon={Gauge} tone="success" detail={`${fmtPct(actShare)} of operational`} />
                <KpiCard label="High / critical" value={fmtInt(data.high_critical_feedback)} icon={ShieldAlert} tone="critical" detail={`${fmtPct(hcShare)} (policy floors)`} />
                <KpiCard label="Emerging alerts" value={fmtInt(data.emerging_alerts)} icon={BellRing} tone="high" detail="Causal historical flags" />
                <KpiCard label="Affected stores" value={fmtInt(data.affected_stores)} icon={Store} detail="Resolved stores in scope" />
              </KpiGrid>

              <Callout title="Evaluation scope disclosure">
                Overview counts reflect filtered records (<code className="font-mono">{data.evaluation_scope}</code>) and are not model evaluation scores. Live feedback (<code className="font-mono">live_unscored</code>) never alters historical alert flags, regional briefs, or saved validation snapshots.{' '}
                <Link href="/model-performance" className="inline-flex items-center gap-1 font-medium text-primary-strong hover:underline">
                  View validated evidence <ArrowRight aria-hidden="true" className="size-3.5" />
                </Link>
              </Callout>

              <div className="grid gap-4 xl:grid-cols-5">
                <Panel className="xl:col-span-3" title="Weekly feedback & operational issue trends" description="Records per Monday reporting week" quality={q.weekly_trend}>
                  {data.weekly_trend && data.weekly_trend.length > 0 ? (
                    <WeeklyTrendChart data={data.weekly_trend} />
                  ) : (
                    <EmptyState title="No weekly trend series" description="No weekly trend points were returned for this source/filter combination." />
                  )}
                </Panel>
                <Panel className="xl:col-span-2" title="Severity distribution" description="Policy-floored severity across records" quality={q.severity_distribution}>
                  {data.severity_distribution && data.severity_distribution.length > 0 ? (
                    <SeverityDistributionChart data={data.severity_distribution} />
                  ) : (
                    <EmptyState title="No severity breakdown" description="No severity distribution series was returned for this source/filter combination." />
                  )}
                </Panel>
              </div>

              <div className="grid gap-4 xl:grid-cols-2">
                <Panel title="Regional issue comparison" description="Issue scope by region" quality={q.regional_issues}>
                  {data.regional_issues && data.regional_issues.length > 0 ? (
                    <RegionalIssuesChart data={data.regional_issues} />
                  ) : (
                    <EmptyState title="No regional series" description="No regional comparison series was returned for this source/filter combination." />
                  )}
                </Panel>
                <Panel title="Top operational issue categories" description="Operational records by issue code" quality={q.top_categories}>
                  {data.top_categories && data.top_categories.length > 0 ? (
                    <TopCategoriesChart data={data.top_categories} />
                  ) : (
                    <EmptyState title="No category series" description="No top-category series was returned for this source/filter combination." />
                  )}
                </Panel>
              </div>

              <div className="grid gap-4 xl:grid-cols-2">
                <Panel title="Responsible department distribution" description="Assigned records vs actionable tasks" quality={q.department_distribution}>
                  {data.department_distribution && data.department_distribution.length > 0 ? (
                    <DepartmentDistributionChart data={data.department_distribution} />
                  ) : (
                    <EmptyState title="No department series" description="No department distribution series was returned for this source/filter combination." />
                  )}
                </Panel>
                <Panel title="Causal emerging alert summary" description="Alerts by owning department and severity" quality={q.alert_summary}>
                  {data.alert_summary && data.alert_summary.length > 0 ? (
                    <AlertSummaryChart data={data.alert_summary} />
                  ) : (
                    <EmptyState title="No alert summary series" description="No alert summary breakdown was returned for this source/filter combination." />
                  )}
                </Panel>
              </div>

              {data.recent_alerts ? (
                <Panel
                  title="Recent causal emerging alerts"
                  description="Historical alerts in active scope. Confidence is a heuristic score, not a calibrated probability."
                  quality={q.recent_alerts}
                  bodyClassName="p-0"
                  actions={
                    <Link href="/emerging-issues" className="inline-flex items-center gap-1 text-xs font-medium text-primary-strong hover:underline">
                      All alerts <ArrowRight aria-hidden="true" className="size-3.5" />
                    </Link>
                  }
                >
                  <AlertsTable alerts={data.recent_alerts} />
                </Panel>
              ) : null}
            </>
          )
        }}
      </DataView>
    </>
  )
}
