"""Modular Streamlit dashboard package for Saffron Retail Voice-of-Store Engine."""
from __future__ import annotations

from .data_loader import (
    DashboardBundle,
    compute_overview_kpis,
    filter_dashboard_data,
    load_dashboard_bundle,
    reconcile_source_counts,
)
from .theme import (
    HUMAN_ESCALATION_LABELS,
    SEVERITY_COLORS,
    apply_theme,
    human_escalation_label,
)

__all__ = [
    "DashboardBundle",
    "HUMAN_ESCALATION_LABELS",
    "SEVERITY_COLORS",
    "apply_theme",
    "compute_overview_kpis",
    "filter_dashboard_data",
    "human_escalation_label",
    "load_dashboard_bundle",
    "reconcile_source_counts",
]
