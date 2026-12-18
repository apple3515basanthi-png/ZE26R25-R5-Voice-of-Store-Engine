"""Fold-local issue-classification experiments and metrics."""
from __future__ import annotations

from time import perf_counter

import numpy as np
import pandas as pd
from scipy.sparse import hstack

from issue_classifier import IssueTypeClassifier
from preprocessing.features import make_feature_pipeline
from validation.splits import build_temporal_splits


VALID_ISSUE_TYPES = [f"IT{i:02d}" for i in range(1, 31)] + ["NI01", "NI02", "NI03"]


def score_issue_predictions(y_true, y_pred) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """Return macro/weighted F1, accuracy, all-class metrics, and confusion rows.

    Macro and weighted scores use labels present in the truth, matching the
    official evaluator. Per-class output includes all 33 supported labels;
    undefined precision/recall/F1 is reported as 0.
    """
    yt = np.asarray(y_true, dtype=str)
    yp = np.asarray(y_pred, dtype=str)
    if len(yt) != len(yp):
        raise ValueError("truth and prediction lengths differ")
    if not len(yt):
        return ({"n_records":0,"macro_f1":0.0,"weighted_f1":0.0,"accuracy":0.0},
                pd.DataFrame(columns=["issue_type_id","support","precision","recall","f1"]),
                pd.DataFrame(columns=["issue_type_id_true","issue_type_id_pred","count"]))
    class_rows = []
    for label in VALID_ISSUE_TYPES:
        tp = int(np.sum((yt == label) & (yp == label)))
        fp = int(np.sum((yt != label) & (yp == label)))
        fn = int(np.sum((yt == label) & (yp != label)))
        support = tp + fn
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0
        class_rows.append({"issue_type_id":label,"support":support,"precision":precision,"recall":recall,"f1":f1})
    per_class = pd.DataFrame(class_rows)
    truth_labels = sorted(set(yt.tolist()))
    scored = per_class.set_index("issue_type_id").loc[truth_labels]
    macro = float(scored.f1.mean()) if len(scored) else 0.0
    total_support = int(scored.support.sum())
    weighted = float((scored.f1 * scored.support).sum() / total_support) if total_support else 0.0
    accuracy = float(np.mean(yt == yp))
    confusion = (pd.DataFrame({"true":yt,"pred":yp}).value_counts().rename("count").reset_index()
                 .rename(columns={"true":"issue_type_id_true","pred":"issue_type_id_pred"}))
    return {"n_records":len(yt),"macro_f1":macro,"weighted_f1":weighted,"accuracy":accuracy}, per_class, confusion


def build_feature_cache(data: pd.DataFrame, fold_specs: list[dict]) -> dict:
    """Fit one fresh superset feature pipeline per fold/mode and cache slices.

    The shared superset contains exactly the same word, char and context
    transformers used by the ablations. Each pipeline is fitted only on its
    fold's training rows; its component slices are reused across estimator
    variants to avoid repeated TF-IDF vocabulary construction.
    """
    cache = {}
    for duplicate_purged in (False, True):
        mode = "duplicate_purged" if duplicate_purged else "temporal"
        for fold in build_temporal_splits(data, duplicate_purged=duplicate_purged, fold_specs=fold_specs):
            print(f"FEATURES {mode} {fold.fold_id}: train={len(fold.train)} valid={len(fold.validation)}", flush=True)
            pipeline = make_feature_pipeline(feature_set="word_char_context")
            start = perf_counter()
            X_train_all = pipeline.fit_transform(fold.train)
            fit_seconds = perf_counter() - start
            start = perf_counter()
            X_valid_all = pipeline.transform(fold.validation)
            transform_seconds = perf_counter() - start
            transformer = pipeline.named_steps["features"]
            slices = transformer.output_indices_
            train_word = X_train_all[:, slices["word_tfidf"]].tocsr()
            valid_word = X_valid_all[:, slices["word_tfidf"]].tocsr()
            train_char = X_train_all[:, slices["char_tfidf"]].tocsr()
            valid_char = X_valid_all[:, slices["char_tfidf"]].tocsr()
            train_context = X_train_all[:, slices["context"]].tocsr()
            valid_context = X_valid_all[:, slices["context"]].tocsr()
            entries = {
                "word": (train_word, valid_word),
                "char": (train_char, valid_char),
                "word_char": (hstack([train_word,train_char],format="csr"), hstack([valid_word,valid_char],format="csr")),
                "word_char_context": (X_train_all.tocsr(),X_valid_all.tocsr()),
            }
            for feature_set,(Xtr,Xva) in entries.items():
                cache[(mode,fold.fold_id,feature_set)]={
                    "X_train":Xtr,"X_valid":Xva,"feature_fit_seconds":fit_seconds,
                    "validation_transform_seconds":transform_seconds,
                    "train_ids":fold.train.feedback_id.tolist(),"validation_ids":fold.validation.feedback_id.tolist(),
                }
            del pipeline,X_train_all,X_valid_all,train_word,valid_word,train_char,valid_char,train_context,valid_context
    return cache


