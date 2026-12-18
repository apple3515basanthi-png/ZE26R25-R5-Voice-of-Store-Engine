"""Step 11 Part B (Pages 2-4): Emerging Issues, Feedback Explorer, and Owner Routing."""
from __future__ import annotations

import html

import altair as alt
import pandas as pd
import streamlit as st

from policy import OwnerRouter, apply_escalation_policy, recommend_for_issue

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


def render_emerging_issues_page(
    bundle: DashboardBundle,
    filtered_flags: pd.DataFrame,
    filter_ctx: dict,
) -> None:
    """Page 2: Interactive Emerging Issues drill-down, supporting quotes, and weekly budget."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Emerging Issues — Causal Early-Warning Alerts</div>
          <p class="brand-subtitle">
            Store-level hierarchical beta-binomial spikes selected strictly as-of each week's Sunday (maximum 3 alerts/week, &ge; 2 distinct evidence texts).
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Filtered Alerts", f"{len(filtered_flags):,}", "Causal as-of store spikes", accent=SAFFRON_PRIMARY)
    with k2:
        hc = int(filtered_flags["effective_severity"].isin(["high", "critical"]).sum()) if not filtered_flags.empty else 0
        render_kpi_card("High / Critical Alerts", f"{hc:,}", "Policy floors enforced", accent="#B91C1C")
    with k3:
        mean_conf = f"{filtered_flags['confidence'].mean():.3f}" if not filtered_flags.empty else "—"
        render_kpi_card("Mean Heuristic Confidence", mean_conf, "0–1 priority index (not calibrated probability)", accent="#0369A1")
    with k4:
        stores_n = int(filtered_flags["store_id"].nunique()) if not filtered_flags.empty else 0
        render_kpi_card("Stores Flagged", f"{stores_n:,}", f"Scope: {filter_ctx['region']} / {filter_ctx['week_start']}", accent="#15803D")

    if filtered_flags.empty:
        st.info("No causal emerging alerts match the active sidebar filters. Broaden Region, Week, Store, or Severity to inspect alerts.")
    else:
        ordered = filtered_flags.sort_values(["as_of_week_start", "confidence", "store_id"], ascending=[False, False, True]).reset_index(drop=True)
        options = [
            f"{row.as_of_week_start} | {row.store_id} ({row.store_name}) | {row.issue_type_id} — {row.issue_type} | conf={row.confidence:.3f}"
            for row in ordered.itertuples(index=False)
        ]
        render_section_heading("Alert Drill-Down & Supporting Evidence")
        selected_idx = st.selectbox(
            "Select an emerging alert to inspect",
            options=list(range(len(ordered))),
            format_func=lambda idx: options[idx],
            key="emerging_alert_selector",
        )
        alert = ordered.iloc[selected_idx]
        cited_ids = [x.strip().upper() for x in str(alert["evidence_feedback_ids"]).split(";") if x.strip()]

        d1, d2, d3, d4 = st.columns(4)
        with d1:
            render_kpi_card("Store & Region", str(alert["store_id"]), f"{alert['store_name']} ({alert['region']})", accent="#0F172A")
        with d2:
            render_kpi_card("Severity & Escalation", str(alert["effective_severity"]).upper(), str(alert["escalation_display"]), accent=SEVERITY_COLORS.get(str(alert["effective_severity"]), SAFFRON_PRIMARY))
        with d3:
            render_kpi_card("Owning Department", str(alert["owner_function"]), f"{alert['issue_type_id']} — {alert['issue_type']}", accent=SAFFRON_DARK)
        with d4:
            render_kpi_card("Heuristic Confidence", f"{float(alert['confidence']):.3f}", "Heuristic support index; NOT calibrated probability", accent="#0369A1")

        rec_text = str(alert.get("recommended_action") or "").strip()
        target_text = str(alert.get("suggested_response_target") or "").strip()
        if not rec_text:
            router = OwnerRouter(bundle.taxonomy)
            rec_obj = recommend_for_issue(router, alert["issue_type_id"], alert["effective_severity"], 1, store_id=alert["store_id"], supporting_feedback_ids=cited_ids, is_emerging_alert=True)
            rec_text = rec_obj["recommended_action"]
            target_text = rec_obj["suggested_response_target"]

        st.markdown(
            f"""
            <div class="detail-card">
              <strong>Recommended Operational Action:</strong> {html.escape(rec_text)}<br>
              <span style="color:#475569;font-size:0.84rem;"><strong>Response Guidance:</strong> {html.escape(target_text or 'Suggested functional review based on severity tier.')}</span><br>
              <span style="color:#475569;font-size:0.82rem;"><strong>Cited Evidence IDs ({len(cited_ids)}):</strong> <code>{html.escape('; '.join(cited_ids))}</code></span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Lookup actual feedback rows for cited evidence IDs
        ev_rows = bundle.feedback[bundle.feedback["feedback_id"].str.upper().isin(cited_ids)].copy()
        if not ev_rows.empty:
            ev_rows = ev_rows.sort_values(["created_at_dt", "feedback_id"])
            for r in ev_rows.itertuples(index=False):
                prov = "Provided Store ID" if str(r.store_id).strip() else f"Inferred via Locality ({r.store_id_provenance})"
                st.markdown(
                    f"""
                    <div class="quote-card">
                      <strong>{html.escape(str(r.feedback_id))}</strong> &nbsp;|&nbsp;
                      {html.escape(str(r.created_at))} &nbsp;|&nbsp;
                      Channel: <strong>{html.escape(str(r.channel))}</strong> &nbsp;|&nbsp;
                      Predicted: <strong>{html.escape(str(r.issue_type_id))}</strong> ({html.escape(str(r.effective_severity).title())}, actionable={int(r.actionable_int)}) &nbsp;|&nbsp;
                      <em>{html.escape(prov)}</em>
                      <div style="margin-top:4px;">&ldquo;{html.escape(str(r.text))}&rdquo;</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # Historical store-issue weekly trajectory from feedback
        store_hist = (
            bundle.feedback[
                bundle.feedback["store_id_resolved_clean"].eq(str(alert["store_id"]))
                & bundle.feedback["issue_type_id"].eq(str(alert["issue_type_id"]))
            ]
            .groupby(["week_start", "week_index"], as_index=False)
            .size()
            .rename(columns={"size": "weekly_count"})
            .sort_values("week_index")
        )
        if not store_hist.empty:
            store_hist["week_code"] = store_hist["week_index"].map(lambda i: f"W{int(i):02d}")
            hist_chart = (
                alt.Chart(store_hist)
                .mark_bar(cornerRadiusEnd=3, color=SAFFRON_PRIMARY)
                .encode(
                    x=alt.X("week_code:N", title="Reporting Week", sort=store_hist["week_code"].tolist(), axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("weekly_count:Q", title="Store Issue Count", axis=alt.Axis(tickMinStep=1, format="d")),
                    tooltip=[alt.Tooltip("week_code:N", title="Week"), alt.Tooltip("week_start:N", title="Week Start"), alt.Tooltip("weekly_count:Q", title="Records")],
                )
            )
            rule = (
                alt.Chart(pd.DataFrame({"week_code": [f"W{int(alert['week_index']):02d}"] if pd.notna(alert["week_index"]) else []}))
                .mark_rule(color="#B91C1C", strokeDash=[4, 4], strokeWidth=2)
                .encode(x="week_code:N")
            )
            render_section_heading(f"Historical Trajectory — {alert['store_id']} / {alert['issue_type_id']}")
            st.altair_chart(style_altair_chart(hist_chart + rule, height=220), width="stretch")

    # Weekly Alert Budget & Overflow Saturation section
    render_section_heading("Weekly Alert Budget & Candidate Pool Saturation")
    if bundle.weekly_budget_saturation is not None and not bundle.weekly_budget_saturation.empty:
        sat = bundle.weekly_budget_saturation[
            (bundle.weekly_budget_saturation["evidence_mode"] == "causal")
            & (bundle.weekly_budget_saturation["ranking_method"] == "operational_priority")
        ].sort_values("week_start").copy()
        sat["week_label"] = [f"W{i + 1:02d}" for i in range(len(sat))]
        melted = sat.melt(
            id_vars=["week_start", "week_label"],
            value_vars=["evidence_qualified_in_week", "selected_alerts"],
            var_name="series",
            value_name="count",
        )
        melted["series_label"] = melted["series"].map({
            "evidence_qualified_in_week": "Evidence-Qualified Candidates",
            "selected_alerts": "Selected Alerts (Cap = 3/wk)",
        })
        sat_chart = (
            alt.Chart(melted)
            .mark_bar(cornerRadiusEnd=2)
            .encode(
                x=alt.X("week_label:N", title="Week", sort=sat["week_label"].tolist(), axis=alt.Axis(labelAngle=0)),
                y=alt.Y("count:Q", title="Candidates / Alerts"),
                color=alt.Color(
                    "series_label:N",
                    title="Weekly Pool vs Budget",
                    scale=alt.Scale(
                        domain=["Evidence-Qualified Candidates", "Selected Alerts (Cap = 3/wk)"],
                        range=["#94A3B8", SAFFRON_PRIMARY],
                    ),
                ),
                tooltip=[alt.Tooltip("week_label:N", title="Week"), alt.Tooltip("week_start:N", title="Week Start"), alt.Tooltip("series_label:N", title="Metric"), alt.Tooltip("count:Q", title="Count")],
            )
        )
        st.altair_chart(style_altair_chart(sat_chart, height=230), width="stretch")
        st.caption("Every week (26/26) reaches the official 3-alert/week cap without flood penalty (flood factor = 1.0).")
    else:
        st.info("Budget saturation report not found. Regenerate with `python FULL_CODE/validate_detection.py`.")


def render_feedback_explorer_page(
    bundle: DashboardBundle,
    filtered_fb: pd.DataFrame,
    filter_ctx: dict,
) -> None:
    """Page 3: Searchable multi-channel Feedback Explorer with locality provenance."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Feedback Explorer — Multi-Channel Stream Audit</div>
          <p class="brand-subtitle">
            Search and filter individual feedback records with predicted labels, policy-floored severity, and conservative locality resolution provenance.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    f1, f2, f3, f4 = st.columns([1.6, 1.0, 1.2, 0.9])
    with f1:
        query = st.text_input("Search text or Feedback ID", value="", placeholder="e.g. freezer, worm, Kothrud, FB-...", key="explorer_search")
    with f2:
        channels = ["All Channels", *sorted(bundle.feedback["channel"].dropna().astype(str).unique().tolist())]
        selected_channel = st.selectbox("Channel", channels, index=0, key="explorer_channel")
    with f3:
        tax_opts = ["All Issue Types"] + [
            f"{r.issue_type_id} — {r.issue_type}" for r in bundle.taxonomy.sort_values("issue_type_id").itertuples(index=False)
        ]
        selected_issue = st.selectbox("Issue Category", tax_opts, index=0, key="explorer_issue")
    with f4:
        selected_act = st.selectbox("Actionability", ["All", "Actionable (1)", "Non-Actionable (0)"], index=0, key="explorer_act")

    df = filtered_fb
    if selected_channel != "All Channels":
        df = df[df["channel"] == selected_channel]
    if selected_issue != "All Issue Types":
        issue_code = selected_issue.split(" — ", 1)[0]
        df = df[df["issue_type_id"] == issue_code]
    if selected_act == "Actionable (1)":
        df = df[df["actionable_int"] == 1]
    elif selected_act == "Non-Actionable (0)":
        df = df[df["actionable_int"] == 0]
    if query.strip():
        q = query.strip().lower()
        df = df[
            df["text"].str.lower().str.contains(q, regex=False, na=False)
            | df["feedback_id"].str.lower().str.contains(q, regex=False, na=False)
        ]

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Matching Records", f"{len(df):,}", f"Sidebar scope: {filter_ctx['region']} / {filter_ctx['week_start']}", accent="#0F172A")
    with k2:
        inferred_cnt = int(df["store_id_provenance"].eq("exact_locality_name").sum()) if not df.empty else 0
        render_kpi_card("Locality-Inferred Stores", f"{inferred_cnt:,}", "Exact unambiguous store match", accent=SAFFRON_PRIMARY)
    with k3:
        unres_cnt = int((~df["has_resolved_store"]).sum()) if not df.empty else 0
        render_kpi_card("Unresolved Store IDs", f"{unres_cnt:,}", "Retained without guessing", accent="#0369A1")
    with k4:
        act_cnt = int(df["actionable_int"].sum()) if not df.empty else 0
        render_kpi_card("Actionable Records", f"{act_cnt:,}", "Specific & routable issues", accent="#15803D")

    if df.empty:
        st.info("No feedback records match the current search and filter criteria.")
        return

    prov_labels = {
        "provided": "Provided Store ID",
        "exact_locality_name": "Inferred (Exact Locality)",
        "ambiguous_exact_locality": "Unresolved (Ambiguous Locality)",
        "no_locality_match": "Unresolved (No Locality Match)",
    }
    show = df.sort_values(["created_at_dt", "feedback_id"], ascending=[False, True]).head(300).copy()
    show["Timestamp"] = show["created_at"].astype(str)
    show["Severity"] = show["effective_severity"].str.title()
    show["Actionable"] = show["actionable_int"].map({1: "Yes (1)", 0: "No (0)"})
    show["Store Resolution"] = show["store_id_provenance"].map(lambda p: prov_labels.get(str(p), str(p)))
    rename_map = {
        "feedback_id": "Feedback ID",
        "Timestamp": "Timestamp",
        "week_start": "Week Start",
        "channel": "Channel",
        "region": "Region",
        "store_id_resolved_clean": "Resolved Store ID",
        "Store Resolution": "Store Resolution Provenance",
        "issue_type_id": "Issue Code",
        "issue_type": "Issue Category",
        "owner_function": "Owning Department",
        "Severity": "Severity",
        "Actionable": "Actionable",
        "rating": "Rating",
        "text": "Original Feedback Text",
    }
    cols = [c for c in rename_map if c in show.columns]
    st.dataframe(show[cols].rename(columns=rename_map), width="stretch", hide_index=True)
    if len(df) > 300:
        st.caption(f"Showing most recent 300 of {len(df):,} matching records. Narrow filters or search terms to inspect specific entries.")


def render_owner_routing_page(
    bundle: DashboardBundle,
    filtered_fb: pd.DataFrame,
    filtered_flags: pd.DataFrame,
) -> None:
    """Page 4: Department workload, official taxonomy routing, escalation tiers, and task separation."""
    st.markdown(
        """
        <div class="brand-banner">
          <div class="brand-title">Owner Routing &amp; Operational Policy</div>
          <p class="brand-subtitle">
            Deterministic functional ownership across all 33 official taxonomy categories, separating actionable tasks, watch-only safety signals, and suppressed non-issues.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if filtered_fb.empty:
        st.info("No records match the current sidebar filters.")
        return

    # Classify each filtered feedback record into Task / Watch-Only / Suppressed deterministically
    ops_cat = filtered_fb["is_actionable_category"].eq(1)
    act_mask = filtered_fb["actionable_int"].eq(1)
    hc_mask = filtered_fb["is_high_critical"]
    tasks_cnt = int((ops_cat & act_mask).sum())
    watch_cnt = int((ops_cat & (~act_mask) & hc_mask).sum())
    monitor_cnt = int((ops_cat & (~act_mask) & (~hc_mask)).sum())
    non_issue_cnt = int((~ops_cat).sum())

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Actionable Tasks", f"{tasks_cnt:,}", "Routed to owning departments (L1–L4)", accent="#15803D")
    with k2:
        render_kpi_card("Watch-Only Safety Signals", f"{watch_cnt:,}", "High/critical with actionable=0 (verify first)", accent="#C2410C")
    with k3:
        render_kpi_card("Monitor Only", f"{monitor_cnt:,}", "Low/medium operational with actionable=0", accent="#0369A1")
    with k4:
        render_kpi_card("Suppressed Non-Issues", f"{non_issue_cnt:,}", "NI01–NI03 (zero operational tasks)", accent="#475569")

    # Department workload split by task category
    workload = (
        filtered_fb.assign(
            task_bucket=pd.Series(
                [
                    "Non-Issue (Suppressed)"
                    if cat == 0
                    else (
                        "Actionable Task"
                        if act == 1
                        else ("Watch-Only Safety Signal" if hc else "Monitor Only")
                    )
                    for cat, act, hc in zip(
                        filtered_fb["is_actionable_category"],
                        filtered_fb["actionable_int"],
                        filtered_fb["is_high_critical"],
                    )
                ],
                index=filtered_fb.index,
            )
        )
        .groupby(["owner_function", "task_bucket"], as_index=False)
        .size()
        .rename(columns={"size": "records"})
    )
    render_section_heading("Department Workload by Policy Disposition")
    w_chart = (
        alt.Chart(workload)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            y=alt.Y("owner_function:N", title="Owning Department", axis=alt.Axis(labelLimit=180)),
            x=alt.X("records:Q", title="Feedback Records"),
            color=alt.Color(
                "task_bucket:N",
                title="Disposition",
                scale=alt.Scale(
                    domain=["Actionable Task", "Watch-Only Safety Signal", "Monitor Only", "Non-Issue (Suppressed)"],
                    range=[SAFFRON_PRIMARY, "#B91C1C", "#0369A1", "#94A3B8"],
                ),
            ),
            tooltip=[alt.Tooltip("owner_function:N", title="Department"), alt.Tooltip("task_bucket:N", title="Disposition"), alt.Tooltip("records:Q", title="Records", format=",")],
        )
    )
    st.altair_chart(style_altair_chart(w_chart, height=260), width="stretch")

    # Escalation tier summary table + Official Taxonomy Routing Table
    tab1, tab2, tab3 = st.tabs([
        "Emerging Alert Recommendations",
        "Official Taxonomy Owner Map (33 Categories)",
        "Individual Task / Watch-Only / Non-Issue Preview",
    ])

    with tab1:
        if filtered_flags.empty:
            st.info("No emerging alert recommendations match the active filters.")
        else:
            al = filtered_flags.sort_values(["as_of_week_start", "confidence"], ascending=[False, False]).copy()
            al["effective_severity"] = al["effective_severity"].str.title()
            al["confidence"] = al["confidence"].round(3)
            rename_al = {
                "as_of_week_start": "Week Start",
                "region": "Region",
                "store_id": "Store ID",
                "store_name": "Store Name",
                "owner_function": "Owning Department",
                "issue_type_id": "Issue Code",
                "issue_type": "Issue Category",
                "effective_severity": "Severity",
                "escalation_display": "Escalation Level",
                "confidence": "Heuristic Confidence",
                "recommended_action": "Recommended Action",
            }
            cols = [c for c in rename_al if c in al.columns]
            st.dataframe(al[cols].rename(columns=rename_al), width="stretch", hide_index=True)

    with tab2:
        if bundle.owner_routing_table is not None:
            rt = bundle.owner_routing_table.copy()
            rt["Category Scope"] = rt["is_actionable_category"].map({1: "Operational (IT01–IT30)", 0: "Non-Actionable / Fallback"})
            rt["Policy Floor"] = rt["policy_severity_floor"].astype(str).str.title()
            rename_rt = {
                "issue_type_id": "Issue Code",
                "issue_type": "Issue Category",
                "owner_function": "Owning Department",
                "Policy Floor": "Policy Floor",
                "policy_reason": "Policy Reason",
                "Category Scope": "Scope",
                "store_routing_status": "Default Routing Rule",
                "mapping_source": "Mapping Source",
            }
            cols = [c for c in rename_rt if c in rt.columns]
            st.dataframe(rt[cols].rename(columns=rename_rt), width="stretch", hide_index=True)

    with tab3:
        bucket = st.radio(
            "Filter disposition",
            ["Actionable Tasks", "Watch-Only Safety Signals", "Suppressed Non-Issues"],
            horizontal=True,
            key="routing_bucket_radio",
        )
        if bucket == "Actionable Tasks":
            sub = filtered_fb[ops_cat & act_mask]
        elif bucket == "Watch-Only Safety Signals":
            sub = filtered_fb[ops_cat & (~act_mask) & hc_mask]
        else:
            sub = filtered_fb[~ops_cat]
        sub_head = sub.sort_values(["created_at_dt", "feedback_id"], ascending=[False, True]).head(50)
        if sub_head.empty:
            st.info(f"No records in {bucket} for the active filter.")
        else:
            router = OwnerRouter(bundle.taxonomy)
            recs = [
                {
                    "Feedback ID": r.feedback_id,
                    "Store": r.store_display,
                    "Issue": f"{r.issue_type_id} — {r.issue_type}",
                    "Owner": r.owner_function,
                    "Severity": str(r.effective_severity).title(),
                    "Escalation Level": human_escalation_label(
                        apply_escalation_policy(
                            router.route_issue(r.issue_type_id, r.store_id_resolved_clean),
                            r.effective_severity,
                            r.actionable_int,
                        ).escalation_level
                    ),
                    "Recommended Action": recommend_for_issue(
                        router,
                        r.issue_type_id,
                        r.effective_severity,
                        r.actionable_int,
                        store_id=r.store_id_resolved_clean,
                        supporting_feedback_ids=[r.feedback_id],
                    )["recommended_action"],
                }
                for r in sub_head.itertuples(index=False)
            ]
            st.dataframe(pd.DataFrame(recs), width="stretch", hide_index=True)
