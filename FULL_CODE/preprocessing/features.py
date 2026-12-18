"""Fold-fitted sparse text and context feature pipelines."""
from __future__ import annotations

import re
import unicodedata

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, MaxAbsScaler, OneHotEncoder

from .text import normalize_text, tokenize_text


_TRUNCATION = re.compile(r"(?:\.\.\.|…|\[\s*inaudible\s*\]|\b(?:contd|cont\.)\b)", re.I)
_STAFF_SHORTHAND = re.compile(r"\b(?:frzr|grn|oos|fefo|sm|amc)\b", re.I)
_REPEATED_LETTER = re.compile(r"([a-z])\1{1,}", re.I)
_WORD_TOKEN = re.compile(r"\w+(?:['’]\w+)*|[^\w\s]", re.UNICODE)
_CONTEXT_NUMERIC = [
    "rating_value", "rating_missing", "text_length_chars", "token_count",
    "punctuation_count", "punctuation_ratio", "question_mark_count",
    "exclamation_count", "has_punctuation", "repeated_letter_runs",
    "repeated_letter_extra_chars", "has_repeated_letters", "has_truncation_cue",
    "staff_shorthand_count", "has_staff_shorthand",
]


def _as_text(value) -> str:
    return "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value)


def _context_for_text(raw_text: str, rating) -> dict:
    raw = _as_text(raw_text)
    normalized = normalize_text(raw)
    tokens = tokenize_text(normalized)
    try:
        rating_num = float(rating) if rating is not None and str(rating).strip() else np.nan
    except (TypeError, ValueError):
        rating_num = np.nan
    rating_missing = pd.isna(rating_num) or not 1 <= float(rating_num) <= 5 or float(rating_num) % 1 != 0
    punct = [c for c in normalized if unicodedata.category(c).startswith("P")]
    runs = list(_REPEATED_LETTER.finditer(normalized))
    shorthand = _STAFF_SHORTHAND.findall(normalized)
    return {
        "text_normalized": normalized,
        "rating_value": 0.0 if rating_missing else float(rating_num),
        "rating_missing": int(rating_missing),
        "text_length_chars": len(raw),
        "token_count": len([t for t in tokens if re.search(r"\w", t, re.UNICODE)]),
        "punctuation_count": len(punct),
        "punctuation_ratio": len(punct) / max(1, len(normalized)),
        "question_mark_count": normalized.count("?"),
        "exclamation_count": normalized.count("!"),
        "has_punctuation": int(bool(punct)),
        "repeated_letter_runs": len(runs),
        "repeated_letter_extra_chars": sum(len(m.group(0)) - 1 for m in runs),
        "has_repeated_letters": int(bool(runs)),
        "has_truncation_cue": int(bool(_TRUNCATION.search(normalized))),
        "staff_shorthand_count": len(shorthand),
        "has_staff_shorthand": int(bool(shorthand)),
    }


def prepare_feature_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return only model-safe text/context columns; IDs and dates are excluded."""
    if "text" not in frame.columns:
        raise ValueError("feedback frame must include the original 'text' column")
    texts = frame.text.tolist()
    if "rating" in frame.columns:
        ratings = pd.to_numeric(frame.rating, errors="coerce").tolist()
    else:
        ratings = [None] * len(frame)
    prepared = pd.DataFrame([_context_for_text(text, rating) for text, rating in zip(texts, ratings)], index=frame.index)
    if "channel" in frame.columns:
        channel = frame.channel
    else:
        channel = pd.Series([None] * len(frame), index=frame.index)
    prepared["channel"] = channel.map(lambda value: "__MISSING__" if pd.isna(value) or not str(value).strip() else str(value).strip().casefold())
    return prepared[["text_normalized", "channel", *_CONTEXT_NUMERIC]]


def make_word_vectorizer(max_features: int = 100_000) -> TfidfVectorizer:
    """Word TF-IDF, unigrams and bigrams, retaining punctuation/emoji tokens."""
    return TfidfVectorizer(
        analyzer="word", tokenizer=tokenize_text, token_pattern=None,
        preprocessor=None, lowercase=False, strip_accents=None,
        ngram_range=(1, 2), max_features=max_features, min_df=1,
        sublinear_tf=True, dtype=np.float32,
    )


def make_character_vectorizer(max_features: int = 250_000) -> TfidfVectorizer:
    """Character TF-IDF, 3–5 grams, retaining punctuation and emoji sequences."""
    return TfidfVectorizer(
        analyzer="char", preprocessor=None, lowercase=False,
        ngram_range=(3, 5), max_features=max_features, min_df=1,
        sublinear_tf=True, dtype=np.float32,
    )


def make_feature_pipeline(
    word_max_features: int = 100_000,
    char_max_features: int = 250_000,
    feature_set: str = "word_char_context",
) -> Pipeline:
    """Create sparse features whose vocabularies fit only on ``fit`` data.

    Fit one fresh pipeline inside each training fold, then call transform on
    that fold's validation rows. The returned matrix excludes feedback/store
    IDs and dates; channel, rating and permitted text-derived context remain.
    OneHotEncoder ignores unseen channel values and empty text yields zero text
    features safely.
    """
    allowed = {"word", "char", "word_char", "word_char_context"}
    if feature_set not in allowed:
        raise ValueError(f"feature_set must be one of {sorted(allowed)}")
    transformers = []
    if feature_set in {"word", "word_char", "word_char_context"}:
        transformers.append(("word_tfidf", make_word_vectorizer(word_max_features), "text_normalized"))
    if feature_set in {"char", "word_char", "word_char_context"}:
        transformers.append(("char_tfidf", make_character_vectorizer(char_max_features), "text_normalized"))
    if feature_set == "word_char_context":
        context = ColumnTransformer(
            transformers=[
                ("channel", OneHotEncoder(handle_unknown="ignore", sparse_output=True), ["channel"]),
                ("numeric", Pipeline([
                    ("impute", SimpleImputer(strategy="constant", fill_value=0)),
                    ("scale", MaxAbsScaler()),
                ]), _CONTEXT_NUMERIC),
            ],
            remainder="drop", sparse_threshold=1.0,
        )
        transformers.append(("context", context, ["channel", *_CONTEXT_NUMERIC]))
    features = ColumnTransformer(transformers=transformers, remainder="drop", sparse_threshold=1.0)
    return Pipeline([
        ("prepare", FunctionTransformer(prepare_feature_frame, validate=False)),
        ("features", features),
    ])
