# RT-05 temporal validation

`validate_baseline.py` evaluates the saved official baseline predictions on
the public expanding-window validation weeks and writes reports to
`reports/validation/`. It does not train a classifier and does not calculate
an emerging-issue score.

`validation.data.load_public_labeled_feedback(root)` loads only the public
3,000 labels, joins feedback and calendar weeks, checks the public train period,
and adds a normalized duplicate group. `validation.splits.build_temporal_splits`
returns the four expanding folds. Its duplicate-purged mode removes training
rows with normalized text groups also found in that fold's validation rows.

## Classifier interface for a later step

The reusable `validation.runner.run_estimator_validation` accepts:

- `estimator_factory(target_name)`: returns an object implementing Scikit-learn
  `fit(X, y)` and `predict(X)`. This supports Logistic Regression, Linear SVM,
  or a custom/hybrid estimator adapter.
- `feature_pipeline_factory()`: returns a fresh Scikit-learn-compatible feature
  transformer. The runner calls `fit_transform` on that fold's training rows
  and `transform` on its validation rows. TF-IDF vocabularies, one-hot
  categories and numeric transforms are never fitted on the full dataset.

This runner is covered by synthetic tests but has not been used to fit any
classifier on the RT-05 labeled dataset. The current public benchmark uses the
fixed baseline predictions only.

Metrics match the public evaluator: macro issue F1 averages labels present in
the validation truth; severity F1 is support weighted over labels present in
truth; actionable F1 uses the positive class; zero divisions return 0. The
combined score is classification-only. No lead or emerging score is inferred
from these folds.
