"""Automated one-page weekly regional brief aggregation and HTML rendering (Step 9)."""
from __future__ import annotations

from .aggregator import (
    RANKING_METHODOLOGY,
    VALIDATED_OOF_PRECISION,
    build_regional_weekly_briefs,
    load_validated_oof_precision,
)
from .renderer import render_brief_html, write_brief_bundle

__all__ = [
    "RANKING_METHODOLOGY",
    "VALIDATED_OOF_PRECISION",
    "build_regional_weekly_briefs",
    "load_validated_oof_precision",
    "render_brief_html",
    "write_brief_bundle",
]
