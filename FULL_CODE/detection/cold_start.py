"""Self-contained static keyword cold-start rules matching baseline/baseline.py.

Used only for early weeks before any supervised training fold is available, so
FULL_CODE/detect.py never needs to import baseline/baseline.py from outside FULL_CODE/.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

_RULES = [
    ("NI03", r"click|subscribe|telegram|crypto|loan|earn \d+|kamao|sambaadhi|kamva|youtube|instagram for"),
    ("IT18", r"allerg|ingredient|label|declare|veg dot"),
    ("IT17", r"worm|insect|keed|puzhu|kide|stone|pathar|dagad|glass piece|kaanch|glass thundu|hair|mudi|metal pin"),
    ("IT04", r"abus|gaali|shivya|thitt|harass|shout|chilla|kathi|orad|misbehav|badtameez|uddhat|chor\b|thief|thirudan|push|dhakka|thalli"),
    ("IT10", r"freez|frzr|chiller|melt|pighal|urugi|vitalun|thaw|not cold|cooling"),
    ("IT06", r"cockroach|karappan|jhur|\brats?\b|chuh|undir|\beli\b|flies|makkhi|mashya|pest|filthy|unhygien|hygiene|washroom|badbu|naatram|ghaan"),
    ("IT08", r"slip|fisal|vazhuk|ghasar|wire|shock|current|fire exit|wet floor|geela|caution"),
    ("IT09", r"leak|tapak|ozhug|galt|seepage|seelan|ceiling|chhat|roof|drip"),
    ("IT16", r"expir|use-by|fefo"),
    ("IT27", r"debit|deduct|kat gaye|cut aay|katle|upi|payment fail|charged twice"),
    ("IT28", r"refund"),
    ("IT29", r"points|coupon|rewards"),
    ("IT26", r"\bapp\b|otp|website|login|logout|crash"),
    ("IT24", r"missing|wrong item|galat saman|thappana porul|chukicha saaman|substitut|different brand|instead of"),
    ("IT25", r"broken|damag|toot|udanj|futl|crushed|leaked|leaking"),
    ("IT23", r"deliver|slot"),
    ("IT19", r"shelf tag|price tag|shelf price|tag "),
    ("IT20", r"offer|bogo|buy 1|% off|combo|promo|discount"),
    ("IT30", r"scan|twice|double|do baar|rendu dhadava|don vela|wazan|vajan|weight"),
    ("IT12", r"carry bag|paper bag|packing"),
    ("IT13", r"parking|ramp|closed|band kar|opened late|timing"),
    ("IT11", r"\bac\b|lift|escalator|weighing|card machine|lights?\b|printer"),
    ("IT14", r"out of stock|oos|empty|khaali|kaali|rikam|not available|khatam|theern|sampla|restock"),
    ("IT15", r"rotten|stale|sade|azhugi|sadle|baasi|shila|black spot|vegetable|sabzi|bhaji|kaaikari"),
    ("IT21", r"saffron select|saffron kitchen"),
    ("IT22", r"please keep|rakho|vechu kudunga|theva|range|variety"),
    ("IT05", r"salary|sambalam|pagar|weekly off|incentive|uniform"),
    ("IT02", r"absent|understaff|short of staff|no staff|nobody|koi nahi|yaarum illa|konich"),
    ("IT01", r"queue|line|billing|counter|\bq\b|rang\b"),
    ("IT07", r"carton|mess|bikhr|kalanju|pasara|trolley|godown"),
    ("IT03", r"staff|attitude|ignore|shrug"),
    ("NI01", r"good|great|nice|love|best|thank|accha|nalla|chhan|happy|fresh|excellent"),
]
_COMPILED_RULES = [(issue, re.compile(pattern, re.I)) for issue, pattern in _RULES]
_CRITICAL_WORDS = re.compile(
    r"hospital|sick|poisoning|injur|stitch|doctor|reaction|rashes|beemar|vaanthi|aajari|harass",
    re.I,
)
_NON_ISSUE = {"NI01", "NI02", "NI03"}


def classify_cold_start_text(text: str) -> str:
    for issue, pattern in _COMPILED_RULES:
        if pattern.search(text):
            return issue
    return "NI02"


def label_cold_start(feedback: pd.DataFrame, tax_index: pd.DataFrame) -> pd.DataFrame:
    """Apply static keyword baseline rules without any training labels."""
    text = feedback["text"].fillna("").astype(str)
    out = feedback.copy()
    out["issue_type_id"] = text.map(classify_cold_start_text)
    floor = out["issue_type_id"].map(tax_index["policy_severity_floor"].astype(str).str.lower())
    sev = np.where(floor == "high", "high", "medium")
    sev = np.where(out["issue_type_id"].isin(_NON_ISSUE), "low", sev)
    sev = np.where(text.str.contains(_CRITICAL_WORDS) & (floor == "high"), "critical", sev)
    out["severity"] = sev
    out["actionable"] = ((~out["issue_type_id"].isin(_NON_ISSUE)) & (text.str.len() > 40)).astype(int)
    return out
