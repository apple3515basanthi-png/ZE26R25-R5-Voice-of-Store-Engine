"""Step 11.2 (Refined): Executive Overview with light canvas, readable labels, and OOF highlights."""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from .data_loader import (
    DashboardBundle,
    UNRESOLVED_REGION_LABEL,
    compute_overview_kpis,
)
from .theme import (
    SAFFRON_DARK,
    SAFFRON_PRIMARY,
    SEVERITY_COLORS,
    SEVERITY_DISPLAY_ORDER,
    render_kpi_card,
    render_section_heading,
    style_altair_chart,
)


def _trend_chart(bundle: DashboardBundle, filter_ctx: dict) -> alt.Chart | alt.LayerChart | None:
    """Weekly total vs operational issue trend respecting Region, Store, and Severity filters."""
    fb = bundle.feedback
    mask = pd.Series(True, index=fb.index)
    if filter_ctx["region"] != "All Regions":
        mask &= fb["region"].eq(filter_ctx["region"])
    if filter_ctx["store_id"] != "All Stores":
        mask &= fb["store_id_resolved_clean"].eq(filter_ctx["store_id"])
    if filter_ctx["severity"] != "All Severities":
        mask &= fb["effective_severity"].eq(filter_ctx["severity"].lower())

    sliced = fb.loc[mask]
    if sliced.empty:
        return None

    weekly = (
        sliced.groupby(["week_start", "week_index"], as_index=False)
        .agg(
            total_feedback=("feedback_id", "size"),
            operational_issues=("is_actionable_category", "sum"),
        )
        .sort_values("week_index")
    )
    weekly["week_code"] = weekly["week_index"].map(lambda i: f"W{int(i):02d}")
    melted = weekly.melt(
        id_vars=["week_start", "week_index", "week_code"],
        value_vars=["total_feedback", "operational_issues"],
        var_name="series",
        value_name="count",
    )
    melted["series_label"] = melted["series"].map({
        "total_feedback": "Total Feedback",
        "operational_issues": "Operational Issues (IT01–IT30)",
    })

    lines = (
        alt.Chart(melted)
        .mark_line(point=alt.OverlayMarkDef(size=48), strokeWidth=2.6)
        .encode(
            x=alt.X(
                "week_code:N",
                title="Reporting Week",
                sort=weekly["week_code"].tolist(),
                axis=alt.Axis(labelAngle=0, labelOverlap="parity"),
            ),
            y=alt.Y("count:Q", title="Feedback Records"),
            color=alt.Color(
                "series_label:N",
                title="Series",
                scale=alt.Scale(
                    domain=["Total Feedback", "Operational Issues (IT01–IT30)"],
                    range=["#0F172A", SAFFRON_PRIMARY],
                ),
            ),
            tooltip=[
                alt.Tooltip("week_code:N", title="Week"),
                alt.Tooltip("week_start:N", title="Week Start"),
                alt.Tooltip("series_label:N", title="Series"),
                alt.Tooltip("count:Q", title="Records", format=","),
            ],
        )
    )
    if filter_ctx["week_start"] != "All Weeks":
        match_codes = weekly.loc[weekly["week_start"] == filter_ctx["week_start"], "week_code"].tolist()
        if match_codes:
            rule = (
                alt.Chart(pd.DataFrame({"week_code": match_codes}))
                .mark_rule(color="#B91C1C", strokeDash=[4, 4], strokeWidth=2)
                .encode(x=alt.X("week_code:N", sort=weekly["week_code"].tolist()))
            )
            return style_altair_chart(lines + rule, height=260)
    return style_altair_chart(lines, height=260)


