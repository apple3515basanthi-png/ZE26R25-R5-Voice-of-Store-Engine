"""Step 9.3: Print-ready one-page A4 HTML rendering and structured JSON output."""
from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, select_autoescape

_BRIEF_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{{ brief.region }} Weekly Brief — Week {{ brief.week_index }} ({{ brief.week_start }})</title>
  <style>
    @page { size: A4 portrait; margin: 7mm; }
    * { box-sizing: border-box; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif;
      color: #1f2937;
      margin: 0 auto;
      padding: 8px 10px;
      max-width: 210mm;
      background: #ffffff;
      font-size: 8.5pt;
      line-height: 1.24;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      border-bottom: 2px solid #9a3412;
      padding-bottom: 4px;
      margin-bottom: 6px;
    }
    .title { font-size: 13pt; font-weight: 700; color: #7c2d12; margin: 0; }
    .subtitle { font-size: 8pt; color: #4b5563; margin-top: 1px; }
    .badge-period {
      font-size: 7.5pt;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 10px;
      background: #ffedd5;
      color: #9a3412;
      border: 1px solid #fdba74;
    }
    .kpis {
      display: grid;
      grid-template-columns: repeat(5, 1fr);
      gap: 5px;
      margin-bottom: 6px;
    }
    .kpi {
      border: 1px solid #e5e7eb;
      border-radius: 4px;
      padding: 3px 6px;
      background: #f9fafb;
    }
    .kpi-label { font-size: 6.8pt; color: #6b7280; text-transform: uppercase; letter-spacing: 0.03em; }
    .kpi-val { font-size: 10.5pt; font-weight: 700; color: #111827; line-height: 1.15; }
    .kpi-sub { font-size: 6.8pt; color: #4b5563; }
    .section-title {
      font-size: 9pt;
      font-weight: 700;
      color: #111827;
      margin: 5px 0 3px 0;
      border-left: 3px solid #c2410c;
      padding-left: 6px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 7.6pt;
      margin-bottom: 5px;
    }
    th {
      background: #f3f4f6;
      color: #111827;
      text-align: left;
      padding: 3px 4px;
      border-bottom: 1.5px solid #d1d5db;
      font-weight: 700;
    }
    td {
      padding: 3px 4px;
      border-bottom: 1px solid #e5e7eb;
      vertical-align: top;
    }
    tr { break-inside: avoid; }
    .pill {
      display: inline-block;
      padding: 1px 4px;
      border-radius: 3px;
      font-size: 7pt;
      font-weight: 700;
      white-space: nowrap;
    }
    .sev-critical { background: #fee2e2; color: #991b1b; border: 1px solid #fca5a5; }
    .sev-high { background: #ffedd5; color: #9a3412; border: 1px solid #fdba74; }
    .sev-medium { background: #fef9c3; color: #854d0e; border: 1px solid #fde047; }
    .sev-low { background: #e0f2fe; color: #075985; border: 1px solid #7dd3fc; }
    .alert-pill {
      background: #7c2d12;
      color: #ffffff;
      padding: 1px 4px;
      border-radius: 3px;
      font-size: 6.6pt;
      font-weight: 700;
      display: inline-block;
      margin-top: 2px;
    }
    .trend-up { color: #b91c1c; font-weight: 700; }
    .trend-down { color: #15803d; font-weight: 700; }
    .trend-flat, .trend-baseline { color: #4b5563; font-weight: 600; }
    .quote {
      font-size: 7.2pt;
      color: #374151;
      margin: 1px 0;
      padding-left: 4px;
      border-left: 2px solid #d1d5db;
    }
    .fid { font-family: Consolas, monospace; font-size: 6.8pt; color: #1f2937; font-weight: 600; }
    .footer-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      margin-top: 4px;
      font-size: 7.2pt;
      color: #374151;
    }
    .box {
      border: 1px solid #e5e7eb;
      border-radius: 4px;
      padding: 4px 6px;
      background: #f9fafb;
      break-inside: avoid;
    }
    .box-title { font-weight: 700; color: #111827; margin-bottom: 1px; }
    .quiet-banner {
      border: 1px dashed #9ca3af;
      background: #f9fafb;
      padding: 10px;
      text-align: center;
      color: #4b5563;
      margin: 8px 0;
      border-radius: 4px;
    }
    @media print {
      body { padding: 0; max-width: none; }
      .no-print { display: none; }
    }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <h1 class="title">Saffron Retail — {{ brief.region }} Region Weekly Action Brief</h1>
      <div class="subtitle">
        Reporting Week {{ brief.week_index }}: <strong>{{ brief.week_start }}</strong> to <strong>{{ brief.week_end }}</strong>
        &nbsp;|&nbsp; Stores in Region: <strong>{{ brief.stores_in_region }}</strong>
      </div>
    </div>
    <div class="badge-period">One-Page A4 Ops Brief</div>
  </div>

  <div class="kpis">
    <div class="kpi">
      <div class="kpi-label">Region Feedback</div>
      <div class="kpi-val">{{ brief.summary.unique_feedback_count }}</div>
      <div class="kpi-sub">{{ brief.summary.raw_feedback_count }} raw records</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Operational Issues</div>
      <div class="kpi-val">{{ brief.summary.operational_unique_count }}</div>
      <div class="kpi-sub">{{ brief.summary.operational_trend.trend_arrow }} {{ brief.summary.operational_trend.trend_label }}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Actionable Items</div>
      <div class="kpi-val">{{ brief.summary.operational_actionable_count }}</div>
      <div class="kpi-sub">{{ brief.summary.distinct_operational_issues }} categories</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">High / Critical</div>
      <div class="kpi-val">{{ brief.summary.high_or_critical_count }}</div>
      <div class="kpi-sub">Policy floors enforced</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Causal Emerging Flags</div>
      <div class="kpi-val">{{ brief.summary.emerging_alerts_in_region }}</div>
      <div class="kpi-sub">As-of {{ brief.week_start }}</div>
    </div>
  </div>

  <div class="section-title">Top 5 Prioritised Operational Issues ({{ brief.region }} Region)</div>
  {% if brief.is_quiet_week %}
  <div class="quiet-banner">
    No store-resolved operational issues were recorded in {{ brief.region }} during Week {{ brief.week_index }} ({{ brief.week_start }}..{{ brief.week_end }}).
  </div>
  {% else %}
  <table>
    <thead>
      <tr>
        <th style="width: 3%;">#</th>
        <th style="width: 23%;">Issue &amp; Affected Stores</th>
        <th style="width: 13%;">Volume &amp; WoW Trend</th>
        <th style="width: 14%;">Severity, Routing &amp; Escalation</th>
        <th style="width: 22%;">Recommended Action</th>
        <th style="width: 25%;">Supporting Evidence Quotes</th>
      </tr>
    </thead>
    <tbody>
      {% for item in brief.top_issues %}
      <tr>
        <td><strong>{{ item.rank }}</strong></td>
        <td>
          <strong>{{ item.issue_type_id }} — {{ item.issue_type }}</strong>
          <div style="font-size: 7pt; color: #4b5563;">{{ item.issue_description[:105] }}{{ "..." if item.issue_description|length > 105 else "" }}</div>
          <div style="font-size: 7pt; margin-top: 1px;">
            <strong>Stores ({{ item.affected_stores_count }}):</strong>
            {% if item.affected_stores_count <= 3 %}
              {{ item.affected_stores_display }}
            {% else %}
              {{ item.affected_store_ids[:4] | join(", ") }} (+{{ item.affected_stores_count - 4 }} more)
            {% endif %}
          </div>
          {% if item.is_emerging_alert %}
          <div class="alert-pill">EMERGING ALERT ({{ item.emerging_alert_stores | join(", ") }}{% if item.emerging_alert_max_confidence is not none %}, heuristic confidence={{ "%.2f"|format(item.emerging_alert_max_confidence) }}; not calibrated{% endif %})</div>
          {% endif %}
        </td>
        <td>
          <div><strong>{{ item.current_unique_count }}</strong> unique ({{ item.current_raw_count }} raw)</div>
          <div class="trend-{{ item.trend_direction }}">{{ item.trend_arrow }} {{ item.trend_label }}</div>
          <div style="font-size: 6.9pt; color: #4b5563; margin-top: 1px;">
            Actionable: {{ item.actionable_count }}/{{ item.current_unique_count }} ({{ "%.0f"|format(item.actionable_rate * 100) }}%)
          </div>
        </td>
        <td>
          <span class="pill sev-{{ item.max_severity }}">{{ item.max_severity | upper }}</span>
          <div style="font-size: 6.9pt; margin-top: 1px;">
            C:{{ item.severity_counts.critical }} H:{{ item.severity_counts.high }} M:{{ item.severity_counts.medium }} L:{{ item.severity_counts.low }}
          </div>
          <div style="margin-top: 1px;"><strong>Owner:</strong> {{ item.owner_function }}</div>
          <div style="font-size: 6.9pt; color: #374151;">{{ item.escalation_level }}</div>
        </td>
        <td>
          <div>{{ item.recommended_action }}</div>
          <div style="font-size: 6.8pt; color: #4b5563; margin-top: 1px;">{{ item.suggested_response_target }}</div>
        </td>
        <td>
          {% for q in item.quotes %}
          <div class="quote">
            <span class="fid">{{ q.feedback_id }}</span> ({{ q.store_id }}): &ldquo;{{ q.quote[:115] }}{{ "..." if q.quote|length > 115 else "" }}&rdquo;
          </div>
          {% endfor %}
        </td>
      </tr>
      {% endfor %}
    </tbody>
  </table>
  {% endif %}

  <div class="footer-grid">
    <div class="box">
      <div class="box-title">Routing, Escalation Rule &amp; Unresolved Scope</div>
      <div><strong>Policy Floors:</strong> {{ brief.escalation_rule.policy_floors }}</div>
      <div><strong>Escalation Tiers:</strong> {{ brief.escalation_rule.tiers }}</div>
      <div>
        <strong>Unresolved Chain Context (W{{ brief.week_index }}):</strong>
        {{ brief.unresolved_store_context.chain_unique_unresolved_feedback_in_week }} unique
        ({{ brief.unresolved_store_context.central_digital_unresolved_count }} digital IT23-IT29,
        {{ brief.unresolved_store_context.store_scoped_unresolved_count }} awaiting store triage).
      </div>
    </div>
    <div class="box">
      <div class="box-title">Precision Statement &amp; Causal Scope</div>
      <div>
        <strong>Validated Temporal OOF Actionable Precision:</strong>
        {{ "%.1f"|format(brief.precision_statement.actionable_precision * 100) }}%
        ({{ brief.precision_statement.truly_actionable_among_escalated_oof }}/{{ brief.precision_statement.escalated_records_oof }};
        {{ "%.1f"|format(brief.precision_statement.high_critical_actionable_precision * 100) }}% high/critical;
        temporal OOF W7–13, n={{ brief.precision_statement.n_records }}).
      </div>
      <div style="margin-top: 1px;">{{ brief.precision_statement.scope_note }}</div>
    </div>
  </div>
</body>
</html>
"""

_INDEX_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Saffron Retail — Regional Weekly Briefs Index</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif; margin: 24px; color: #1f2937; }
    h1 { color: #7c2d12; margin-bottom: 4px; }
    p { color: #4b5563; }
    table { border-collapse: collapse; width: 100%; font-size: 13px; margin-top: 12px; }
    th, td { border: 1px solid #d1d5db; padding: 6px 8px; text-align: left; }
    th { background: #f3f4f6; }
    a { color: #9a3412; text-decoration: none; font-weight: 600; }
    a:hover { text-decoration: underline; }
  </style>
</head>
<body>
  <h1>Saffron Retail — Weekly Regional Intelligence Briefs</h1>
  <p>{{ metadata.brief_count }} one-page briefs across {{ metadata.regions | length }} regions and {{ metadata.weeks | length }} weeks.</p>
  <table>
    <thead>
      <tr>
        <th>Week</th>
        <th>Dates</th>
        {% for region in metadata.regions %}
        <th>{{ region }}</th>
        {% endfor %}
      </tr>
    </thead>
    <tbody>
      {% for row in week_rows %}
      <tr>
        <td>W{{ "%02d"|format(row.week_index) }}</td>
        <td>{{ row.week_start }} .. {{ row.week_end }}</td>
        {% for cell in row.cells %}
        <td>
          <a href="{{ cell.rel_path }}">{{ cell.operational_unique_count }} ops</a>
          {% if cell.emerging_alerts_in_region > 0 %}
          ({{ cell.emerging_alerts_in_region }} alert{{ "s" if cell.emerging_alerts_in_region != 1 else "" }})
          {% endif %}
        </td>
        {% endfor %}
      </tr>
      {% endfor %}
    </tbody>
  </table>
</body>
</html>
"""

_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))
_BRIEF_TEMPLATE = _ENV.from_string(_BRIEF_HTML_TEMPLATE)
_INDEX_TEMPLATE = _ENV.from_string(_INDEX_HTML_TEMPLATE)


def render_brief_html(brief: dict) -> str:
    """Render a single regional weekly brief dict to print-ready escaped HTML."""
    return _BRIEF_TEMPLATE.render(brief=brief)


def _slug(value: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "_" for ch in str(value)).strip("_")


def write_brief_bundle(briefs: list[dict], metadata: dict, out_dir: Path) -> dict:
    """Write HTML briefs, structured JSON data (for Streamlit), and index files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    html_dir = out_dir / "html"
    html_dir.mkdir(parents=True, exist_ok=True)

    manifest_rows = []
    by_week_region: dict[tuple[str, str], dict] = {}
    for brief in briefs:
        reg_slug = _slug(brief["region"])
        week_str = brief["week_start"]
        rel_path = f"html/{reg_slug}/{week_str}_{reg_slug}_brief.html"
        target = out_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_brief_html(brief), encoding="utf-8")

        manifest_row = {
            "region": brief["region"],
            "week_index": brief["week_index"],
            "week_start": week_str,
            "week_end": brief["week_end"],
            "html_path": str(target),
            "rel_path": rel_path,
            "operational_unique_count": brief["summary"]["operational_unique_count"],
            "emerging_alerts_in_region": brief["summary"]["emerging_alerts_in_region"],
            "top_issue_ids": ";".join(item["issue_type_id"] for item in brief["top_issues"]),
        }
        manifest_rows.append(manifest_row)
        by_week_region[(week_str, brief["region"])] = manifest_row

    bundle = {"metadata": metadata, "briefs": briefs}
    (out_dir / "regional_weekly_briefs.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")

    week_rows = []
    seen_weeks = []
    for b in briefs:
        if b["week_start"] not in seen_weeks:
            seen_weeks.append(b["week_start"])
    for w_str in seen_weeks:
        sample = next(b for b in briefs if b["week_start"] == w_str)
        cells = [
            by_week_region[(w_str, r)]
            for r in metadata["regions"]
            if (w_str, r) in by_week_region
        ]
        week_rows.append({
            "week_index": sample["week_index"],
            "week_start": w_str,
            "week_end": sample["week_end"],
            "cells": cells,
        })
    (out_dir / "index.html").write_text(
        _INDEX_TEMPLATE.render(metadata=metadata, week_rows=week_rows),
        encoding="utf-8",
    )
    return {
        "briefs_written": len(briefs),
        "html_dir": str(html_dir),
        "json_bundle": str(out_dir / "regional_weekly_briefs.json"),
        "index_html": str(out_dir / "index.html"),
        "manifest": manifest_rows,
    }
