"""Enterprise light-canvas styling, dark-navy sidebar, saffron accents, and Altair helpers."""
from __future__ import annotations

import html

import altair as alt
import streamlit as st

NAVY_BG = "#0F172A"
NAVY_SURFACE = "#1E293B"
SAFFRON_PRIMARY = "#D97706"
SAFFRON_DARK = "#B45309"
SAFFRON_SOFT = "#FEF3C7"
CANVAS_BG = "#F8FAFC"
CARD_BG = "#FFFFFF"
BORDER_COLOR = "#E2E8F0"
TEXT_PRIMARY = "#0F172A"
TEXT_MUTED = "#475569"

# Accessible, high-contrast colors paired with explicit text labels everywhere.
SEVERITY_COLORS: dict[str, str] = {
    "critical": "#B91C1C",
    "high": "#C2410C",
    "medium": "#A16207",
    "low": "#0369A1",
}

SEVERITY_DISPLAY_ORDER = ["critical", "high", "medium", "low"]

HUMAN_ESCALATION_LABELS: dict[str, str] = {
    "L4_immediate_incident_command": "L4 — Immediate Incident Command",
    "L3_urgent_functional_escalation": "L3 — Urgent Functional Escalation",
    "L2_priority_queue": "L2 — Priority Functional Queue",
    "L1_routine_weekly_action": "L1 — Routine Weekly Action",
    "watch_only_safety_review": "Watch-Only Safety Review (Unconfirmed)",
    "monitor_only": "Monitor Only (No Dispatch)",
    "no_action": "No Operational Action",
}


def human_escalation_label(code: object) -> str:
    text = "" if code is None else str(code).strip()
    return HUMAN_ESCALATION_LABELS.get(text, text or "Unassigned")