def _severity_chart(filtered_fb: pd.DataFrame) -> alt.Chart | None:
    if filtered_fb.empty:
        return None
    counts = (
        filtered_fb["effective_severity"]
        .value_counts()
        .reindex(SEVERITY_DISPLAY_ORDER, fill_value=0)
        .rename_axis("severity")
        .reset_index(name="count")
    )
    counts["severity_label"] = counts["severity"].str.title()
    total = max(1, int(counts["count"].sum()))
    counts["share_pct"] = (counts["count"] / total * 100.0).round(1)
    chart = (
        alt.Chart(counts)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            y=alt.Y(
                "severity_label:N",
                title="Policy-Floored Severity",
                sort=["Critical", "High", "Medium", "Low"],
                axis=alt.Axis(labelLimit=140),
            ),
            x=alt.X("count:Q", title="Feedback Records"),
            color=alt.Color(
                "severity:N",
                legend=None,
                scale=alt.Scale(
                    domain=SEVERITY_DISPLAY_ORDER,
                    range=[SEVERITY_COLORS[s] for s in SEVERITY_DISPLAY_ORDER],
                ),
            ),
            tooltip=[
                alt.Tooltip("severity_label:N", title="Severity"),
                alt.Tooltip("count:Q", title="Records", format=","),
                alt.Tooltip("share_pct:Q", title="Share (%)"),
            ],
        )
    )
    return style_altair_chart(chart, height=260)


def _regional_comparison_chart(bundle: DashboardBundle, filter_ctx: dict) -> alt.Chart | None:
    fb = bundle.feedback
    mask = fb["is_actionable_category"].eq(1)
    if filter_ctx["week_start"] != "All Weeks":
        mask &= fb["week_start"].eq(filter_ctx["week_start"])
    if filter_ctx["severity"] != "All Severities":
        mask &= fb["effective_severity"].eq(filter_ctx["severity"].lower())
    if filter_ctx["store_id"] != "All Stores":
        mask &= fb["store_id_resolved_clean"].eq(filter_ctx["store_id"])

    ops = fb.loc[mask]
    if ops.empty:
        return None

    reg = (
        ops.groupby("region", as_index=False)
        .agg(
            operational_issues=("feedback_id", "size"),
            high_critical_issues=("is_high_critical", "sum"),
        )
        .sort_values("operational_issues", ascending=False)
    )
    reg["region_short"] = reg["region"].replace({UNRESOLVED_REGION_LABEL: "Unresolved"})
    melted = reg.melt(
        id_vars=["region", "region_short"],
        value_vars=["operational_issues", "high_critical_issues"],
        var_name="metric",
        value_name="count",
    )
    melted["metric_label"] = melted["metric"].map({
        "operational_issues": "All Operational Issues",
        "high_critical_issues": "High / Critical Issues",
    })
    chart = (
        alt.Chart(melted)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X(
                "region_short:N",
                title="Region",
                sort=reg["region_short"].tolist(),
                axis=alt.Axis(labelAngle=0, labelLimit=140),
            ),
            y=alt.Y("count:Q", title="Operational Issues"),
            xOffset="metric_label:N",
            color=alt.Color(
                "metric_label:N",
                title="Issue Scope",
                scale=alt.Scale(
                    domain=["All Operational Issues", "High / Critical Issues"],
                    range=[SAFFRON_PRIMARY, "#B91C1C"],
                ),
            ),
            tooltip=[
                alt.Tooltip("region:N", title="Region"),
                alt.Tooltip("metric_label:N", title="Metric"),
                alt.Tooltip("count:Q", title="Records", format=","),
            ],
        )
    )
    return style_altair_chart(chart, height=270)


def _top_issues_chart(filtered_fb: pd.DataFrame) -> alt.Chart | None:
    ops = filtered_fb[filtered_fb["is_actionable_category"].eq(1)]
    if ops.empty:
        return None
    top = (
        ops.groupby(["issue_type_id", "issue_type", "owner_function"], as_index=False)
        .agg(
            count=("feedback_id", "size"),
            high_critical=("is_high_critical", "sum"),
            actionable=("actionable_int", "sum"),
        )
        .sort_values(["count", "high_critical", "issue_type_id"], ascending=[False, False, True])
        .head(8)
    )
    short_name = top["issue_type"].str.replace(r"\s*\([^)]*\)", "", regex=True).str.strip()
    top["label"] = top["issue_type_id"] + ": " + short_name
    chart = (
        alt.Chart(top)
        .mark_bar(cornerRadiusEnd=4, color=SAFFRON_DARK)
        .encode(
            y=alt.Y("label:N", title=None, sort=top["label"].tolist(), axis=alt.Axis(labelLimit=260, labelOverlap=False)),
            x=alt.X("count:Q", title="Operational Records"),
            tooltip=[
                alt.Tooltip("issue_type_id:N", title="Issue Code"),
                alt.Tooltip("issue_type:N", title="Category"),
                alt.Tooltip("owner_function:N", title="Owner"),
                alt.Tooltip("count:Q", title="Records", format=","),
                alt.Tooltip("actionable:Q", title="Actionable", format=","),
                alt.Tooltip("high_critical:Q", title="High/Critical", format=","),
            ],
        )
    )
    return style_altair_chart(chart, height=270)