def run_configuration_cv(data: pd.DataFrame, config: dict, duplicate_purged: bool,
                         fold_specs: list[dict], feature_cache: dict | None = None) -> dict:
    """Fit a new classifier per fold and return fold + pooled results.

    Cached transformations are shared only across model variants for the same
    feature set and exact fold; every cache entry was fitted on that fold's
    training partition.
    """
    folds = build_temporal_splits(data, duplicate_purged=duplicate_purged, fold_specs=fold_specs)
    mode = "duplicate_purged" if duplicate_purged else "temporal"
    if feature_cache is None:
        feature_cache = build_feature_cache(data,fold_specs)
    fold_metrics, perclass_rows, confusion_rows, oof_parts = [], [], [], []
    total_fit = total_inference = 0.0
    for fold in folds:
        model = IssueTypeClassifier(
            feature_set=config["feature_set"], model_type=config["model_type"],
            C=config["C"], class_weight=config["class_weight"],
            random_state=config["random_state"], max_iter=config["max_iter"],
            enable_exact_lookup=False,
        )
        cached=feature_cache[(mode,fold.fold_id,config["feature_set"])]
        if cached["train_ids"] != fold.train.feedback_id.tolist() or cached["validation_ids"] != fold.validation.feedback_id.tolist():
            raise RuntimeError("Feature-cache row IDs do not match the current fold split")
        estimator=model._new_estimator()
        t0 = perf_counter()
        y_train=fold.train.issue_type_id.astype(str)
        estimator.fit(cached["X_train"],y_train)
        model_fit_seconds = perf_counter() - t0
        t1 = perf_counter()
        prediction = estimator.predict(cached["X_valid"])
        prediction_seconds = perf_counter() - t1
        feature_fit_seconds=cached["feature_fit_seconds"]
        valid_transform_seconds=cached["validation_transform_seconds"]
        fit_seconds=feature_fit_seconds+model_fit_seconds
        inference_seconds=valid_transform_seconds+prediction_seconds
        total_fit += fit_seconds
        total_inference += inference_seconds
        metrics, perclass, confusion = score_issue_predictions(fold.validation.issue_type_id, prediction)
        fold_metrics.append({"config_id":config["config_id"],"mode":mode,"fold_id":fold.fold_id,
                             **metrics,"fit_seconds":fit_seconds,"inference_seconds":inference_seconds,
                             "feature_fit_seconds":feature_fit_seconds,"model_fit_seconds":model_fit_seconds,
                             "validation_transform_seconds":valid_transform_seconds,
                             "model_predict_seconds":prediction_seconds,
                             "inference_ms_per_record":1000*inference_seconds/max(1,len(fold.validation)),
                             "train_records":len(fold.train),"purged_train_records":fold.purged_train_records})
        perclass_rows.extend({"config_id":config["config_id"],"mode":mode,"fold_id":fold.fold_id,**r}
                             for r in perclass.to_dict("records"))
        confusion_rows.extend({"config_id":config["config_id"],"mode":mode,"fold_id":fold.fold_id,**r}
                              for r in confusion.to_dict("records"))
        oof = fold.validation[["feedback_id","week_index","created_at","issue_type_id"]].copy()
        oof = oof.rename(columns={"issue_type_id":"issue_type_id_true"})
        oof["issue_type_id_pred"] = prediction
        oof.insert(0,"fold_id",fold.fold_id)
        oof.insert(0,"mode",mode)
        oof.insert(0,"config_id",config["config_id"])
        oof_parts.append(oof)
    pooled_oof = pd.concat(oof_parts,ignore_index=True).sort_values(["week_index","feedback_id"])
    pooled, pooled_perclass, pooled_confusion = score_issue_predictions(
        pooled_oof.issue_type_id_true, pooled_oof.issue_type_id_pred)
    return {
        "config":config,"mode":mode,"fold_metrics":pd.DataFrame(fold_metrics),
        "per_class":pd.DataFrame(perclass_rows),"confusion":pd.DataFrame(confusion_rows),
        "oof":pooled_oof,"pooled_metrics":pooled,"pooled_per_class":pooled_perclass,
        "pooled_confusion":pooled_confusion,"total_fit_seconds":total_fit,
        "total_inference_seconds":total_inference,
    }