def apply_theme() -> None:
    """Enforce consistent light main canvas/header/tables with dark-navy sidebar and saffron accents."""
    st.markdown(
        f"""
        <style>
          html, body, .stApp {{
            background-color: {CANVAS_BG} !important;
            color: {TEXT_PRIMARY} !important;
          }}
          header[data-testid="stHeader"] {{
            background-color: {CANVAS_BG} !important;
            border-bottom: 1px solid {BORDER_COLOR};
          }}
          header[data-testid="stHeader"] * {{
            color: {TEXT_PRIMARY} !important;
          }}
          .block-container {{
            padding-top: 2rem !important;
            padding-bottom: 1.5rem !important;
            max-width: 1400px;
          }}
          /* Dark navy sidebar */
          section[data-testid="stSidebar"] {{
            background-color: {NAVY_BG} !important;
            border-right: 1px solid {NAVY_SURFACE};
          }}
          section[data-testid="stSidebar"] {{
    color: #F8FAFC !important;
    }}

    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {{
    color: #F8FAFC !important;
    }}
          /* Keep sidebar navigation compact while leaving controls easy to reach. */
          section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {{
            gap: 0.5rem;
          }}
          section[data-testid="stSidebar"] hr {{
            margin: 0.25rem 0;
          }}
          section[data-testid="stSidebar"] h2 {{
            font-size: 1.12rem;
            line-height: 1.3;
            margin: 0.1rem 0;
          }}
          section[data-testid="stSidebar"] .stSelectbox label,
          section[data-testid="stSidebar"] .stRadio label {{
            color: #CBD5E1 !important;
            font-weight: 600;
            font-size: 0.84rem;
          }}
          section[data-testid="stSidebar"] [data-baseweb="select"] > div {{
          background-color: #F8FAFC !important;
          border: 1px solid #CBD5E1 !important;
          color: #0F172A !important;
          min-height: 2.65rem;
        }}

         section[data-testid="stSidebar"] [data-baseweb="select"],
         section[data-testid="stSidebar"] [data-baseweb="select"] * {{
         color: #0F172A !important;
         -webkit-text-fill-color: #0F172A !important;
        }}
          section[data-testid="stSidebar"] div[data-baseweb="select"] input,
          section[data-testid="stSidebar"] div[data-baseweb="select"] [role="combobox"],
          section[data-testid="stSidebar"] div[data-baseweb="select"] [data-baseweb="tag"] {{
            color: #0F172A !important;
            caret-color: #0F172A !important;
          }}
          section[data-testid="stSidebar"] div[data-baseweb="select"] input::placeholder {{
            color: #475569 !important;
            opacity: 1;
          }}
          section[data-testid="stSidebar"] div[data-baseweb="select"] svg {{
            color: #334155 !important;
            fill: #334155 !important;
            opacity: 1 !important;
          }}
          section[data-testid="stSidebar"] div[data-baseweb="select"]:focus-within > div {{
            border-color: #D97706 !important;
            box-shadow: 0 0 0 2px rgba(217, 119, 6, 0.28) !important;
          }}
          body div[data-baseweb="popover"],
          body div[data-baseweb="menu"],
          body ul[role="listbox"] {{
            background: #F8FAFC !important;
            color: #0F172A !important;
            border: 1px solid #CBD5E1 !important;
          }}
          body [role="option"] {{
            background: #F8FAFC !important;
            color: #0F172A !important;
          }}
          body [role="option"]:hover,
          body [role="option"][data-highlighted="true"] {{
            background: #E2E8F0 !important;
            color: #0F172A !important;
          }}
          body [role="option"][aria-selected="true"] {{
            background: #DBEAFE !important;
            color: #0F172A !important;
            font-weight: 700;
          }}
          section[data-testid="stSidebar"] [role="option"] {{
            color: #0F172A !important;
          }}
          section[data-testid="stSidebar"] [role="option"]:hover,
          section[data-testid="stSidebar"] [role="option"][aria-selected="true"] {{
            background: #DBEAFE !important;
          }}
          body div[data-baseweb="popover"] input,
          body div[data-baseweb="popover"] input::placeholder {{
            color: #0F172A !important;
            opacity: 1;
          }}
          section[data-testid="stSidebar"] div[data-baseweb="tag"] {{
            background: #DBEAFE !important;
            border-color: #93C5FD !important;
          }}
          section[data-testid="stSidebar"] div[data-baseweb="tag"] svg {{
            color: #0F172A !important;
            fill: #0F172A !important;
          }}
          /* Main canvas widgets, tabs, dataframes stay crisp light */
          [data-testid="stMain"] div[data-baseweb="select"] > div,
          [data-testid="stMain"] input {{
            background-color: {CARD_BG} !important;
            color: {TEXT_PRIMARY} !important;
            border-color: #CBD5E1 !important;
          }}
          [data-testid="stDataFrame"] {{
            background-color: {CARD_BG} !important;
            border: 1px solid {BORDER_COLOR};
            border-radius: 6px;
          }}
          .brand-banner {{
            background: {CARD_BG};
            border: 1px solid {BORDER_COLOR};
            border-left: 5px solid {SAFFRON_PRIMARY};
            border-radius: 8px;
            padding: 14px 16px;
            margin-bottom: 10px;
            overflow: visible;
          }}
          .brand-title {{
            font-size: clamp(1.12rem, 1.6vw, 1.38rem);
            font-weight: 700;
            color: {TEXT_PRIMARY};
            margin: 0 0 2px 0;
            line-height: 1.35;
            overflow-wrap: anywhere;
          }}
          .brand-subtitle {{
            font-size: 0.88rem;
            color: {TEXT_MUTED};
            margin: 0;
          }}
          .kpi-card {{
            background: {CARD_BG};
            border: 1px solid {BORDER_COLOR};
            border-top: 3px solid {SAFFRON_PRIMARY};
            border-radius: 8px;
            padding: 12px 13px;
            min-height: 126px;
            height: 100%;
            display: flex;
            flex-direction: column;
            justify-content: flex-start;
            gap: 5px;
            box-sizing: border-box;
            margin-bottom: 6px;
            overflow: visible;
          }}
          .kpi-label {{
            font-size: 0.74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: {TEXT_MUTED};
            margin-bottom: 4px;
            line-height: 1.2;
          }}
          .kpi-value {{
            font-size: clamp(1.08rem, 1.5vw, 1.48rem);
            font-weight: 700;
            color: {TEXT_PRIMARY};
            line-height: 1.22;
            overflow-wrap: anywhere;
          }}
          .kpi-sub {{
            font-size: 0.75rem;
            color: {TEXT_MUTED};
            margin-top: 2px;
            line-height: 1.32;
            overflow-wrap: anywhere;
          }}
          @media (max-width: 1100px) {{
            .kpi-card {{ min-height: 138px; padding: 10px; }}
            .kpi-value {{ font-size: 1.08rem; }}
            .kpi-sub {{ font-size: 0.70rem; }}
          }}
          .section-heading {{
            font-size: 1.00rem;
            font-weight: 700;
            color: {TEXT_PRIMARY};
            border-left: 4px solid {SAFFRON_PRIMARY};
            padding-left: 9px;
            margin: 12px 0 6px 0;
          }}
          .scope-banner {{
            background: #FFFBEB;
            border: 1px solid #FCD34D;
            border-radius: 6px;
            padding: 8px 12px;
            font-size: 0.83rem;
            color: #78350F;
            margin: 4px 0 10px 0;
            line-height: 1.35;
          }}
          .detail-card {{
            background: {CARD_BG};
            border: 1px solid {BORDER_COLOR};
            border-radius: 8px;
            padding: 12px 14px;
            margin-bottom: 8px;
          }}
          .quote-card {{
            background: #F8FAFC;
            border: 1px solid {BORDER_COLOR};
            border-left: 3px solid {SAFFRON_DARK};
            border-radius: 6px;
            padding: 8px 11px;
            margin-bottom: 6px;
            font-size: 0.86rem;
            color: {TEXT_PRIMARY};
          }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def style_altair_chart(chart: alt.Chart | alt.LayerChart, height: int | None = None) -> alt.Chart | alt.LayerChart:
    """Apply consistent crisp light-canvas styling, readable dark axis text, and zero grid clutter."""
    styled = chart
    if height is not None:
        styled = styled.properties(height=height)
    return (
        styled.configure(background=CARD_BG, padding={"left": 8, "right": 10, "top": 8, "bottom": 6})
        .configure_view(strokeWidth=0, fill=CARD_BG)
        .configure_axis(
            labelColor="#1E293B",
            titleColor=TEXT_PRIMARY,
            gridColor="#E2E8F0",
            domainColor="#CBD5E1",
            tickColor="#CBD5E1",
            labelFontSize=11,
            titleFontSize=12,
            titleFontWeight=600,
        )
        .configure_legend(
            labelColor="#1E293B",
            titleColor=TEXT_PRIMARY,
            labelFontSize=11,
            titleFontSize=11,
            orient="top",
        )
    )


def render_kpi_card(label: str, value: str, subtext: str = "", accent: str = SAFFRON_PRIMARY) -> None:
    """Render an equal-height enterprise KPI card."""
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top-color: {html.escape(accent)};">
          <div class="kpi-label">{html.escape(label)}</div>
          <div class="kpi-value">{html.escape(value)}</div>
          <div class="kpi-sub">{html.escape(subtext)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section_heading(title: str) -> None:
    st.markdown(f'<div class="section-heading">{html.escape(title)}</div>', unsafe_allow_html=True)