def _department_chart(filtered_fb: pd.DataFrame) -> alt.Chart | None:
    if filtered_fb.empty:
        return None
    dept = (
        filtered_fb.groupby("owner_function", as_index=False)
        .agg(
            total_records=("feedback_id", "size"),
            actionable_records=("actionable_int", "sum"),
        )
        .sort_values("total_records", ascending=False)
    )
    melted = dept.melt(
        id_vars="owner_function",
        value_vars=["total_records", "actionable_records"],
        var_name="kind",
        value_name="count",
    )
    melted["kind_label"] = melted["kind"].map({
        "total_records": "All Assigned Records",
        "actionable_records": "Actionable Tasks",
    })
    chart = (
        alt.Chart(melted)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("owner_function:N", title="Department", sort=dept["owner_function"].tolist(), axis=alt.Axis(labelLimit=180)),
            x=alt.X("count:Q", title="Records"),
            yOffset="kind_label:N",
            color=alt.Color(
                "kind_label:N",
                title="Workload Type",
                scale=alt.Scale(
                    domain=["All Assigned Records", "Actionable Tasks"],
                    range=["#334155", SAFFRON_PRIMARY],
                ),
            ),
            tooltip=[
                alt.Tooltip("owner_function:N", title="Department"),
                alt.Tooltip("kind_label:N", title="Workload"),
                alt.Tooltip("count:Q", title="Records", format=","),
            ],
        )
    )
    return style_altair_chart(chart, height=265)


def _emerging_alerts_chart(filtered_flags: pd.DataFrame) -> alt.Chart | None:
    if filtered_flags.empty:
        return None
    summary = (
        filtered_flags.groupby(["owner_function", "effective_severity"], as_index=False)
        .agg(alerts=("store_id", "size"))
    )
    summary["severity_label"] = summary["effective_severity"].str.title()
    chart = (
        alt.Chart(summary)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X("owner_function:N", title="Owning Department", axis=alt.Axis(labelAngle=0, labelLimit=140)),
            y=alt.Y("alerts:Q", title="Causal Alerts", axis=alt.Axis(tickMinStep=1, format="d")),
            color=alt.Color(
                "effective_severity:N",
                title="Severity",
                scale=alt.Scale(
                    domain=SEVERITY_DISPLAY_ORDER,
                    range=[SEVERITY_COLORS[s] for s in SEVERITY_DISPLAY_ORDER],
                ),
            ),
            tooltip=[
                alt.Tooltip("owner_function:N", title="Department"),
                alt.Tooltip("severity_label:N", title="Severity"),
                alt.Tooltip("alerts:Q", title="Alerts"),
            ],
        )
    )
    return style_altair_chart(chart, height=265)


