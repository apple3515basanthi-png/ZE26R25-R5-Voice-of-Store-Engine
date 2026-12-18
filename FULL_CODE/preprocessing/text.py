"""Conservative text normalization and validation-only duplicate grouping."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Iterable


_WHITESPACE = re.compile(r"\s+", flags=re.UNICODE)
_TOKEN = re.compile(r"\w+(?:['’]\w+)*|[^\w\s]", flags=re.UNICODE)


def normalize_text(value) -> str:
    """NFKC, casefold, and collapse whitespace; keep punctuation, emoji and words.

    This is a derived view. Callers should keep and report the original text
    separately. No stopwords, accents, negation, or symbols are removed.
    """
    if value is None:
        return ""
    try:
        if value != value:  # NaN / pandas.NA-safe check without importing pandas
            return ""
    except (TypeError, ValueError):
        return ""
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return _WHITESPACE.sub(" ", text).strip()


def tokenize_text(value) -> list[str]:
    """Unicode word and punctuation tokens; emoji symbols remain tokens too."""
    return _TOKEN.findall(normalize_text(value))


def normalized_duplicate_group_id(value) -> str:
    """Stable group key for validation only, never a classifier input."""
    normalized = normalize_text(value)
    digest = hashlib.blake2b(normalized.encode("utf-8"), digest_size=10).hexdigest()
    return f"TXT-{digest}"


def add_duplicate_groups(frame, text_col: str = "text"):
    """Return a copy with normalized text and a stable duplicate group ID."""
    if text_col not in frame.columns:
        raise ValueError(f"Missing text column: {text_col}")
    result = frame.copy()
    result["text_normalized_for_validation"] = result[text_col].map(normalize_text)
    result["normalized_duplicate_group"] = result[text_col].map(normalized_duplicate_group_id)
    return result


def duplicate_group_ids(values: Iterable) -> list[str]:
    """Convenience function returning one validation group ID per text value."""
    return [normalized_duplicate_group_id(value) for value in values]
