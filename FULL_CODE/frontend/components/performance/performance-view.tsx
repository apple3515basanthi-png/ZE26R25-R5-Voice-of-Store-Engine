'use client'

import useSWR from 'swr'
import { Clock, FlaskConical, HelpCircle, ShieldCheck } from 'lucide-react'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { DataView } from '@/components/dashboard/data-view'
import { Callout, KpiCard, KpiGrid, PageHeader, Panel } from '@/components/dashboard/primitives'
import { getModelPerformance } from '@/lib/api/services'
import { BaselineVsFinalChart, FoldProgressionChart, type BaselineBarRow, type FoldLineRow } from './performance-charts'

function asNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value.trim().length > 0 ? value : null
}

function formatPctFromUnit(value: unknown, digits = 2): string {
  const n = asNumber(value)
  if (n === null) return '—'
  return n <= 1 ? `${(n * 100).toFixed(digits)}%` : `${n.toFixed(digits)}%`
}

function renderValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : value.toFixed(4)
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}

export function PerformanceView() {
  const query = useSWR('model-performance', getModelPerformance)

  return (
    <>
      <PageHeader
        title="Model Performance & Validation Evidence"
        description="Provenance-labelled snapshot separating temporal OOF, official public causal submission, historical full-public in-sample experiment, public incident detection, and unknown hidden-test performance."
      />
      <DataView query={query}>
        {(data) => {
          const oof = data.temporal_oof ?? {}
          const causal = data.official_public_causal ?? {}
          const inSample = data.full_public_in_sample ?? {}
          const incident = data.public_incident_detection ?? {}

          const baselineRows: BaselineBarRow[] = data.baseline_comparison
            .map((row) => {
              const metric = asString(row.metric)
              const baseline = asNumber(row.baseline)
              const final = asNumber(row.final)
              if (!metric || baseline === null || final === null || baseline > 1 || final > 1) return null
              return { metric, baseline, final }
            })
            .filter((row): row is BaselineBarRow => row !== null)

          const rawFolds = Array.isArray(oof.folds) ? (oof.folds as Array<Record<string, unknown>>) : []
          const foldChartRows: FoldLineRow[] = rawFolds
            .map((row) => {
              const fold = asString(row.fold)
              const final_combined = asNumber(row.final_combined)
              const issue_macro_f1 = asNumber(row.issue_macro_f1)
              const severity_weighted_f1 = asNumber(row.severity_weighted_f1)
              const actionability_f1 = asNumber(row.actionability_f1)
              if (!fold || final_combined === null || issue_macro_f1 === null || severity_weighted_f1 === null || actionability_f1 === null) {
                return null
              }
              return { fold, final_combined, issue_macro_f1, severity_weighted_f1, actionability_f1 }
            })
            .filter((row): row is FoldLineRow => row !== null)

          const rawDetectors = Array.isArray(incident.detectors)
            ? (incident.detectors as Array<Record<string, unknown>>)
            : []

          return (
            <>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-border bg-card px-3 py-2 text-xs text-muted-foreground">
                <span><span className="font-medium text-foreground">Provenance:</span> {data.provenance}</span>
                <span>Freshly computed: <span className="font-mono text-foreground">{String(data.freshly_computed)}</span></span>
                <span>Snapshot matches current submission: <span className="font-mono text-foreground">{String(data.snapshot_matches_current_submission)}</span></span>
                <span>Hidden test: <span className="font-mono font-semibold text-sev-high">{data.hidden_test}</span></span>
              </div>

              <KpiGrid>
                <KpiCard
                  label="Temporal OOF combined"
                  value={formatPctFromUnit(oof.combined_classification)}
                  icon={FlaskConical}
                  tone="primary"
                  detail={asString(oof.scope) ?? 'Expanding-window temporal OOF'}
                />
                <KpiCard
                  label="Official public causal"
                  value={formatPctFromUnit(causal.primary)}
                  icon={ShieldCheck}
                  tone="success"
                  detail={`Cls ${formatPctFromUnit(causal.classification)} · Lead ${renderValue(causal.lead)}`}
                />
                <KpiCard
                  label="Public incident lead (EX-1)"
                  value={asNumber(incident.lead_weeks) !== null ? `+${incident.lead_weeks} weeks` : renderValue(incident.lead_weeks)}
                  icon={Clock}
                  tone="high"
                  detail={`${asString(incident.first_valid_flag) ? `First valid flag ${incident.first_valid_flag}` : 'Single public worked incident'} · Lead score ${renderValue(incident.lead_score)}`}
                />
                <KpiCard
                  label="Hidden-test performance"
                  value={data.hidden_test.toUpperCase()}
                  icon={HelpCircle}
                  tone="muted"
                  detail="Weeks 14–26 labels held by organisers"
                />
              </KpiGrid>

              <Callout tone="warning" title="Scope separation">
                Historical full-public in-sample experiment (classification {formatPctFromUnit(inSample.classification)}, primary {formatPctFromUnit(inSample.primary)}) is <strong>not</strong> the current submission score and must never be conflated with temporal OOF or causal public evaluation. Live feedback (<code className="font-mono">live_unscored</code>) is never included in these metrics.
              </Callout>

              <div className="grid gap-4 xl:grid-cols-2">
                <Panel title="Temporal OOF snapshot" description={asString(oof.scope) ?? 'Saved metrics'}>
                  <KeyValueList data={oof} exclude={['folds']} />
                </Panel>
                <Panel title="Official public causal evaluation" description={asString(causal.scope) ?? 'Official evaluator'}>
                  <KeyValueList data={causal} />
                </Panel>
              </div>

              {baselineRows.length > 0 || foldChartRows.length > 0 ? (
                <div className="grid gap-4 xl:grid-cols-2">
                  {baselineRows.length > 0 ? (
                    <Panel title="Baseline vs final system" description="Normalized 0–1 metrics from evaluation snapshot">
                      <BaselineVsFinalChart data={baselineRows} />
                    </Panel>
                  ) : null}
                  {foldChartRows.length > 0 ? (
                    <Panel title="Fold-level temporal OOF progression" description="Expanding-window folds">
                      <FoldProgressionChart data={foldChartRows} />
                    </Panel>
                  ) : null}
                </div>
              ) : null}

              {data.baseline_comparison.length > 0 ? (
                <Panel title="Baseline comparison table" bodyClassName="p-0">
                  <div className="overflow-x-auto">
                    <Table className="text-[13px]">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <TableHead className="h-9 text-xs">Metric</TableHead>
                          <TableHead className="h-9 text-xs">Scope</TableHead>
                          <TableHead className="h-9 text-right text-xs">Baseline</TableHead>
                          <TableHead className="h-9 text-right text-xs">Final</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {data.baseline_comparison.map((row, index) => (
                          <TableRow key={asString(row.metric) ?? index}>
                            <TableCell className="whitespace-normal py-2 font-medium">{renderValue(row.metric)}</TableCell>
                            <TableCell className="whitespace-normal py-2 text-xs text-muted-foreground">{renderValue(row.scope)}</TableCell>
                            <TableCell className="tabular py-2 text-right font-mono text-xs text-muted-foreground">{renderValue(row.baseline)}</TableCell>
                            <TableCell className="tabular py-2 text-right font-mono text-xs font-semibold text-primary-strong">{renderValue(row.final)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </Panel>
              ) : null}

              {rawDetectors.length > 0 ? (
                <Panel title="Public incident detection comparison" description={asString(incident.incident) ?? undefined} bodyClassName="p-0">
                  <div className="overflow-x-auto">
                    <Table className="text-[13px]">
                      <TableHeader>
                        <TableRow className="hover:bg-transparent">
                          <TableHead className="h-9 text-xs">Detector</TableHead>
                          <TableHead className="h-9 text-xs">First valid flag</TableHead>
                          <TableHead className="h-9 text-xs">Lead vs naive</TableHead>
                          <TableHead className="h-9 text-right text-xs">Lead score</TableHead>
                          <TableHead className="h-9 text-xs">Scored flags</TableHead>
                          <TableHead className="h-9 text-right text-xs">Flood factor</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {rawDetectors.map((row, index) => (
                          <TableRow key={asString(row.detector) ?? index}>
                            <TableCell className="py-2 font-medium">{renderValue(row.detector)}</TableCell>
                            <TableCell className="tabular py-2 font-mono text-xs">{renderValue(row.first_valid_flag)}</TableCell>
                            <TableCell className="py-2 text-xs">{renderValue(row.lead_vs_naive)}</TableCell>
                            <TableCell className="tabular py-2 text-right font-mono text-xs">{renderValue(row.lead_score)}</TableCell>
                            <TableCell className="py-2 text-xs">{renderValue(row.scored_half_valid_flags)}</TableCell>
                            <TableCell className="tabular py-2 text-right font-mono text-xs">{renderValue(row.flood_factor)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                </Panel>
              ) : null}

              <Panel title="Historical full-public in-sample experiment (separate from submission)">
                <KeyValueList data={inSample} />
              </Panel>

              {data.limitations.length > 0 ? (
                <Panel title="Limitations & scope disclosures" bodyClassName="p-0">
                  <ul className="divide-y divide-border">
                    {data.limitations.map((item, index) => {
                      if (typeof item === 'string') {
                        return (
                          <li key={index} className="px-4 py-3 text-sm leading-relaxed text-muted-foreground">
                            {item}
                          </li>
                        )
                      }
                      return (
                        <li key={item.title ?? index} className="flex flex-col gap-1 px-4 py-3">
                          {item.title ? <p className="text-sm font-semibold text-foreground">{item.title}</p> : null}
                          {item.body ? <p className="text-pretty text-sm leading-relaxed text-muted-foreground">{item.body}</p> : null}
                        </li>
                      )
                    })}
                  </ul>
                </Panel>
              ) : null}
            </>
          )
        }}
      </DataView>
    </>
  )
}

function KeyValueList({ data, exclude = [] }: { data: Record<string, unknown>; exclude?: string[] }) {
  const entries = Object.entries(data).filter(([key]) => !exclude.includes(key))
  if (entries.length === 0) return <p className="text-xs text-muted-foreground">No fields reported in snapshot.</p>
  return (
    <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      {entries.map(([key, value]) => (
        <div key={key} className="rounded-md bg-muted/50 px-3 py-2">
          <dt className="font-mono text-[11px] text-muted-foreground">{key}</dt>
          <dd className="tabular mt-0.5 break-words text-sm font-medium text-foreground">{renderValue(value)}</dd>
        </div>
      ))}
    </dl>
  )
}
