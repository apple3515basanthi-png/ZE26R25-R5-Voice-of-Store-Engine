'use client'

import { useState } from 'react'
import useSWR from 'swr'
import { BellRing, ClipboardList, Download, ExternalLink, Lock, MessagesSquare, Printer, ShieldAlert, Wrench } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { NativeSelect } from '@/components/ui/native-select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { DataView } from '@/components/dashboard/data-view'
import { PaginationBar } from '@/components/dashboard/pagination-bar'
import { Callout, EmptyState, KpiCard, KpiGrid, PageHeader, Panel, Tag } from '@/components/dashboard/primitives'
import { apiConfig } from '@/lib/api/client'
import { getBriefAssetUrl, getWeeklyBriefs } from '@/lib/api/services'
import { ALL, UNRESOLVED_REGION, type WeeklyBriefItem } from '@/lib/api/types'
import { useAuth } from '@/lib/auth-context'
import { buildBriefHtml, downloadHtml } from '@/lib/brief-export'
import { useScope } from '@/lib/scope-context'
import { BriefIssueCard } from './brief-issue-card'
import { BriefPrintSheet } from './brief-print-sheet'

const PAGE_LIMIT = 50

export function BriefsView() {
  const { availableRegions, weeks } = useScope()
  const { user, assignedRegion } = useAuth()
  const [region, setRegion] = useState<string>(assignedRegion ?? 'Central')
  const [weekStart, setWeekStart] = useState<string>(ALL)
  const [offset, setOffset] = useState(0)
  const [selectedBriefId, setSelectedBriefId] = useState<string | null>(null)

  const effectiveRegion = assignedRegion ?? region
  const selectableRegions = availableRegions.filter((item) => item !== UNRESOLVED_REGION)

  const query = useSWR(
    ['weekly-briefs', user?.user_id, effectiveRegion, weekStart, offset],
    () =>
      getWeeklyBriefs(
        {
          region: effectiveRegion === ALL ? undefined : effectiveRegion,
          week_start: weekStart === ALL ? undefined : weekStart,
          limit: PAGE_LIMIT,
          offset,
        },
        user,
      ),
  )

  return (
    <>
      <PageHeader
        title="Regional Weekly Briefs"
        description="Published regional operations briefs served from GET /v1/weekly-briefs. Live feedback (live_unscored) does not modify generated briefs."
      />

      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-border bg-card p-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="brief-region" className="flex items-center gap-1 text-xs font-medium text-muted-foreground">
            Region
            {assignedRegion ? <Lock aria-hidden="true" className="size-3" /> : null}
          </label>
          <NativeSelect
            id="brief-region"
            containerClassName="w-44"
            value={effectiveRegion}
            disabled={Boolean(assignedRegion)}
            onChange={(event) => {
              setRegion(event.target.value)
              setOffset(0)
              setSelectedBriefId(null)
            }}
            options={
              assignedRegion
                ? [{ value: assignedRegion, label: assignedRegion }]
                : [{ value: ALL, label: 'All regions' }, ...selectableRegions.map((item) => ({ value: item, label: item }))]
            }
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="brief-week" className="text-xs font-medium text-muted-foreground">Reporting week (Monday)</label>
          <NativeSelect
            id="brief-week"
            containerClassName="w-52"
            value={weekStart}
            onChange={(event) => {
              setWeekStart(event.target.value)
              setOffset(0)
              setSelectedBriefId(null)
            }}
            options={[{ value: ALL, label: 'All weeks' }, ...weeks.map((item) => ({ value: item.week_start, label: item.label }))]}
          />
        </div>
      </div>

      <DataView query={query}>
        {(data) => {
          const items = data.items
          const activeBrief: WeeklyBriefItem | undefined =
            items.find((item) => item.brief_id === selectedBriefId) ?? items[0]

          if (items.length === 0) {
            return (
              <Panel title="No briefs found">
                <EmptyState
                  title="No briefs match the selected region/week"
                  description="Generated briefs load from GET /v1/weekly-briefs when connected to the backend. In mock mode, Central and East W26 (2026-09-21) are provided."
                />
              </Panel>
            )
          }

          return (
            <>
              <Panel
                title={`Available briefs (${data.total})`}
                description="Select a generated regional brief to preview or download."
                bodyClassName="flex flex-col p-0"
              >
                <ul className="divide-y divide-border">
                  {items.map((brief) => {
                    const selected = brief.brief_id === activeBrief?.brief_id
                    return (
                      <li key={brief.brief_id} className={selected ? 'bg-secondary/60 px-4 py-3' : 'px-4 py-3'}>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <button
                            type="button"
                            onClick={() => setSelectedBriefId(brief.brief_id)}
                            className="flex min-w-0 flex-1 flex-col gap-0.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
                          >
                            <span className="flex flex-wrap items-center gap-2 text-sm font-semibold text-foreground">
                              {brief.region} · {brief.week_start}
                              {brief.is_quiet_week ? <Tag>Quiet week</Tag> : null}
                            </span>
                            <span className="text-xs text-muted-foreground">{brief.summary}</span>
                          </button>
                          <div className="flex shrink-0 items-center gap-2">
                            {apiConfig.useMock ? (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => downloadHtml(`brief-${brief.region.toLowerCase()}-${brief.week_start}.html`, buildBriefHtml(brief))}
                              >
                                <Download aria-hidden="true" />
                                Download HTML (mock)
                              </Button>
                            ) : (
                              <>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  render={<a href={getBriefAssetUrl(brief.preview_url)} target="_blank" rel="noopener noreferrer" />}
                                  nativeButton={false}
                                >
                                  <ExternalLink aria-hidden="true" />
                                  Preview HTML
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  render={<a href={getBriefAssetUrl(brief.download_url)} />}
                                  nativeButton={false}
                                >
                                  <Download aria-hidden="true" />
                                  Download
                                </Button>
                              </>
                            )}
                          </div>
                        </div>
                      </li>
                    )
                  })}
                </ul>
                <PaginationBar
                  limit={data.limit}
                  offset={data.offset}
                  total={data.total}
                  nextOffset={data.next_offset}
                  itemCount={items.length}
                  onChangeOffset={setOffset}
                />
              </Panel>

              {activeBrief ? (
                <>
                  {activeBrief.stats ? (
                    <KpiGrid columns={5}>
                      <KpiCard label="Unique region feedback" value={String(activeBrief.stats.unique_feedback)} icon={MessagesSquare} tone="primary" detail={`${activeBrief.stats.raw_feedback} raw · ${activeBrief.stats.stores} stores`} />
                      <KpiCard
                        label="Operational issues"
                        value={String(activeBrief.stats.operational_issues)}
                        icon={Wrench}
                        tone="high"
                        detail={<span className="text-success">{activeBrief.stats.wow_delta !== null && activeBrief.stats.wow_pct !== null
                          ? `▼ ${activeBrief.stats.wow_delta} (${activeBrief.stats.wow_pct}%) WoW`
                          : activeBrief.stats.wow_label ?? 'No prior-week comparison'}</span>}
                      />
                      <KpiCard label="Actionable items" value={String(activeBrief.stats.actionable_items)} icon={ClipboardList} tone="success" detail={`${activeBrief.stats.categories} categories`} />
                      <KpiCard label="High / critical" value={String(activeBrief.stats.high_critical)} icon={ShieldAlert} tone="critical" detail="Policy floors enforced" />
                      <KpiCard label="Causal emerging alerts" value={String(activeBrief.stats.causal_emerging_alerts)} icon={BellRing} tone="high" detail={activeBrief.week_start} />
                    </KpiGrid>
                  ) : null}

                  <Tabs defaultValue="structured" className="gap-4">
                    <TabsList>
                      <TabsTrigger value="structured">Summary &amp; issues</TabsTrigger>
                      <TabsTrigger value="print">A4 print preview</TabsTrigger>
                    </TabsList>
                    <TabsContent value="structured" className="flex flex-col gap-3">
                      {activeBrief.top_issues && activeBrief.top_issues.length > 0 ? (
                        <ol className="flex flex-col gap-3">
                          {activeBrief.top_issues.map((issue) => (
                            <BriefIssueCard
                              key={issue.issue_type_id}
                              issue={issue}
                              previousWeek={activeBrief.week_number ? activeBrief.week_number - 1 : undefined}
                            />
                          ))}
                        </ol>
                      ) : (
                        <Panel title={`${activeBrief.region} · ${activeBrief.week_start}`}>
                          <p className="text-sm leading-relaxed text-foreground">{activeBrief.summary}</p>
                        </Panel>
                      )}
                      {activeBrief.stats ? (
                        <Callout title="Precision & scope">
                          {activeBrief.stats.precision_note} Unresolved-store chain records: {activeBrief.stats.unresolved_chain_records} unique (reported separately, excluded from region totals).
                        </Callout>
                      ) : null}
                    </TabsContent>
                    <TabsContent value="print" className="flex flex-col items-center gap-3">
                      <Button variant="outline" size="sm" onClick={() => window.print()} className="self-end">
                        <Printer aria-hidden="true" />
                        Print
                      </Button>
                      <BriefPrintSheet brief={activeBrief} />
                    </TabsContent>
                  </Tabs>
                </>
              ) : null}
            </>
          )
        }}
      </DataView>
    </>
  )
}