def render_executive_overview(
    bundle: DashboardBundle,
    filtered_fb: pd.DataFrame,
    filtered_flags: pd.DataFrame,
    filter_ctx: dict,
) -> None:
    """Render the refined Executive Overview page (Step 11 Part A & 11.2)."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Executive Overview — Voice-of-Store Intelligence</div>
          <p class="brand-subtitle">
            Prioritised store operations across 39,769 multi-channel feedback records, causal emerging alerts, owner routing, and validated OOF benchmarks.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    kpis = compute_overview_kpis(filtered_fb, filtered_flags)
    st.markdown(
        f"""
        <div class="scope-banner">
          <strong>Active Scope:</strong>
          Region = <strong>{filter_ctx['region']}</strong> &nbsp;|&nbsp;
          Week = <strong>{filter_ctx['week_start']}</strong> &nbsp;|&nbsp;
          Store = <strong>{filter_ctx['store_id']}</strong> &nbsp;|&nbsp;
          Severity = <strong>{filter_ctx['severity']}</strong>
          &nbsp;&bull;&nbsp;
          Unresolved-store records in time/severity slice: <strong>{filter_ctx['unresolved_in_active_time_severity_slice']:,}</strong>
          (excluded from geographic regions; selectable under <em>{UNRESOLVED_REGION_LABEL}</em>).
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 6 equal-height KPI cards
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        render_kpi_card(
            "Total Feedback",
            f"{kpis['total_feedback']:,}",
            f"{kpis['resolved_feedback']:,} resolved · {kpis['unresolved_feedback']:,} unresolved",
            accent="#0F172A",
        )
    with c2:
        ops_pct = (kpis["operational_issues"] / kpis["total_feedback"] * 100.0) if kpis["total_feedback"] else 0.0
        render_kpi_card(
            "Operational Issues",
            f"{kpis['operational_issues']:,}",
            f"{ops_pct:.1f}% of stream (IT01–IT30)",
            accent=SAFFRON_PRIMARY,
        )
    with c3:
        act_pct = (kpis["actionable_feedback"] / kpis["operational_issues"] * 100.0) if kpis["operational_issues"] else 0.0
        render_kpi_card(
            "Actionable Feedback",
            f"{kpis['actionable_feedback']:,}",
            f"{act_pct:.1f}% of operational issues",
            accent="#0369A1",
        )
    with c4:
        hc_pct = (kpis["high_critical_feedback"] / kpis["total_feedback"] * 100.0) if kpis["total_feedback"] else 0.0
        render_kpi_card(
            "High / Critical",
            f"{kpis['high_critical_feedback']:,}",
            f"{hc_pct:.1f}% (policy floors applied)",
            accent="#B91C1C",
        )
    with c5:
        render_kpi_card(
            "Emerging Alerts",
            f"{kpis['emerging_alerts']:,}",
            "Causal as-of flags (max 3/wk)",
            accent="#C2410C",
        )
    with c6:
        render_kpi_card(
            "Affected Stores",
            f"{kpis['affected_stores']:,}",
            "Resolved stores with issues",
            accent="#15803D",
        )

    # Prominent Validated Benchmark Highlights (always cleanly separated from in-sample public score)
    if bundle.consolidated_metrics is not None:
        cm = bundle.consolidated_metrics
        oof = cm["classification_temporal_oof"]
        det = cm["emerging_detection_and_official_evaluation"]
        ref = det["cross_scope_reference_oof_plus_lead"]
        render_section_heading("Validated System Benchmarks (Temporal OOF & Public Incident Lead)")
        b1, b2, b3, b4 = st.columns(4)
        with b1:
            render_kpi_card(
                "Temporal OOF Classification",
                f"{oof['combined_classification_score'] * 100:.2f}%",
                f"Weeks 7–13 OOF (n={oof['records']:,}; fold 4 inspected)",
                accent="#0F172A",
            )
        with b2:
            render_kpi_card(
                "Actionable Precision (OOF)",
                f"{oof['actionable_precision'] * 100:.2f}%",
                f"High/Critical precision: {oof['high_critical_actionable_precision'] * 100:.2f}%",
                accent="#15803D",
            )
        with b3:
            render_kpi_card(
                "Public Incident Lead (EX-1)",
                f"+{det['public_incident_lead_weeks']} Weeks",
                f"Lead score {det['public_lead_score']:.4f} · {det['evidence_validity_vs_causal_predictions']['valid_flags']}/39 causal valid",
                accent=SAFFRON_PRIMARY,
            )
        with b4:
            render_kpi_card(
                "OOF + Public Lead Reference",
                f"{ref['final_score'] * 100:.2f}%",
                f"vs {ref['baseline_score'] * 100:.2f}% baseline (non-test ref)",
                accent="#0369A1",
            )
        public_eval = det["official_public_causal_submission"]
        provenance = cm.get("evaluation_provenance", {})
        st.info(
            f"Official public evaluation of the current causal submission: classification "
            f"{public_eval['classification_score'] * 100:.2f}%, lead {public_eval['lead_score']:.4f}, "
            f"primary {public_eval['primary_score'] * 100:.2f}% ({public_eval['valid_flags']}/"
            f"{public_eval['scored_flags']} valid flags; 0 rejected). This uses public labels, not hidden-test data. "
            f"Metrics source: {provenance.get('source', 'validated evaluation record')}"
        )

    # Compact 3-row chart grid
    col_l, col_r = st.columns([1.35, 1.0])
    with col_l:
        render_section_heading("Weekly Feedback & Operational Issue Trends")
        trend = _trend_chart(bundle, filter_ctx)
        if trend is not None:
            st.altair_chart(trend, width="stretch")
        else:
            st.info("No feedback records match the current filter combination.")

    with col_r:
        render_section_heading("Severity Distribution (Policy-Floored)")
        sev_chart = _severity_chart(filtered_fb)
        if sev_chart is not None:
            st.altair_chart(sev_chart, width="stretch")
        else:
            st.info("No records available for severity breakdown.")

    col_l2, col_r2 = st.columns(2)
    with col_l2:
        render_section_heading("Regional Issue Comparison")
        reg_chart = _regional_comparison_chart(bundle, filter_ctx)
        if reg_chart is not None:
            st.altair_chart(reg_chart, width="stretch")
        else:
            st.info("No operational records match the current Week/Store/Severity selection.")

    with col_r2:
        render_section_heading("Top Operational Issue Categories")
        top_chart = _top_issues_chart(filtered_fb)
        if top_chart is not None:
            st.altair_chart(top_chart, width="stretch")
        else:
            st.info("No operational issue categories in the current filter.")

    col_l3, col_r3 = st.columns(2)
    with col_l3:
        render_section_heading("Responsible Department Distribution")
        dept_chart = _department_chart(filtered_fb)
        if dept_chart is not None:
            st.altair_chart(dept_chart, width="stretch")
        else:
            st.info("No records available for department distribution.")

    with col_r3:
        render_section_heading("Causal Emerging Alert Summary")
        al_chart = _emerging_alerts_chart(filtered_flags)
        if al_chart is not None:
            st.altair_chart(al_chart, width="stretch")
        else:
            st.info("No causal emerging alerts match the active filters.")

    if not filtered_flags.empty:
        render_section_heading("Recent Causal Emerging Alerts (Filtered)")
        alert_table = filtered_flags.sort_values(["as_of_week_start", "confidence"], ascending=[False, False]).head(12).copy()
        alert_table["effective_severity"] = alert_table["effective_severity"].str.title()
        alert_table["confidence"] = alert_table["confidence"].round(3)
        rename_map = {
            "as_of_week_start": "Week Start",
            "region": "Region",
            "store_id": "Store ID",
            "store_name": "Store Name",
            "issue_type_id": "Issue Code",
            "issue_type": "Issue Category",
            "owner_function": "Owning Department",
            "effective_severity": "Severity",
            "escalation_display": "Escalation Level",
            "confidence": "Heuristic Confidence",
            "evidence_count": "Evidence Count",
            "evidence_feedback_ids": "Evidence Feedback IDs",
        }
        cols = [c for c in rename_map if c in alert_table.columns]
        st.dataframe(alert_table[cols].rename(columns=rename_map), width="stretch", hide_index=True)

    render_section_heading("Baseline Comparison & Scope Disclosure")
    st.info(
        "Scope Disclosure: the 90.52% classifier score is expanding-window temporal OOF (weeks 7–13, n=1,686); fold 4 "
        "was previously inspected, so this is an engineering validation estimate, not a pristine holdout. The current "
        "submission uses causal predictions and its official public primary score is 72.65%. The earlier 86.66% result "
        "came from a historical full-public in-sample experiment and is not a current submission metric. The +2-week "
        "public incident lead concerns one worked incident only. Hidden-test performance remains unknown."
    )
    if bundle.baseline_comparison is not None and not bundle.baseline_comparison.empty:
        comp_rename = {
            "metric_name": "Metric",
            "evaluation_scope": "Evaluation Scope",
            "baseline_value": "Baseline",
            "final_value": "Final System",
            "absolute_delta": "Absolute Change",
            "relative_improvement_pct": "Relative Change (%)",
        }
        cols = [c for c in comp_rename if c in bundle.baseline_comparison.columns]
        st.dataframe(bundle.baseline_comparison[cols].rename(columns=comp_rename), width="stretch", hide_index=True)
    elif bundle.consolidated_metrics is None:
        st.warning("Optional evaluation reports are missing. Regenerate with: `python FULL_CODE/consolidate_evaluation.py`")
