"""Load the reviewed public-metrics snapshot used by the report fallback."""
from __future__ import annotations

import json
import hashlib
from copy import deepcopy
from pathlib import Path

import pandas as pd


SNAPSHOT_RELATIVE_PATH = Path("FULL_CODE") / "evaluation" / "evaluation_snapshot.json"


def load_evaluation_snapshot(root: Path) -> dict | None:
    """Return the provenance-labelled snapshot, or ``None`` when unavailable."""
    path = Path(root) / SNAPSHOT_RELATIVE_PATH
    if not path.is_file():
        return None
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    if snapshot.get("snapshot_kind") != "validated_public_metrics_reference":
        raise ValueError(f"Unrecognized evaluation snapshot format: {path}")
    if not isinstance(snapshot.get("dashboard_metrics"), dict):
        raise ValueError(f"Evaluation snapshot is missing dashboard_metrics: {path}")
    return snapshot


def submission_hashes(root: Path) -> dict[str, str | None]:
    """Hash the three official files when present, without reading their contents into reports."""
    result: dict[str, str | None] = {}
    for name in ("R5_predictions.csv", "R5_emerging_flags.csv", "detector_cmd.txt"):
        path = Path(root) / "submission" / name
        if not path.is_file():
            result[name] = None
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result[name] = digest
    return result


def snapshot_dashboard_payload(snapshot: dict, root: Path | None = None) -> tuple[dict, pd.DataFrame | None]:
    """Copy metrics/comparison data and attach a clear snapshot provenance label."""
    metrics = deepcopy(snapshot["dashboard_metrics"])
    provenance = deepcopy(snapshot.get("provenance", {}))
    expected_hashes = provenance.get("submission_sha256", {})
    actual_hashes = submission_hashes(root) if root is not None else {}
    provenance["matches_current_submission"] = bool(expected_hashes) and expected_hashes == actual_hashes
    metrics["evaluation_provenance"] = {
        "source": "versioned public evaluation snapshot",
        "snapshot_file": str(SNAPSHOT_RELATIVE_PATH),
        "freshly_computed": False,
        "snapshot_version": snapshot.get("snapshot_version"),
        **provenance,
    }
    rows = snapshot.get("dashboard_metrics", {}).get("baseline_comparison", [])
    comparison = pd.DataFrame(rows) if rows else None
    return metrics, comparison
