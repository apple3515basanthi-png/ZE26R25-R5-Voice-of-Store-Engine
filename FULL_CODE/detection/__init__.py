"""Causal data foundation for RT-05 emerging-issue detection."""

from .foundation import (
    add_historical_baselines,
    aggregate_weekly_as_of,
    audit_baseline_flag_evidence,
    generate_causal_predictions,
)

__all__ = ["add_historical_baselines", "aggregate_weekly_as_of",
           "audit_baseline_flag_evidence", "generate_causal_predictions"]
