# RT-05 preprocessing package

This package loads and validates the official feedback, store, and label tables;
keeps the original `text` and `store_id` values intact; adds optional locality
inference metadata; and builds sparse Scikit-learn features. It performs no
model fitting beyond the vectorizer vocabulary and encoder categories owned by
the feature pipeline.

## Fold-safe feature use

Create a fresh pipeline for each temporal fold and fit it only on that fold's
training rows. `fit` learns both TF-IDF vocabularies and the channel encoder.
Call `transform` on validation rows. Do not call `fit_transform` on the full
feedback file before making a split.

```python
from preprocessing import make_feature_pipeline

features = make_feature_pipeline()
X_train = features.fit_transform(train_feedback_fold)
X_valid = features.transform(valid_feedback_fold)
```

The returned columns include word TF-IDF (1–2 grams), character TF-IDF (3–5
grams), channel one-hot features, and numeric context. IDs, store IDs, dates,
inferred locality and duplicate group IDs are excluded from classifier input.

## Provenance-only metadata

`add_locality_inference(feedback, stores)` preserves `store_id` and adds
`store_id_inferred`, `store_id_resolved`, `store_id_provenance`, candidate IDs,
and matched locality text. It fills an inferred ID only for a unique exact
locality-name match. Ambiguous and unmatched rows remain unresolved. Do not use
these IDs as classifier shortcuts; they can support evidence routing/reporting.

`add_duplicate_groups(frame)` adds casefolded, Unicode-normalized text and a
stable duplicate group key for validation splits only. These columns are never
included in `prepare_feature_frame`.

All operations are local and use Python, Pandas, NumPy and Scikit-learn. There
are no downloads or external services.
