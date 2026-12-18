"""Step 11 Part B (Pages 5-6): Regional Weekly Briefs and Model Performance."""
from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from briefs import render_brief_html

from .data_loader import DashboardBundle
from .theme import (
    SAFFRON_DARK,
    SAFFRON_PRIMARY,
    SEVERITY_COLORS,
    human_escalation_label,
    render_kpi_card,
    render_section_heading,
    style_altair_chart,
)


def render_regional_briefs_page(bundle: DashboardBundle, filter_ctx: dict) -> None:
    """Page 5: Regional Weekly Briefs viewer, top-5 issues, quotes, A4 HTML preview & download."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Regional Weekly Briefs — One-Page Store Operations Intelligence</div>
          <p class="brand-subtitle">
            Policy-prioritised Top 5 regional issues per week with week-on-week trends, evidence quotes, owner routing, and A4 print-ready HTML export.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if bundle.briefs_bundle is None or not bundle.briefs_bundle.get("briefs"):
        st.warning(
            "Regional brief bundle `reports/briefs/regional_weekly_briefs.json` is missing. "
            "Regenerate with: `python FULL_CODE/generate_briefs.py --all`"
        )
        return

    meta = bundle.briefs_bundle["metadata"]
    briefs = bundle.briefs_bundle["briefs"]
    regions = meta["regions"]
    weeks = meta["weeks"]

    default_reg_idx = regions.index(filter_ctx["region"]) if filter_ctx["region"] in regions else 0
    default_wk_idx = weeks.index(filter_ctx["week_start"]) if filter_ctx["week_start"] in weeks else len(weeks) - 1

    sel_col1, sel_col2, sel_col3 = st.columns([1.0, 1.0, 1.0])
    with sel_col1:
        chosen_region = st.selectbox("Select Region", regions, index=default_reg_idx, key="brief_region_sel")
    with sel_col2:
        chosen_week = st.selectbox("Select Reporting Week", weeks, index=default_wk_idx, key="brief_week_sel")

    brief = next((b for b in briefs if b["region"] == chosen_region and b["week_start"] == chosen_week), None)
    if brief is None:
        st.info("No brief found for the selected Region and Week.")
        return

    html_doc = render_brief_html(brief)
    filename = f"{chosen_week}_{chosen_region.lower()}_brief.html"
    with sel_col3:
        st.markdown("<div style='height: 26px;'></div>", unsafe_allow_html=True)
        st.download_button(
            label="Download A4 HTML Brief",
            data=html_doc,
            file_name=filename,
            mime="text/html",
            width="stretch",
        )

    s = brief["summary"]
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        render_kpi_card("Unique Region Feedback", f"{s['unique_feedback_count']:,}", f"{s['raw_feedback_count']:,} raw · {brief['stores_in_region']} stores", accent="#0F172A")
    with k2:
        render_kpi_card("Operational Issues", f"{s['operational_unique_count']:,}", f"{s['operational_trend']['trend_arrow']} {s['operational_trend']['trend_label']}", accent=SAFFRON_PRIMARY)
    with k3:
        render_kpi_card("Actionable Items", f"{s['operational_actionable_count']:,}", f"{s['distinct_operational_issues']} categories", accent="#0369A1")
    with k4:
        render_kpi_card("High / Critical", f"{s['high_or_critical_count']:,}", "Policy floors enforced", accent="#B91C1C")
    with k5:
        render_kpi_card("Causal Emerging Alerts", f"{s['emerging_alerts_in_region']:,}", f"Week {brief['week_index']} ({brief['week_start']})", accent=SAFFRON_DARK)

    view_tab, print_tab = st.tabs(["Structured Interactive Brief", "One-Page A4 Print Preview"])

    with view_tab:
        if brief["is_quiet_week"]:
            st.info(f"Quiet reporting week: no store-resolved operational issues recorded in {chosen_region} during Week {brief['week_index']}.")
        else:
            render_section_heading(f"Top 5 Prioritised Issues — {chosen_region} (Week {brief['week_index']}: {brief['week_start']} to {brief['week_end']})")
            for item in brief["top_issues"]:
                alert_badge = " · [CAUSAL EMERGING ALERT]" if item["is_emerging_alert"] else ""
                sev_color = SEVERITY_COLORS.get(item["max_severity"], SAFFRON_PRIMARY)
                quotes_html = "".join(
                    f'<div class="quote-card" style="margin-top:4px;"><strong>{html.escape(q["feedback_id"])}</strong> ({html.escape(q["store_id"])}, {html.escape(q["channel"])}, {html.escape(q["severity"])}): &ldquo;{html.escape(q["quote"])}&rdquo;</div>'
                    for q in item["quotes"]
                )
                st.markdown(
                    f"""
                    <div class="detail-card" style="border-left: 4px solid {sev_color};">
                      <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;">
                        <span style="font-size:1.02rem;font-weight:700;color:#0F172A;">#{item['rank']} {html.escape(item['issue_type_id'])} — {html.escape(item['issue_type'])}{html.escape(alert_badge)}</span>
                        <span style="font-size:0.84rem;font-weight:700;color:{sev_color};">{html.escape(item['max_severity'].upper())} · {html.escape(item['owner_function'])} · {html.escape(human_escalation_label(item['escalation_level']))}</span>
                      </div>
                      <div style="font-size:0.84rem;color:#475569;margin:3px 0 6px 0;">
                        <strong>Volume:</strong> {item['current_unique_count']} unique ({item['current_raw_count']} raw) &nbsp;|&nbsp;
                        <strong>Trend:</strong> {html.escape(item['trend_arrow'])} {html.escape(item['trend_label'])} &nbsp;|&nbsp;
                        <strong>Actionable:</strong> {item['actionable_count']}/{item['current_unique_count']} &nbsp;|&nbsp;
                        <strong>Stores ({item['affected_stores_count']}):</strong> {html.escape(item['affected_stores_display'])}
                      </div>
                      <div style="font-size:0.86rem;color:#0F172A;margin-bottom:4px;">
                        <strong>Recommended Action:</strong> {html.escape(item['recommended_action'])}
                        <span style="color:#475569;font-size:0.8rem;">({html.escape(item['suggested_response_target'])})</span>
                      </div>
                      {quotes_html}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        prec = brief["precision_statement"]
        unres = brief["unresolved_store_context"]
        st.info(
            f"Precision & Scope: Validated temporal OOF actionable precision is {prec['actionable_precision'] * 100:.1f}% "
            f"({prec['truly_actionable_among_escalated_oof']}/{prec['escalated_records_oof']}; {prec['high_critical_actionable_precision'] * 100:.1f}% on high/critical, "
            f"weeks 7–13, n={prec['n_records']}). Unresolved-store chain records in Week {brief['week_index']}: "
            f"{unres['chain_unique_unresolved_feedback_in_week']} unique (reported separately, excluded from region totals)."
        )

    with print_tab:
        st.caption("Exact A4 print-ready HTML layout (open browser Print -> Save as PDF with A4 portrait to export).")
        components.html(html_doc, height=780, scrolling=True)


