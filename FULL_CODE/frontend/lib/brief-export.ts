import type { WeeklyBriefItem } from '@/lib/api/types'
import { fmtEscalation } from '@/lib/format'

const escapeHtml = (value: string) =>
  value.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] ?? char)

/** Builds a self-contained, A4 print-ready HTML document for mock/offline export. */
export function buildBriefHtml(brief: WeeklyBriefItem) {
  const s = brief.stats
  const issues = (brief.top_issues ?? [])
    .map(
      (issue) => `
    <section class="issue ${issue.severity}">
      <h3>#${issue.rank} ${issue.issue_type_id} — ${escapeHtml(issue.issue_type)}${issue.causal_emerging_alert ? ' <span class="flag">Causal emerging alert</span>' : ''}</h3>
      <p class="meta">${issue.severity.toUpperCase()} · ${escapeHtml(issue.owner_function)} · ${escapeHtml(fmtEscalation(issue.escalation_level))}</p>
      <p class="meta">Volume ${issue.unique_volume} unique (${issue.raw_volume} raw) · Trend ${issue.trend_delta !== null && issue.trend_pct !== null ? `${issue.trend_delta >= 0 ? '+' : ''}${issue.trend_delta} (${issue.trend_pct}%)` : escapeHtml(issue.trend_label ?? 'No prior-week comparison')} · Actionable ${issue.actionable}/${issue.actionable_total}</p>
      <p class="meta">Stores (${issue.affected_stores_count}): ${issue.stores.map((store) => `${store.store_id} (${escapeHtml(store.store_name)})`).join(', ')}</p>
      <p><strong>Recommended action:</strong> ${escapeHtml(issue.recommended_action)} <em>${escapeHtml(issue.suggested_response_target)}</em></p>
      ${issue.quotes.map((quote) => `<blockquote><code>${quote.feedback_id}</code> (${quote.store_id}, ${escapeHtml(quote.channel)}, ${quote.severity}): “${escapeHtml(quote.text)}”</blockquote>`).join('')}
    </section>`,
    )
    .join('')

  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Regional Weekly Brief — ${escapeHtml(brief.region)} ${escapeHtml(brief.week_start)}</title>
<style>
@page { size: A4; margin: 14mm; }
body { font-family: Inter, system-ui, sans-serif; color: #0F172A; font-size: 10.5px; line-height: 1.45; margin: 0; }
h1 { font-size: 17px; margin: 0 0 2px; } h2 { font-size: 12px; color: #475569; font-weight: 500; margin: 0 0 10px; }
.kpis { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin-bottom: 10px; }
.kpi { border: 1px solid #E2E8F0; border-radius: 4px; padding: 6px; } .kpi b { display: block; font-size: 15px; color: #134E4A; }
.issue { border: 1px solid #E2E8F0; border-left: 3px solid #0D9488; border-radius: 4px; padding: 6px 8px; margin-bottom: 6px; page-break-inside: avoid; }
.issue.critical { border-left-color: #c0123c; } .issue.high { border-left-color: #b45309; }
h3 { font-size: 11.5px; margin: 0 0 2px; } .meta { color: #475569; margin: 0 0 2px; } p { margin: 2px 0; }
blockquote { margin: 3px 0 0; padding-left: 6px; border-left: 2px solid #E2E8F0; color: #334155; }
.flag { background: #fde8ec; color: #c0123c; font-size: 9px; padding: 1px 4px; border-radius: 3px; }
footer { margin-top: 8px; color: #5b6b7f; font-size: 9.5px; }
</style></head><body>
<h1>Regional Weekly Brief — ${escapeHtml(brief.region)}</h1>
<h2>${brief.week_number ? `Week ${brief.week_number}: ` : ''}${escapeHtml(brief.week_start)}${brief.week_end ? ` to ${escapeHtml(brief.week_end)}` : ''} · Saffron Retail Group · Voice-of-Store Intelligence Engine</h2>
${
  s
    ? `<div class="kpis">
<div class="kpi">Unique region feedback<b>${s.unique_feedback}</b>${s.raw_feedback} raw · ${s.stores} stores</div>
<div class="kpi">Operational issues<b>${s.operational_issues}</b>${s.wow_delta} (${s.wow_pct}%) WoW</div>
<div class="kpi">Actionable items<b>${s.actionable_items}</b>${s.categories} categories</div>
<div class="kpi">High / critical<b>${s.high_critical}</b>Policy floors enforced</div>
<div class="kpi">Causal emerging alerts<b>${s.causal_emerging_alerts}</b>${escapeHtml(brief.week_start)}</div>
</div>`
    : `<p>${escapeHtml(brief.summary)}</p>`
}
${issues}
${s ? `<footer>${escapeHtml(s.precision_note)} Unresolved-store chain records: ${s.unresolved_chain_records} unique (excluded from region totals).</footer>` : ''}
</body></html>`
}

export function downloadHtml(filename: string, html: string) {
  const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
