"""Step 8.2: Deterministic severity floors, policy enforcement, and escalation tiers."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from .routing import OwnerRoute

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
ORDER_TO_SEVERITY = {rank: label for label, rank in SEVERITY_ORDER.items()}

ESCALATION_LABELS = {
    0: "no_action",
    1: "L1_routine_weekly_action",
    2: "L2_priority_queue",
    3: "L3_urgent_functional_escalation",
    4: "L4_immediate_incident_command",
}

# Advisory targets only — explicitly labelled as non-mandatory recommendations.
SUGGESTED_RESPONSE_TARGETS = {
    "no_action": "Recommended handling: no operational task required; retain for aggregate reporting.",
    "monitor_only": "Recommended handling: log in weekly chatter summary; no direct operational dispatch.",
    "watch_only_safety_review": (
        "Recommended handling: flag for Regional/Store Ops safety watch review (unspecific/unrouted safety signal)."
    ),
    "L1_routine_weekly_action": "Suggested recommendation: address in weekly regional store review.",
    "L2_priority_queue": "Suggested recommendation: functional queue review within 48-72 hours.",
    "L3_urgent_functional_escalation": "Suggested recommendation: urgent functional review within 24 hours.",
    "L4_immediate_incident_command": (
        "Suggested recommendation: immediate same-day escalation to Store Ops / Functional Head and Safety Lead."
    ),
}


@dataclass(frozen=True)
class EscalationDecision:
    input_severity: str
    effective_severity: str
    policy_floor_applied: bool
    severity_fallback_applied: bool
    actionable: int
    is_safety_or_policy_priority: bool
    escalation_level: str
    escalation_priority_rank: int
    operational_task_created: bool
    suggested_response_target: str
    escalation_reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_severity(value: object, default: str = "low") -> tuple[str, bool]:
    """Normalize severity string; return (severity, fallback_applied)."""
    text = "" if value is None or pd.isna(value) else str(value).strip().lower()
    if text in SEVERITY_ORDER:
        return text, False
    return default, True


def normalize_actionable(value: object) -> int:
    """Normalize actionable flag safely to 0 or 1."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return 0
    if isinstance(value, bool):
        return int(value)
    text = str(value).strip().lower()
    if text in {"1", "1.0", "true", "yes"}:
        return 1
    return 0


def apply_escalation_policy(
    route: OwnerRoute,
    severity: object,
    actionable: object,
    is_emerging_alert: bool = False,
) -> EscalationDecision:
    """Determine effective severity (respecting floors) and deterministic escalation tier."""
    floor_sev, _ = normalize_severity(route.policy_severity_floor, default="low")
    raw_sev, sev_fallback = normalize_severity(severity, default=floor_sev)
    if route.issue_type_id == "IT27" and SEVERITY_ORDER[floor_sev] < SEVERITY_ORDER["medium"]:
        floor_sev = "medium"

    if SEVERITY_ORDER[raw_sev] < SEVERITY_ORDER[floor_sev]:
        effective_sev = floor_sev
        floor_applied = True
    else:
        effective_sev = raw_sev
        floor_applied = False

    act = normalize_actionable(actionable)
    # Official constraint: non-issue/non-actionable categories (NI01-NI03) or unmapped fallbacks cannot be actionable.
    if route.is_actionable_category == 0:
        act = 0

    is_safety_policy = (
        route.is_actionable_category == 1
        and (
            SEVERITY_ORDER[effective_sev] >= SEVERITY_ORDER["high"]
            or SEVERITY_ORDER[floor_sev] >= SEVERITY_ORDER["high"]
        )
    )

    if route.is_actionable_category == 0:
        level = "no_action"
        rank = 0
        task_created = False
        reason = "Non-issue or unmapped category (is_actionable_category=0); suppressed from operational tasks."
    elif is_emerging_alert:
        # Emerging alerts cite >=2 distinct evidence IDs and statistical spike; enforce minimum L2 priority.
        sev_rank = SEVERITY_ORDER[effective_sev] + 1  # low->1, medium->2, high->3, critical->4
        rank = max(2, sev_rank)
        level = ESCALATION_LABELS[rank]
        task_created = True
        reason = (
            f"Emerging store alert ({effective_sev}, floor={floor_sev})"
            + (f" [{route.policy_reason}]" if route.policy_reason else "")
        )
    elif act == 0:
        task_created = False
        if is_safety_policy:
            level = "watch_only_safety_review"
            rank = 2
            reason = (
                f"Non-actionable individual feedback with {effective_sev} safety/policy signal; "
                "routed to watch-only review without creating store dispatch task."
            )
        else:
            level = "monitor_only"
            rank = 0
            reason = "Actionable=0 on operational category; suppressed from operational task queue."
    else:
        rank = SEVERITY_ORDER[effective_sev] + 1
        level = ESCALATION_LABELS[rank]
        task_created = True
        reason = (
            f"Actionable {effective_sev} issue (floor={floor_sev})"
            + (f" [{route.policy_reason}]" if route.policy_reason else "")
        )

    return EscalationDecision(
        input_severity=raw_sev,
        effective_severity=effective_sev,
        policy_floor_applied=floor_applied,
        severity_fallback_applied=sev_fallback,
        actionable=act,
        is_safety_or_policy_priority=is_safety_policy,
        escalation_level=level,
        escalation_priority_rank=rank,
        operational_task_created=task_created,
        suggested_response_target=SUGGESTED_RESPONSE_TARGETS[level],
        escalation_reason=reason,
    )
