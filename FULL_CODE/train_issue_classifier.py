#!/usr/bin/env python3
"""Compare, tune, confirm and finally fit the RT-05 issue-type classifier.

All selection uses the public labeled sample. Folds 1–3 drive architecture and
hyperparameter selection. Fold 4 is evaluated once for confirmation, then the
selected configuration is fit on all 3,000 public labels. No emerging score is
computed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

import joblib
import pandas as pd

from classification.experiments import build_feature_cache, run_configuration_cv, score_issue_predictions
from issue_classifier import IssueTypeClassifier, apply_exact_text_lookup, build_exact_text_lookup
from validation.data import load_baseline_predictions, load_public_labeled_feedback
from validation.splits import FOLD_SPECS, build_temporal_splits

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261217
SELECTION_FOLDS = FOLD_SPECS[:3]
CONFIRMATION_FOLD = FOLD_SPECS[3:]
WEAK_BASELINE_CLASSES = ["NI01", "NI02", "IT30", "IT17", "IT02", "IT25", "IT08"]


def architecture_configs():
    specs = [
        ("word_lr", "word", "logistic_regression", None),
        ("char_lr", "char", "logistic_regression", None),
        ("word_char_lr", "word_char", "logistic_regression", None),
        ("word_char_context_lr", "word_char_context", "logistic_regression", None),
        ("word_char_context_svm", "word_char_context", "linear_svm", None),
        ("word_char_lr_balanced", "word_char", "logistic_regression", "balanced"),
        ("word_char_context_lr_balanced", "word_char_context", "logistic_regression", "balanced"),
        ("word_char_context_svm_balanced", "word_char_context", "linear_svm", "balanced"),
    ]
    return [dict(config_id=cid, feature_set=fs, model_type=mt, C=1.0,
                 class_weight=cw, random_state=SEED, max_iter=1800)
            for cid, fs, mt, cw in specs]


def pooled_result(config, mode, run_result):
    return {"config_id":config["config_id"],"mode":mode,**run_result["pooled_metrics"],
            "total_fit_seconds":run_result["total_fit_seconds"],
            "total_inference_seconds":run_result["total_inference_seconds"],
            "inference_ms_per_record":1000*run_result["total_inference_seconds"]/max(1,len(run_result["oof"]))}


def run_matrix(data, configs, fold_specs, result_store, all_fold_rows,
               all_perclass, all_confusion, all_oof, feature_cache):
    for config in configs:
        print(f"MODEL {config['config_id']}",flush=True)
        for duplicate_purged in (False, True):
            mode = "duplicate_purged" if duplicate_purged else "temporal"
            result = run_configuration_cv(data, config, duplicate_purged, fold_specs,feature_cache)
            result_store[(config["config_id"], mode)] = result
            all_fold_rows.extend(result["fold_metrics"].to_dict("records"))
            all_perclass.extend(result["per_class"].to_dict("records"))
            all_confusion.extend(result["confusion"].to_dict("records"))
            all_oof.append(result["oof"])


def baseline_cv(data, fold_specs):
    all_oof, fold_rows = [], []
    for fold in build_temporal_splits(data, duplicate_purged=False, fold_specs=fold_specs):
        metrics, perclass, confusion = score_issue_predictions(fold.validation.issue_type_id,
                                                                  fold.validation.baseline_issue_type_id)
        fold_rows.append({"fold_id":fold.fold_id,**metrics})
        out = fold.validation[["feedback_id","week_index","created_at","issue_type_id","baseline_issue_type_id"]].copy()
        out = out.rename(columns={"issue_type_id":"issue_type_id_true","baseline_issue_type_id":"issue_type_id_pred"})
        out.insert(0,"fold_id",fold.fold_id)
        all_oof.append(out)
    oof = pd.concat(all_oof,ignore_index=True).sort_values(["week_index","feedback_id"])
    pooled, perclass, confusion = score_issue_predictions(oof.issue_type_id_true,oof.issue_type_id_pred)
    return pd.DataFrame(fold_rows), oof, pooled, perclass, confusion


def summarize_candidates(configs, result_store, baseline_macro):
    rows = []
    for config in configs:
        reg = result_store[(config["config_id"],"temporal")]
        dup = result_store[(config["config_id"],"duplicate_purged")]
        rm, dm = reg["pooled_metrics"], dup["pooled_metrics"]
        fit = reg["total_fit_seconds"] + dup["total_fit_seconds"]
        infer = reg["total_inference_seconds"] + dup["total_inference_seconds"]
        rows.append({
            "config_id":config["config_id"],"feature_set":config["feature_set"],"model_type":config["model_type"],
            "C":config["C"],"class_weight":config["class_weight"] or "none",
            "ordinary_macro_f1":rm["macro_f1"],"duplicate_purged_macro_f1":dm["macro_f1"],
            "selection_macro_f1_mean":(rm["macro_f1"]+dm["macro_f1"])/2,
            "ordinary_weighted_f1":rm["weighted_f1"],"duplicate_purged_weighted_f1":dm["weighted_f1"],
            "ordinary_accuracy":rm["accuracy"],"duplicate_purged_accuracy":dm["accuracy"],
            "ordinary_minus_baseline_macro_f1":rm["macro_f1"]-baseline_macro,
            "fit_seconds_both_modes":fit,"inference_seconds_both_modes":infer,
            "inference_ms_per_record_both_modes":1000*infer/(len(reg["oof"])+len(dup["oof"])),
        })
    return pd.DataFrame(rows).sort_values(
        ["selection_macro_f1_mean","ordinary_macro_f1","fit_seconds_both_modes"],
        ascending=[False,False,True]).reset_index(drop=True)


def selected_from_row(row, config_map):
    if row.config_id in config_map:
        return dict(config_map[row.config_id])
    raise KeyError(row.config_id)


def evaluate_lookup(data, config, result_store, fold_specs):
    rows, patched_oof = [], {}
    for purged in (False, True):
        mode = "duplicate_purged" if purged else "temporal"
        original = result_store[(config["config_id"],mode)]["oof"].copy()
        patched_parts = []
        for fold in build_temporal_splits(data, duplicate_purged=purged, fold_specs=fold_specs):
            lookup = build_exact_text_lookup(fold.train.text.tolist(),fold.train.issue_type_id.tolist(),min_count=2)
            part = original[original.fold_id.eq(fold.fold_id)].copy()
            valid = fold.validation.set_index("feedback_id").loc[part.feedback_id]
            prediction, hits = apply_exact_text_lookup(part.issue_type_id_pred.to_numpy(),valid.text.tolist(),lookup)
            part["issue_type_id_pred_no_lookup"] = part.issue_type_id_pred
            part["issue_type_id_pred"] = prediction
            part["lookup_hit"] = [hit is not None for hit in hits]
            part["lookup_support"] = [hit[1] if hit is not None else 0 for hit in hits]
            metrics, _, _ = score_issue_predictions(part.issue_type_id_true,part.issue_type_id_pred)
            base_metrics, _, _ = score_issue_predictions(part.issue_type_id_true,part.issue_type_id_pred_no_lookup)
            rows.append({"mode":mode,"fold_id":fold.fold_id,"lookup_entries":len(lookup),
                         "lookup_hits":int(part.lookup_hit.sum()),
                         "macro_f1_without_lookup":base_metrics["macro_f1"],"macro_f1_with_lookup":metrics["macro_f1"],
                         "macro_f1_delta":metrics["macro_f1"]-base_metrics["macro_f1"],
                         "accuracy_without_lookup":base_metrics["accuracy"],"accuracy_with_lookup":metrics["accuracy"]})
            patched_parts.append(part)
        combined = pd.concat(patched_parts,ignore_index=True).sort_values(["week_index","feedback_id"])
        base = original.sort_values(["week_index","feedback_id"])
        before, _, _ = score_issue_predictions(combined.issue_type_id_true,base.issue_type_id_pred)
        after, _, _ = score_issue_predictions(combined.issue_type_id_true,combined.issue_type_id_pred)
        rows.append({"mode":mode,"fold_id":"pooled_folds_1_3","lookup_entries":None,
                     "lookup_hits":int(combined.lookup_hit.sum()),
                     "macro_f1_without_lookup":before["macro_f1"],"macro_f1_with_lookup":after["macro_f1"],
                     "macro_f1_delta":after["macro_f1"]-before["macro_f1"],
                     "accuracy_without_lookup":before["accuracy"],"accuracy_with_lookup":after["accuracy"]})
        patched_oof[mode]=combined
    ordinary_delta=next(x["macro_f1_delta"] for x in rows if x["mode"]=="temporal" and x["fold_id"]=="pooled_folds_1_3")
    purged_delta=next(x["macro_f1_delta"] for x in rows if x["mode"]=="duplicate_purged" and x["fold_id"]=="pooled_folds_1_3")
    use_lookup=ordinary_delta >= 0.001 and purged_delta >= -1e-12
    return pd.DataFrame(rows),patched_oof,use_lookup


def write_final_oof(mode, selected_oof, confirmation, baseline_oof, out_dir):
    final = pd.concat([selected_oof,confirmation],ignore_index=True).sort_values(["week_index","feedback_id"])
    if final.feedback_id.duplicated().any():
        raise RuntimeError("Selected OOF predictions contain duplicate feedback IDs")
    scores, perclass, confusions = score_issue_predictions(final.issue_type_id_true,final.issue_type_id_pred)
    base = baseline_oof.sort_values(["week_index","feedback_id"])
    if final.feedback_id.tolist()!=base.feedback_id.tolist():
        raise RuntimeError("Selected and baseline OOF rows do not align")
    base_scores, base_perclass, base_confusions = score_issue_predictions(base.issue_type_id_true,base.issue_type_id_pred)
    if "mode" in final.columns:
        final["mode"] = mode
    else:
        final.insert(0,"mode",mode)
    final.to_csv(out_dir/f"selected_oof_{mode}.csv",index=False)
    return scores,perclass,confusions,base_scores,base_perclass,base_confusions,final


def run(root: Path, out_dir: Path, model_path: Path):
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"Refusing to overwrite existing classification report files: {out_dir}")
    if model_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing classifier model: {model_path}")
    out_dir.mkdir(parents=True,exist_ok=True)
    data, calendar = load_public_labeled_feedback(root)
    baseline = load_baseline_predictions(root)
    data = data.merge(baseline,on="feedback_id",how="left",validate="one_to_one")
    if data.baseline_issue_type_id.isna().any():
        raise ValueError("Baseline predictions are missing one or more public labeled IDs")

    configs = architecture_configs()
    feature_cache=build_feature_cache(data,FOLD_SPECS)
    config_map = {x["config_id"]:x for x in configs}
    results = {}
    all_fold_rows,all_perclass,all_confusion,all_oof=[],[],[],[]
    run_matrix(data,configs,SELECTION_FOLDS,results,all_fold_rows,all_perclass,all_confusion,all_oof,feature_cache)
    baseline_fold_rows,baseline_oof,baseline_metrics,baseline_perclass,baseline_confusion = baseline_cv(data,FOLD_SPECS)
    baseline_first3_fold,baseline_first3_oof,baseline_first3_metrics,_,_ = baseline_cv(data,SELECTION_FOLDS)

    architecture_leaderboard = summarize_candidates(configs,results,baseline_first3_metrics["macro_f1"])
    # Choose the two leading distinct feature/model families using folds 1–3 only.
    families=[]
    family_table=(architecture_leaderboard.sort_values("selection_macro_f1_mean",ascending=False)
                  .drop_duplicates(["feature_set","model_type"]))
    for row in family_table.head(2).itertuples(index=False):
        families.append((row.feature_set,row.model_type))
    search_configs=[]
    for feature_set,model_type in families:
        for c_value in (0.5,2.0):
            for weight in (None,"balanced"):
                weight_name=weight or "none"
                cid=f"search_{feature_set}_{model_type}_C{str(c_value).replace('.','p')}_{weight_name}"
                search_configs.append(dict(config_id=cid,feature_set=feature_set,model_type=model_type,
                                           C=c_value,class_weight=weight,random_state=SEED,max_iter=1800))
    config_map.update({x["config_id"]:x for x in search_configs})
    run_matrix(data,search_configs,SELECTION_FOLDS,results,all_fold_rows,all_perclass,all_confusion,all_oof,feature_cache)
    search_leaderboard=summarize_candidates(search_configs,results,baseline_first3_metrics["macro_f1"])
    # Compare searched settings against the original C=1.0 architecture sweep as
    # well; otherwise a narrower search could discard the best measured setting.
    selection_leaderboard = pd.concat([
        architecture_leaderboard.assign(search_stage="architecture"),
        search_leaderboard.assign(search_stage="hyperparameter_search"),
    ], ignore_index=True).sort_values(
        ["selection_macro_f1_mean", "ordinary_macro_f1", "fit_seconds_both_modes"],
        ascending=[False, False, True],
    ).reset_index(drop=True)
    selected_config=selected_from_row(next(selection_leaderboard.itertuples(index=False)),config_map)

    # Exact text lookup is built from each fold's training examples only.
    lookup_metrics,lookup_oof,use_lookup=evaluate_lookup(data,selected_config,results,SELECTION_FOLDS)
    selected_config={**selected_config,"enable_exact_lookup":use_lookup,"lookup_min_count":2}

    # Hold the final time fold out until architecture and parameters are frozen.
    confirmation_results={}
    confirmation_fold_rows=[]
    for purged in (False,True):
        mode="duplicate_purged" if purged else "temporal"
        conf=run_configuration_cv(data,selected_config,purged,CONFIRMATION_FOLD,feature_cache)
        confirmation_results[mode]=conf

    baseline_confirmation=baseline_cv(data,CONFIRMATION_FOLD)[1]
    selected_full={}
    for purged in (False,True):
        mode="duplicate_purged" if purged else "temporal"
        selected_first3=lookup_oof[mode]
        confirmation=confirmation_results[mode]["oof"].copy()
        if use_lookup:
            fold=build_temporal_splits(data,duplicate_purged=purged,fold_specs=CONFIRMATION_FOLD)[0]
            lookup=build_exact_text_lookup(fold.train.text.tolist(),fold.train.issue_type_id.tolist(),min_count=2)
            valid=fold.validation.set_index("feedback_id").loc[confirmation.feedback_id]
            preds,hits=apply_exact_text_lookup(confirmation.issue_type_id_pred.to_numpy(),valid.text.tolist(),lookup)
            confirmation["issue_type_id_pred_no_lookup"]=confirmation.issue_type_id_pred
            confirmation["issue_type_id_pred"]=preds
            confirmation["lookup_hit"]=[hit is not None for hit in hits]
        else:
            confirmation["issue_type_id_pred_no_lookup"]=confirmation.issue_type_id_pred
            confirmation["lookup_hit"]=False
        confirm_metrics,_,_=score_issue_predictions(confirmation.issue_type_id_true,
                                                    confirmation.issue_type_id_pred)
        confirmation_fold_rows.append({"mode":mode,"fold_id":"fold_4",**confirm_metrics,
                                       "train_records":len(build_temporal_splits(data,duplicate_purged=purged,fold_specs=CONFIRMATION_FOLD)[0].train),
                                       "validation_records":len(confirmation),
                                       "fit_seconds":float(confirmation_results[mode]["fold_metrics"].iloc[0].fit_seconds),
                                       "inference_seconds":float(confirmation_results[mode]["fold_metrics"].iloc[0].inference_seconds),
                                       "lookup_hits":int(confirmation.lookup_hit.sum())})
        selected_full[mode]=write_final_oof(mode,selected_first3,confirmation,baseline_oof,out_dir)

    # Persist reproducible configs and comparison artifacts.
    (out_dir/"experiment_configs.json").write_text(json.dumps({
        "seed":SEED,"selection_folds":SELECTION_FOLDS,"confirmation_fold":CONFIRMATION_FOLD,
        "architecture_configs":configs,"search_configs":search_configs,
        "selection_rule":"Rank architecture and hyperparameter candidates together using folds 1-3 mean ordinary and duplicate-purged pooled macro-F1; tie-break by ordinary macro-F1 then combined fit runtime. Fold 4 is used only for confirmation.",
        "lookup_rule":"Unanimous exact normalized text, at least two training examples; fitted separately inside each fold.",
        "feature_pipeline":"Fresh word/character/context TF-IDF and encoders fitted inside each fold's training partition.",
    },indent=2,default=str),encoding="utf-8")
    architecture_leaderboard.to_csv(out_dir/"architecture_leaderboard.csv",index=False)
    search_leaderboard.to_csv(out_dir/"hyperparameter_search.csv",index=False)
    selection_leaderboard.to_csv(out_dir/"combined_selection_leaderboard.csv",index=False)
    pd.DataFrame(all_fold_rows).to_csv(out_dir/"candidate_fold_metrics.csv",index=False)
    pd.DataFrame(all_perclass).to_csv(out_dir/"candidate_per_class_fold_metrics.csv",index=False)
    pd.DataFrame(all_confusion).to_csv(out_dir/"candidate_confusions_by_fold.csv",index=False)
    pd.concat(all_oof,ignore_index=True).to_csv(out_dir/"candidate_oof_predictions_folds_1_3.csv",index=False)
    pd.concat([baseline_first3_fold.assign(mode="selection_folds"),baseline_fold_rows.assign(mode="all_folds")]).to_csv(out_dir/"baseline_fold_metrics.csv",index=False)
    pd.DataFrame(lookup_metrics).to_csv(out_dir/"exact_lookup_impact.csv",index=False)
    pd.DataFrame(confirmation_fold_rows).to_csv(out_dir/"selected_fold4_confirmation.csv",index=False)

    final_metric_rows=[]
    final_perclass_rows=[]
    final_confusion_rows=[]
    weak_rows=[]
    top_confusions=[]
    baseline_top_confusions=[]
    summaries={}
    for mode in ("temporal","duplicate_purged"):
        scores,perclass,confusions,base_scores,base_perclass,base_confusions,final_oof=selected_full[mode]
        baseline_oof_mode=baseline_oof
        base_fold=baseline_fold_rows
        summaries[mode]={"selected":scores,"baseline":base_scores,
                         "macro_f1_delta":scores["macro_f1"]-base_scores["macro_f1"],
                         "weighted_f1_delta":scores["weighted_f1"]-base_scores["weighted_f1"],
                         "accuracy_delta":scores["accuracy"]-base_scores["accuracy"]}
        final_metric_rows.extend([{"mode":mode,"model":"selected",**scores},
                                  {"mode":mode,"model":"official_baseline",**base_scores}])
        final_perclass_rows.extend([{ "mode":mode,"model":"selected",**r} for r in perclass.to_dict("records")])
        final_perclass_rows.extend([{ "mode":mode,"model":"official_baseline",**r} for r in base_perclass.to_dict("records")])
        final_confusion_rows.extend([{ "mode":mode,"model":"selected",**r} for r in confusions.to_dict("records")])
        final_confusion_rows.extend([{ "mode":mode,"model":"official_baseline",**r} for r in base_confusions.to_dict("records")])
        merged=perclass.merge(base_perclass,on="issue_type_id",suffixes=("_selected","_baseline"))
        for issue in WEAK_BASELINE_CLASSES:
            r=merged[merged.issue_type_id.eq(issue)].iloc[0]
            weak_rows.append({"mode":mode,"issue_type_id":issue,
                              "support":int(r.support_selected),"baseline_precision":r.precision_baseline,
                              "baseline_recall":r.recall_baseline,"baseline_f1":r.f1_baseline,
                              "selected_precision":r.precision_selected,"selected_recall":r.recall_selected,
                              "selected_f1":r.f1_selected,"f1_delta":r.f1_selected-r.f1_baseline})
        wrong = confusions[confusions.issue_type_id_true != confusions.issue_type_id_pred]
        base_wrong = base_confusions[base_confusions.issue_type_id_true != base_confusions.issue_type_id_pred]
        top_confusions.extend([{"mode":mode,"model":"selected",**r} for r in wrong.sort_values("count",ascending=False).head(30).to_dict("records")])
        baseline_top_confusions.extend([{"mode":mode,"model":"official_baseline",**r} for r in base_wrong.sort_values("count",ascending=False).head(30).to_dict("records")])
    pd.DataFrame(final_metric_rows).to_csv(out_dir/"selected_vs_baseline_oof_metrics.csv",index=False)
    pd.DataFrame(final_perclass_rows).to_csv(out_dir/"selected_vs_baseline_per_class.csv",index=False)
    pd.DataFrame(final_confusion_rows).to_csv(out_dir/"selected_vs_baseline_confusion_long.csv",index=False)
    pd.DataFrame(weak_rows).to_csv(out_dir/"weak_baseline_categories.csv",index=False)
    pd.DataFrame(top_confusions).to_csv(out_dir/"selected_top_confusions.csv",index=False)
    pd.DataFrame(baseline_top_confusions).to_csv(out_dir/"baseline_top_confusions.csv",index=False)

    # Final fit on all public labels, after selection and fold-4 confirmation.
    model_kwargs={key:selected_config[key] for key in ["feature_set","model_type","C","class_weight","random_state","max_iter","enable_exact_lookup","lookup_min_count"]}
    final_model=IssueTypeClassifier(**model_kwargs)
    final_fit_started=perf_counter()
    final_model.fit(data,data.issue_type_id)
    final_fit_seconds=perf_counter()-final_fit_started
    model_path.parent.mkdir(parents=True,exist_ok=True)
    joblib.dump(final_model,model_path,compress=3)
    metadata={
        "model_path":str(model_path),"selected_config":selected_config,
        "training_records":len(data),"training_issue_classes":len(final_model.classes_),
        "training_records_by_week":{str(k):int(v) for k,v in data.week_index.value_counts().sort_index().items()},
        "feature_count":int(final_model.n_features_in_),"exact_lookup_entries":len(final_model.exact_text_lookup_),
        "exact_lookup_enabled":use_lookup,"fit_seconds":final_fit_seconds,
        "confidence":"LogisticRegression predict_proba is tagged uncalibrated_probability; LinearSVC uses decision_margin_gap. No calibration was fitted.",
        "trained_on":"Public feedback_labels_train.csv only; no hidden labels.",
    }
    (out_dir/"selected_model_metadata.json").write_text(json.dumps(metadata,indent=2,default=str),encoding="utf-8")
    # Keep the root-level summary concise and auditable.
    lookup_rows=lookup_metrics.to_dict("records")
    summary={"selection_folds":[1,2,3],"confirmation_fold":4,
             "selected_config":selected_config,"lookup_diagnostic":{
                 "ordinary_pooled_macro_f1_delta_folds_1_3":next(r["macro_f1_delta"] for r in lookup_rows if r["mode"]=="temporal" and r["fold_id"]=="pooled_folds_1_3"),
                 "duplicate_purged_pooled_macro_f1_delta_folds_1_3":next(r["macro_f1_delta"] for r in lookup_rows if r["mode"]=="duplicate_purged" and r["fold_id"]=="pooled_folds_1_3"),
                 "enabled_for_final_model":use_lookup},
             "baseline_oof_pooled_metrics":baseline_metrics,
             "selected_oof_pooled_metrics":summaries,
             "confirmation_fold_metrics":confirmation_fold_rows,
             "final_fit_seconds":final_fit_seconds,"final_model_path":str(model_path),
             "emerging_score":"Not computed; this is issue-type classification only."}
    (out_dir/"classification_summary.json").write_text(json.dumps(summary,indent=2,default=str),encoding="utf-8")
    print(json.dumps(summary,indent=2,default=str))


def finalize_existing(out_dir: Path):
    """Write the aggregate summary after a completed run's finalization step."""
    metrics = pd.read_csv(out_dir / "selected_vs_baseline_oof_metrics.csv")
    lookup = pd.read_csv(out_dir / "exact_lookup_impact.csv")
    confirmation = pd.read_csv(out_dir / "selected_fold4_confirmation.csv")
    metadata = json.loads((out_dir / "selected_model_metadata.json").read_text(encoding="utf-8"))
    summaries = {}
    baseline = {}
    selected = {}
    for mode in ("temporal", "duplicate_purged"):
        rows = metrics[metrics["mode"] == mode].set_index("model")
        chosen = rows.loc["selected"].to_dict()
        base = rows.loc["official_baseline"].to_dict()
        selected[mode] = chosen
        baseline[mode] = base
        summaries[mode] = {"selected": chosen, "baseline": base,
                           "macro_f1_delta": chosen["macro_f1"] - base["macro_f1"],
                           "weighted_f1_delta": chosen["weighted_f1"] - base["weighted_f1"],
                           "accuracy_delta": chosen["accuracy"] - base["accuracy"]}
    def lookup_delta(mode):
        row = lookup[(lookup["mode"] == mode) & (lookup["fold_id"] == "pooled_folds_1_3")].iloc[0]
        return float(row["macro_f1_delta"])
    summary = {"selection_folds": [1, 2, 3], "confirmation_fold": 4,
               "selected_config": metadata["selected_config"],
               "lookup_diagnostic": {
                   "ordinary_pooled_macro_f1_delta_folds_1_3": lookup_delta("temporal"),
                   "duplicate_purged_pooled_macro_f1_delta_folds_1_3": lookup_delta("duplicate_purged"),
                   "enabled_for_final_model": metadata["exact_lookup_enabled"]},
               "baseline_oof_pooled_metrics": baseline,
               "selected_oof_pooled_metrics": summaries,
               "confirmation_fold_metrics": confirmation.to_dict("records"),
               "final_fit_seconds": metadata["fit_seconds"], "final_model_path": metadata["model_path"],
               "emerging_score": "Not computed; this is issue-type classification only."}
    (out_dir / "classification_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=str))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=ROOT)
    parser.add_argument("--out-dir",type=Path,default=ROOT/"reports"/"classification"/"issue_type")
    parser.add_argument("--model-path",type=Path,default=ROOT/"models"/"issue_type_classifier.joblib")
    parser.add_argument("--finalize-existing",action="store_true",
                        help="Write the aggregate summary from an already completed run's artifacts.")
    args=parser.parse_args()
    if args.finalize_existing:
        finalize_existing(args.out_dir)
    else:
        run(args.root,args.out_dir,args.model_path)


if __name__=="__main__":
    main()