def render_model_performance_page(bundle: DashboardBundle) -> None:
    """Page 6: Baseline vs final OOF charts, fold metrics, EX-1 lead, critical severity, runtime, limitations."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Model Performance &amp; Validation Evidence</div>
          <p class="brand-subtitle">
            Verified expanding-window temporal OOF results (weeks 7–13), public worked incident EX-1 comparison, runtime/reproducibility, and explicit scope limitations.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if bundle.consolidated_metrics is None:
        st.warning(
            "Consolidated metrics `reports/evaluation/consolidated_metrics.json` are missing. "
            "Regenerate with: `python FULL_CODE/consolidate_evaluation.py`"
        )
        return

    cm = bundle.consolidated_metrics
    oof = cm["classification_temporal_oof"]
    det = cm["emerging_detection_and_official_evaluation"]
    ref = det["cross_scope_reference_oof_plus_lead"]
    public_eval = det["official_public_causal_submission"]
    historical_experiment = det["full_public_in_sample_experiment"]
    provenance = cm.get("evaluation_provenance", {})
    st.caption(
        f"Evaluation reference: {provenance.get('source', 'validated public result')} · "
        f"freshly computed: {provenance.get('freshly_computed', False)} · "
        f"snapshot matches current submission: {provenance.get('matches_current_submission', 'not checked')}"
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Temporal OOF Classification", f"{oof['combined_classification_score'] * 100:.2f}%", f"Issue {oof['issue_macro_f1']:.4f} · Sev {oof['severity_weighted_f1']:.4f} · Act {oof['actionable_f1']:.4f}", accent="#0F172A")
    with k2:
        render_kpi_card("Critical Severity (OOF)", f"P={oof['critical_severity_precision']*100:.0f}% / R={oof['critical_severity_recall']*100:.1f}%", f"Support n={oof['critical_support']} · High/Critical recall {oof['high_critical_severity_recall']*100:.1f}%", accent="#B91C1C")
    with k3:
        render_kpi_card("Public Incident Lead (EX-1)", f"+{det['public_incident_lead_weeks']} Weeks", f"First valid flag {det['public_incident_first_matching_flag']} (lead score {det['public_lead_score']:.4f})", accent=SAFFRON_PRIMARY)
    with k4:
        render_kpi_card("OOF + Public Lead Ref", f"{ref['final_score'] * 100:.2f}%", f"+{ref['improvement']['absolute_delta']*100:.2f} pts vs baseline ({ref['baseline_score']*100:.2f}%)", accent="#15803D")

    st.info(
        f"Official public evaluation — causal submission (3,000 public labelled records): "
        f"classification {public_eval['classification_score']:.6f}; lead {public_eval['lead_score']:.6f}; "
        f"primary {public_eval['primary_score']:.6f}; {public_eval['valid_flags']}/{public_eval['scored_flags']} "
        f"scored flags valid, {public_eval['rejected_flags']} rejected. This is public evaluation, not hidden-test performance. "
        f"Historical full-public in-sample experiment: classification {historical_experiment['classification_score']:.6f}, "
        f"primary {historical_experiment['primary_score']:.6f}; it used predictions fitted on the same 3,000 labels and is "
        "retained only as a historical experiment, not as current submission performance. Its retrospective zero-rejection "
        "flag candidate did not reproduce the detector CLI and is excluded from the current submission."
    )

    # Baseline vs Final OOF comparison chart
    col_l, col_r = st.columns(2)
    with col_l:
        render_section_heading("Baseline vs Final System (Temporal OOF, n=1,686)")
        if bundle.baseline_comparison is not None:
            oof_comp = bundle.baseline_comparison[
                bundle.baseline_comparison["evaluation_scope"].str.contains("Temporal OOF", na=False)
            ].copy()
            oof_melted = oof_comp.melt(
                id_vars="metric_name",
                value_vars=["baseline_value", "final_value"],
                var_name="system",
                value_name="score",
            )
            oof_melted["system_label"] = oof_melted["system"].map({
                "baseline_value": "Official Baseline",
                "final_value": "Final System (OOF)",
            })
            oof_melted["short_metric"] = oof_melted["metric_name"].str.replace(" (OOF)", "", regex=False)
            comp_chart = (
                alt.Chart(oof_melted)
                .mark_bar(cornerRadiusEnd=3)
                .encode(
                    y=alt.Y("short_metric:N", title=None, sort=oof_melted["short_metric"].unique().tolist(), axis=alt.Axis(labelLimit=240)),
                    x=alt.X("score:Q", title="Score (0–1)", scale=alt.Scale(domain=[0, 1.0])),
                    yOffset="system_label:N",
                    color=alt.Color(
                        "system_label:N",
                        title="System",
                        scale=alt.Scale(
                            domain=["Official Baseline", "Final System (OOF)"],
                            range=["#94A3B8", SAFFRON_PRIMARY],
                        ),
                    ),
                    tooltip=[alt.Tooltip("short_metric:N", title="Metric"), alt.Tooltip("system_label:N", title="System"), alt.Tooltip("score:Q", title="Score", format=".4f")],
                )
            )
            st.altair_chart(style_altair_chart(comp_chart, height=280), width="stretch")

    with col_r:
        render_section_heading("Fold-Level Temporal OOF Progression (Folds 1–4)")
        if bundle.final_fold_metrics is not None and not bundle.final_fold_metrics.empty:
            fm = bundle.final_fold_metrics.copy()
            fold_melted = fm.melt(
                id_vars=["fold_id", "weeks", "n_records"],
                value_vars=["classification_score", "issue_type_macro_f1", "severity_weighted_f1", "actionable_f1"],
                var_name="metric",
                value_name="score",
            )
            fold_melted["metric_label"] = fold_melted["metric"].map({
                "classification_score": "Combined Classification",
                "issue_type_macro_f1": "Issue Macro-F1",
                "severity_weighted_f1": "Severity Weighted-F1",
                "actionable_f1": "Actionability F1",
            })
            f_chart = (
                alt.Chart(fold_melted)
                .mark_line(point=alt.OverlayMarkDef(size=55), strokeWidth=2.4)
                .encode(
                    x=alt.X("fold_id:N", title="Expanding-Window Fold", axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("score:Q", title="Score", scale=alt.Scale(domain=[0.75, 1.0])),
                    color=alt.Color(
                        "metric_label:N",
                        title="Metric",
                        scale=alt.Scale(range=["#0F172A", SAFFRON_PRIMARY, "#0369A1", "#15803D"]),
                    ),
                    tooltip=[alt.Tooltip("fold_id:N", title="Fold"), alt.Tooltip("weeks:N", title="Weeks"), alt.Tooltip("metric_label:N", title="Metric"), alt.Tooltip("score:Q", title="Score", format=".4f")],
                )
            )
            st.altair_chart(style_altair_chart(f_chart, height=280), width="stretch")
        else:
            st.info("Fold-level OOF file `critical_margin_0p10_oof_temporal.csv` not found.")

    # Fold metrics table (Final vs Baseline)
    if bundle.final_fold_metrics is not None and not bundle.final_fold_metrics.empty:
        render_section_heading("Fold-by-Fold Classification Metrics (Temporal OOF)")
        fold_tbl = bundle.final_fold_metrics.copy()
        if bundle.baseline_fold_metrics is not None:
            bf = bundle.baseline_fold_metrics[["fold_id", "classification_score"]].rename(columns={"classification_score": "baseline_classification_score"})
            fold_tbl = fold_tbl.merge(bf, on="fold_id", how="left")
            fold_tbl["baseline_classification_score"] = fold_tbl["baseline_classification_score"].round(4)
        fold_rename = {
            "fold_id": "Fold",
            "weeks": "Validation Weeks",
            "n_records": "Records",
            "baseline_classification_score": "Baseline Combined",
            "classification_score": "Final Combined",
            "issue_type_macro_f1": "Issue Macro-F1",
            "severity_weighted_f1": "Severity Weighted-F1",
            "actionable_f1": "Actionability F1",
            "actionable_precision": "Actionable Precision",
            "high_critical_severity_recall": "High/Critical Recall",
            "critical_support": "Critical Support",
            "critical_recall": "Critical Recall",
        }
        cols = [c for c in fold_rename if c in fold_tbl.columns]
        st.dataframe(fold_tbl[cols].rename(columns=fold_rename), width="stretch", hide_index=True)

    # Public Incident EX-1 Comparison + Reproducibility
    col_p1, col_p2 = st.columns(2)
    with col_p1:
        render_section_heading("Public Incident EX-1 Lead-Time Comparison")
        ex1_rows = pd.DataFrame([
            {
                "Detector": "Official Baseline",
                "First Valid Flag": "2026-05-18",
                "Lead vs Naive": "0 weeks",
                "Lead Score": 0.333333,
                "Scored-Half Valid Flags": "27 / 27 (0 rejected)",
                "Flood Factor": 1.0,
            },
            {
                "Detector": "Causal Statistical-Only",
                "First Valid Flag": "2026-05-18",
                "Lead vs Naive": "0 weeks",
                "Lead Score": 0.333333,
                "Scored-Half Valid Flags": "39 / 39 (0 rejected)",
                "Flood Factor": 1.0,
            },
            {
                "Detector": "Final Causal Operational-Priority",
                "First Valid Flag": det["public_incident_first_matching_flag"],
                "Lead vs Naive": f"+{det['public_incident_lead_weeks']} weeks",
                "Lead Score": det["public_lead_score"],
                "Scored-Half Valid Flags": f"{det['evidence_validity_vs_causal_predictions']['valid_flags']}/39 causal · {det['evidence_validity_vs_R5_predictions']['valid_flags']}/39 vs R5_predictions",
                "Flood Factor": det["flood_factor"],
            },
        ])
        st.dataframe(ex1_rows, width="stretch", hide_index=True)

    with col_p2:
        render_section_heading("Fresh-Checkout CPU Runtime & Reproducibility")
        repro = det.get("fresh_checkout_reproducibility", {})
        cases = repro.get("cases", [])
        if cases:
            repro_df = pd.DataFrame(cases).rename(columns={
                "case": "Test Regime",
                "as_of_argument": "As-Of Input",
                "normalized_week_start": "Normalized Week",
                "flags_emitted": "Flags",
                "exact_match_with_submitted_flags": "Exact Submission Match",
                "cpu_wall_seconds": "CPU Runtime (s)",
                "within_600s_limit": "Within 600s Limit",
            })
            st.dataframe(repro_df, width="stretch", hide_index=True)
        st.caption(f"Official Re-Run Command: `{det['detector_command']}`")

    # Explicit Limitations & Scope Disclosures
    render_section_heading("Verified Limitations & Scope Disclosures")
    limitations_extra = [
        ("Previously Inspected Validation Fold (Fold 4)", "Fold 4 (weeks 12–13, n=475) was inspected during model confirmation; therefore the 90.52% expanding-window temporal OOF score is an engineering validation estimate, not a pristine holdout or hidden-test score."),
        ("Unknown Hidden-Test Performance", "True test labels and the 3 planted hidden incidents in weeks 14–26 are held by the organisers; no hidden-test performance is claimed."),
    ]
    for lim in cm.get("limitations_and_disclosures", []):
        st.markdown(f"- **{lim['title']}:** {lim['detail']}")
    for title, detail in limitations_extra:
        st.markdown(f"- **{title}:** {detail}")
