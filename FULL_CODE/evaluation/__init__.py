"""Consolidated system evaluation and baseline comparison (Step 10)."""
from __future__ import annotations

from .consolidator import (
    REQUIRED_REPORT_SOURCES,
    build_baseline_comparison,
    compute_improvement,
    consolidate_evaluation,
    render_evaluation_summary_markdown,
)

__all__ = [
    "REQUIRED_REPORT_SOURCES",
    "build_baseline_comparison",
    "compute_improvement",
    "consolidate_evaluation",
    "render_evaluation_summary_markdown",
]
