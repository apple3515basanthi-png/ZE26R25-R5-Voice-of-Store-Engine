"""Saffron Retail — Voice-of-Store Intelligence Engine Streamlit Dashboard (Step 11)."""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from dashboard.data_loader import (
    UNRESOLVED_REGION_LABEL,
    filter_dashboard_data,
    get_cached_bundle,
)
from dashboard.overview import render_executive_overview
from dashboard.pages_operational import (
    render_emerging_issues_page,
    render_feedback_explorer_page,
    render_owner_routing_page,
)
from dashboard.pages_reports import (
    render_model_performance_page,
    render_regional_briefs_page,
)
from dashboard.theme import apply_theme

PAGES = [
    "Executive Overview",
    "Emerging Issues",
    "Feedback Explorer",
    "Owner Routing",
    "Regional Weekly Briefs",
    "Model Performance",
]


def main() -> None:
    st.set_page_config(
        page_title="Saffron Retail — Voice-of-Store Engine",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    apply_theme()

    try:
        bundle = get_cached_bundle(str(ROOT))
    except FileNotFoundError as exc:
        st.error(f"Required project dataset/submission file is missing: {exc}")
        st.stop()

    with st.sidebar:
        st.markdown("## Saffron Retail Group")
        st.caption("Voice-of-Store Intelligence Engine")
        st.divider()

        page = st.radio("Navigation", PAGES, index=0)
        st.divider()
        st.markdown("### Scope Filters")

        official_regions = sorted(bundle.stores["region"].astype(str).unique().tolist())
        region_options = ["All Regions", *official_regions, UNRESOLVED_REGION_LABEL]
        selected_region = st.selectbox("Region", region_options, index=0)

        cal_weeks = bundle.calendar["week_start"].dt.strftime("%Y-%m-%d").tolist()
        week_options = ["All Weeks", *cal_weeks]
        selected_week = st.selectbox("Reporting Week (Monday)", week_options, index=0)

        stores_scope = bundle.stores
        if selected_region in official_regions:
            stores_scope = stores_scope[stores_scope["region"] == selected_region]
        store_pairs = sorted(zip(stores_scope["store_id"].astype(str), stores_scope["store_name"].astype(str)))
        store_labels = {"All Stores": "All Stores", **{sid: f"{sid} — {name}" for sid, name in store_pairs}}
        selected_store = st.selectbox(
            "Store",
            options=list(store_labels.keys()),
            format_func=lambda k: store_labels[k],
            index=0,
        )

        selected_severity = st.selectbox(
            "Severity",
            ["All Severities", "Critical", "High", "Medium", "Low"],
            index=0,
        )

        st.divider()
        st.caption("Offline local engine · Zero external APIs")

    if bundle.missing_optional_artifacts:
        cmds = " | ".join(sorted({item["command"] for item in bundle.missing_optional_artifacts}))
        missing_names = ", ".join(item["artifact"] for item in bundle.missing_optional_artifacts)
        st.warning(f"Some optional generated artifacts are missing ({missing_names}). Regenerate with: `{cmds}`")

    filtered_fb, filtered_flags, filter_ctx = filter_dashboard_data(
        bundle,
        region=selected_region,
        week_start=selected_week,
        store_id=selected_store,
        severity=selected_severity,
    )

    if page == "Executive Overview":
        render_executive_overview(bundle, filtered_fb, filtered_flags, filter_ctx)
    elif page == "Emerging Issues":
        render_emerging_issues_page(bundle, filtered_flags, filter_ctx)
    elif page == "Feedback Explorer":
        render_feedback_explorer_page(bundle, filtered_fb, filter_ctx)
    elif page == "Owner Routing":
        render_owner_routing_page(bundle, filtered_fb, filtered_flags)
    elif page == "Regional Weekly Briefs":
        render_regional_briefs_page(bundle, filter_ctx)
    else:
        render_model_performance_page(bundle)


if __name__ == "__main__":
    main()
