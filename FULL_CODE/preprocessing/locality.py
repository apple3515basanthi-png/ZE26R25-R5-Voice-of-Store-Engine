"""Exact store-locality candidates with explicit provenance and no ID mutation."""
from __future__ import annotations

import re
from collections import defaultdict

import pandas as pd

from .text import normalize_text


def locality_from_store_name(store_name: str) -> str:
    """Extract the locality suffix from e.g. 'Saffron Market Kothrud'."""
    pieces = str(store_name).strip().split(" ", 2)
    return pieces[2].strip() if len(pieces) == 3 else ""


def add_locality_inference(feedback: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """Add inferred/resolved metadata while leaving the input store_id untouched.

    A missing store ID is inferred only when exactly one store locality occurs
    as a whole-word, case-insensitive substring. Ambiguous candidates are
    reported but never resolved. The inferred ID is not a classifier feature.
    """
    for col in ("feedback_id", "store_id", "text"):
        if col not in feedback:
            raise ValueError(f"feedback is missing required column: {col}")
    for col in ("store_id", "store_name"):
        if col not in stores:
            raise ValueError(f"store_master is missing required column: {col}")
    by_locality: dict[str, set[str]] = defaultdict(set)
    for row in stores[["store_id", "store_name"]].itertuples(index=False):
        locality = normalize_text(locality_from_store_name(row.store_name))
        if locality:
            by_locality[locality].add(str(row.store_id))
    compiled = [(loc, sorted(ids), re.compile(r"(?<!\w)" + re.escape(loc) + r"(?!\w)"))
                for loc, ids in by_locality.items()]

    result = feedback.copy()
    original = result.store_id
    inferred = []
    resolved = []
    provenance = []
    candidate_ids_col = []
    matched_localities = []
    for sid, text in zip(original, result.text):
        original_id = "" if pd.isna(sid) else str(sid).strip()
        if original_id:
            inferred.append(pd.NA)
            resolved.append(original_id)
            provenance.append("provided")
            candidate_ids_col.append("")
            matched_localities.append("")
            continue
        normalized = normalize_text(text)
        hits = [(loc, ids) for loc, ids, rx in compiled if rx.search(normalized)]
        candidates = sorted({candidate for _, ids in hits for candidate in ids})
        locs = sorted({loc for loc, _ in hits})
        candidate_ids_col.append(";".join(candidates))
        matched_localities.append(";".join(locs))
        if len(candidates) == 1:
            inferred.append(candidates[0])
            resolved.append(candidates[0])
            provenance.append("exact_locality_name")
        elif len(candidates) > 1:
            inferred.append(pd.NA)
            resolved.append(pd.NA)
            provenance.append("ambiguous_exact_locality")
        else:
            inferred.append(pd.NA)
            resolved.append(pd.NA)
            provenance.append("no_locality_match")
    result["store_id_original"] = original
    result["store_id_inferred"] = pd.Series(inferred, index=result.index, dtype="string")
    result["store_id_resolved"] = pd.Series(resolved, index=result.index, dtype="string")
    result["store_id_provenance"] = provenance
    result["store_id_candidate_ids"] = candidate_ids_col
    result["store_locality_match"] = matched_localities
    return result
