"""Step 8.1: Issue-to-owner routing built directly from data/issue_taxonomy.csv."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

OFFICIAL_OWNER_FUNCTIONS = (
    "Store Ops",
    "HR",
    "Supply Chain",
    "Merchandising",
    "Digital",
    "None (not actionable)",
)

# Per README: IT23-IT29 are order/app/payment/refund/loyalty issues that do not require a store.
CENTRAL_CHANNEL_ISSUES = frozenset(f"IT{i:02d}" for i in range(23, 30))

# Proposed fallback owner for unrecognized/malformed issue codes (not in official taxonomy).
UNKNOWN_CATEGORY_FALLBACK_OWNER = "Triage / Store Ops Review"
UNRESOLVED_STORE_FALLBACK_NOTE = (
    "Proposed fallback: store unresolved; route to Regional Ops / Triage Queue for store identification."
)


@dataclass(frozen=True)
class OwnerRoute:
    issue_type_id: str
    issue_type: str
    owner_function: str
    policy_severity_floor: str
    policy_reason: str
    is_actionable_category: int
    requires_store_for_routing: bool
    store_routing_status: str
    mapping_source: str
    fallback_note: str

    def to_dict(self) -> dict:
        return asdict(self)


def load_taxonomy_table(taxonomy: pd.DataFrame | str | Path) -> pd.DataFrame:
    """Load and normalize the official issue taxonomy table."""
    if isinstance(taxonomy, (str, Path)):
        df = pd.read_csv(taxonomy, dtype=str, keep_default_na=False)
    else:
        df = taxonomy.copy()
    required = {
        "issue_type_id",
        "issue_type",
        "owner_function",
        "policy_severity_floor",
        "is_actionable_category",
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Taxonomy missing required column(s): {sorted(missing)}")
    df["issue_type_id"] = df["issue_type_id"].fillna("").astype(str).str.strip().str.upper()
    df["issue_type"] = df["issue_type"].fillna("").astype(str).str.strip()
    df["owner_function"] = df["owner_function"].fillna("").astype(str).str.strip()
    df["policy_severity_floor"] = df["policy_severity_floor"].fillna("low").astype(str).str.strip().str.lower()
    if "policy_reason" not in df.columns:
        df["policy_reason"] = ""
    df["policy_reason"] = df["policy_reason"].fillna("").astype(str).str.strip()
    df["is_actionable_category"] = pd.to_numeric(df["is_actionable_category"], errors="coerce").fillna(0).astype(int)
    return df


class OwnerRouter:
    """Deterministic issue-to-owner router preserving official taxonomy assignments."""

    def __init__(self, taxonomy: pd.DataFrame | str | Path):
        self.taxonomy = load_taxonomy_table(taxonomy)
        self._records: dict[str, dict] = {
            row["issue_type_id"]: row for row in self.taxonomy.to_dict("records")
        }

    @property
    def known_issue_types(self) -> list[str]:
        return list(self._records.keys())

    def route_issue(
        self,
        issue_type_id: object,
        store_id: object = None,
    ) -> OwnerRoute:
        """Map an issue category (and optional store_id) to its owning function and routing status."""
        code = "" if issue_type_id is None or pd.isna(issue_type_id) else str(issue_type_id).strip().upper()
        store = "" if store_id is None or pd.isna(store_id) else str(store_id).strip().upper()
        meta = self._records.get(code)
        if meta is None:
            return OwnerRoute(
                issue_type_id=code or "UNKNOWN",
                issue_type="Unknown / unmapped issue category",
                owner_function=UNKNOWN_CATEGORY_FALLBACK_OWNER,
                policy_severity_floor="low",
                policy_reason="",
                is_actionable_category=0,
                requires_store_for_routing=True,
                store_routing_status="unknown_category_triage",
                mapping_source="proposed_fallback",
                fallback_note=(
                    f"Proposed fallback: issue_type_id {code!r} is absent from issue_taxonomy.csv; "
                    f"routed to {UNKNOWN_CATEGORY_FALLBACK_OWNER} as non-actionable until triaged."
                ),
            )

        is_actionable_cat = int(meta["is_actionable_category"])
        owner = str(meta["owner_function"])
        if is_actionable_cat == 0:
            return OwnerRoute(
                issue_type_id=code,
                issue_type=str(meta["issue_type"]),
                owner_function=owner,
                policy_severity_floor=str(meta["policy_severity_floor"]),
                policy_reason=str(meta["policy_reason"]),
                is_actionable_category=0,
                requires_store_for_routing=False,
                store_routing_status="non_issue_no_routing",
                mapping_source="official_taxonomy",
                fallback_note="",
            )

        requires_store = code not in CENTRAL_CHANNEL_ISSUES
        if not requires_store:
            status = "store_linked_central_channel" if store else "central_channel_routable"
            note = ""
            source = "official_taxonomy"
        elif store:
            status = "store_routed"
            note = ""
            source = "official_taxonomy"
        else:
            status = "unresolved_store_needs_regional_triage"
            note = UNRESOLVED_STORE_FALLBACK_NOTE
            source = "official_taxonomy_with_unresolved_store_fallback"

        return OwnerRoute(
            issue_type_id=code,
            issue_type=str(meta["issue_type"]),
            owner_function=owner,
            policy_severity_floor=str(meta["policy_severity_floor"]),
            policy_reason=str(meta["policy_reason"]),
            is_actionable_category=1,
            requires_store_for_routing=requires_store,
            store_routing_status=status,
            mapping_source=source,
            fallback_note=note,
        )

    def routing_table(self) -> pd.DataFrame:
        """Return the full category-to-owner routing table plus documented unknown fallback."""
        rows = [self.route_issue(code, store_id="ST-EXAMPLE").to_dict() for code in self.known_issue_types]
        rows.append(self.route_issue("UNKNOWN", store_id="").to_dict())
        return pd.DataFrame(rows)
