"""Aggregations over app-owned live records; never mixed into evaluation metrics."""
from __future__ import annotations

from collections import Counter
from typing import Iterable


def summarize_live_feedback(records: Iterable[dict]) -> dict:
    """Summarize new records without altering historical dashboard artifacts."""
    rows = list(records)
    departments = Counter(row["owner_function"] for row in rows)
    priorities = Counter(str(row["priority_rank"]) for row in rows)
    return {
        "source": "live_unscored",
        "total_new_feedback": len(rows),
        "operational_issues": sum(not str(row["issue_type_id"]).startswith("NI") for row in rows),
        "actionable_feedback": sum(bool(row["actionable"]) for row in rows),
        "high_critical_feedback": sum(row["severity"] in {"high", "critical"} for row in rows),
        "department_distribution": dict(sorted(departments.items())),
        "priority_distribution": dict(sorted(priorities.items())),
        "affected_stores": len({row["store_id_resolved"] for row in rows if row.get("store_id_resolved")}),
    }
