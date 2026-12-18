#!/usr/bin/env python3
"""Compare, confirm and train public-label RT-05 actionability classifiers."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

import joblib
import numpy as np
import pandas as pd

from actionability_classifier import (ActionabilityClassifier, actionability_metrics,
    enforce_actionability_constraints)
from classification.actionability_experiments import (chronological_severity_crossfit,
    grouped_actionability_metrics)
from preprocessing.features import make_feature_pipeline
from validation.data import load_baseline_predictions, load_public_labeled_feedback
from validation.splits import FOLD_SPECS, build_temporal_splits


ROOT=Path(__file__).resolve().parents[1]
SEED=20261217
CONFIGS=[
    {"config_id":"svm_text","class_weight":None,"use_stacked_features":False},
    {"config_id":"svm_text_balanced","class_weight":"balanced","use_stacked_features":False},
    {"config_id":"svm_text_predicted_issue_severity","class_weight":None,"use_stacked_features":True},
]


def load_oof_inputs(root, mode):
    issue_path=root/"reports"/"classification"/"issue_type"/"selected_C1"/f"selected_oof_{mode}.csv"
    severity_path=root/"reports"/"classification"/"severity"/f"selected_oof_{mode}.csv"
    issue=pd.read_csv(issue_path,dtype={"feedback_id":str,"issue_type_id_pred":str})
    severity=pd.read_csv(severity_path,dtype={"feedback_id":str})
    if issue.feedback_id.duplicated().any() or severity.feedback_id.duplicated().any():
        raise ValueError("upstream validation predictions have duplicate feedback IDs")
    issue=issue.set_index("feedback_id")
    severity=severity.set_index("feedback_id")
    return issue,severity


def prepare_dataset(root):
    data,_=load_public_labeled_feedback(root)
    baseline=load_baseline_predictions(root)
    data=data.merge(baseline,on="feedback_id",validate="one_to_one")
    if len(data)!=3000: raise ValueError(f"Expected 3,000 public labels, received {len(data)}")
    data["actionable"]=pd.to_numeric(data.actionable,errors="raise").astype(int)
    if not set(data.actionable.unique()).issubset({0,1}): raise ValueError("actionable labels must be binary")
    return data


def baseline_rows(root, data, taxonomy, modes):
    source=pd.read_csv(root/"reports"/"validation"/"baseline_oof_predictions.csv",dtype={"feedback_id":str})
    rows=[]
    for mode in modes:
        folds=build_temporal_splits(data,duplicate_purged=(mode=="duplicate_purged"))
        for fold in folds:
            part=source[source.fold_id.eq(fold.fold_id)].copy()
            if set(part.feedback_id.astype(str))!=set(fold.validation.feedback_id.astype(str)):
                raise ValueError(f"Baseline OOF IDs do not match {mode}/{fold.fold_id}")
            y=fold.validation.set_index("feedback_id").loc[part.feedback_id.astype(str)]
            issue=part.baseline_issue_type_id.astype(str).to_numpy()
            severity=part.baseline_severity.astype(str).to_numpy()
            raw=part.baseline_actionable.astype(int).to_numpy()
            constrained=enforce_actionability_constraints(raw,issue,taxonomy)
            for state,pred in (("raw",raw),("nonactionable_category_rule",constrained)):
                m,cm=actionability_metrics(part.actionable.astype(int),pred,severity,y.severity.astype(str))
                rows.append({"mode":mode,"fold_id":fold.fold_id,"model":"official_baseline","constraint_state":state,**m})
    return pd.DataFrame(rows)


def _load_training_inner_issue(root, mode, fold_id, train):
    path=root/"reports"/"classification"/"severity"/"progress"/f"inner_issue_oof_{mode}_{fold_id}.csv"
    frame=pd.read_csv(path,dtype={"feedback_id":str,"predicted_issue_type_id":str})
    if set(frame.feedback_id.astype(str))!=set(train.feedback_id.astype(str)) or frame.feedback_id.duplicated().any():
        raise ValueError(f"Stored issue inner-crossfit rows do not align to {mode}/{fold_id} training data")
    return frame


def _make_outer_fold_cache(root,data,taxonomy,mode,fold,issue_oof,severity_oof):
    train=fold.train; valid=fold.validation
    inner_issue=_load_training_inner_issue(root,mode,fold.fold_id,train)
    issue_train=inner_issue.set_index("feedback_id").loc[train.feedback_id.astype(str),"predicted_issue_type_id"].astype(str).to_numpy()
    issue_valid=issue_oof.loc[valid.feedback_id.astype(str),"issue_type_id_pred"].astype(str).to_numpy()
    issue_folds=issue_oof.loc[valid.feedback_id.astype(str),"fold_id"].astype(str).to_numpy()
    if not np.all(issue_folds==fold.fold_id): raise ValueError("Validation issue predictions have wrong outer fold provenance")
    severity_valid=severity_oof.loc[valid.feedback_id.astype(str),"severity_pred_floored"].astype(str).to_numpy()
    severity_folds=severity_oof.loc[valid.feedback_id.astype(str),"fold_id"].astype(str).to_numpy()
    if not np.all(severity_folds==fold.fold_id): raise ValueError("Validation severity predictions have wrong outer fold provenance")
    stack_train=None
    pipeline=make_feature_pipeline(feature_set="word_char_context")
    t0=perf_counter();Xtr=pipeline.fit_transform(train).tocsr();feature_fit=perf_counter()-t0
    t0=perf_counter();Xva=pipeline.transform(valid).tocsr();valid_transform=perf_counter()-t0
    return {"pipeline":pipeline,"X_train":Xtr,"X_valid":Xva,"feature_fit_seconds":feature_fit,
        "valid_transform_seconds":valid_transform,"train":train,"valid":valid,
        "issue_train":issue_train,"issue_valid":issue_valid,"severity_valid":severity_valid,
        "stack_train":stack_train,"inner_issue":inner_issue,"severity_oof":severity_oof,
        "mode":mode,"fold_id":fold.fold_id,"purged_train_records":fold.purged_train_records}


def _eval_frame(frame, pred, issue, severity, state, mode, fold_id, model):
    metrics, confusion=actionability_metrics(frame.actionable.astype(int),pred,severity,frame.severity.astype(str))
    cm=pd.DataFrame([{"mode":mode,"fold_id":fold_id,"model":model,"constraint_state":state,**confusion}])
    result={"mode":mode,"fold_id":fold_id,"model":model,"constraint_state":state,**metrics,
            "high_critical_alert_count":int(np.sum((pred==1)&np.isin(severity,["high","critical"]))),
            "predicted_issue_NI_count":int(np.isin(issue,["NI01","NI02","NI03"]).sum())}
    return result,cm


def _feature_stack_rows(frame,issue,severity,source):
    return pd.DataFrame({"feedback_id":frame.feedback_id.astype(str).to_numpy(),
        "issue_type_id_predicted":np.asarray(issue,dtype=str),"severity_predicted":np.asarray(severity,dtype=str),
        "stacked_feature_source":source})


def run(root:Path,out_dir:Path,model_path:Path):
    if out_dir.exists() and any(out_dir.iterdir()): raise FileExistsError(f"Refusing to overwrite actionability reports: {out_dir}")
    if model_path.exists(): raise FileExistsError(f"Refusing to overwrite actionability model: {model_path}")
    out_dir.mkdir(parents=True,exist_ok=True);(out_dir/"progress").mkdir(exist_ok=True)
    data=prepare_dataset(root);taxonomy=pd.read_csv(root/"data"/"issue_taxonomy.csv",keep_default_na=False)
    if set(pd.to_numeric(taxonomy.is_actionable_category,errors="raise").unique())!={0,1}:
        raise ValueError("unexpected taxonomy actionable category values")
    (out_dir/"official_actionability_rules.json").write_text(json.dumps({
        "mandatory_constraint":"If the predicted issue category has is_actionable_category=0 (NI01-NI03), actionable prediction is 0.",
        "no_positive_shortcut":"No issue category marked actionable is automatically assigned actionable=1; specificity and routability remain label questions.",
        "routable_policy":"Store known/named, or digital/order/payment/refund/loyalty categories IT23-IT29 as README specifies.",
        "evaluation":"No other hard constraints are applied; category/severity associations are model features or post-hoc slices only."},indent=2),encoding="utf-8")
    taxonomy[["issue_type_id","is_actionable_category","owner_function"]].to_csv(out_dir/"actionable_category_policy.csv",index=False)

    modes=("temporal","duplicate_purged")
    upstream={mode:load_oof_inputs(root,mode) for mode in modes}
    baseline=baseline_rows(root,data,taxonomy,modes)
    baseline.to_csv(out_dir/"baseline_fold_metrics.csv",index=False)
    baseline_oof_source=pd.read_csv(root/"reports"/"validation"/"baseline_oof_predictions.csv",dtype={"feedback_id":str})
    pd.concat([baseline_oof_source.assign(mode=mode) for mode in modes],ignore_index=True).to_csv(out_dir/"baseline_oof_predictions.csv",index=False)

    folds={mode:build_temporal_splits(data,duplicate_purged=(mode=="duplicate_purged")) for mode in modes}
    selection_ids={f.fold_id for f in build_temporal_splits(data,fold_specs=FOLD_SPECS[:3])}
    # Prepare one train-fitted sparse text matrix per outer fold and reuse it
    # across the three SVM estimators.
    cache={}
    for mode in modes:
        issue_oof,severity_oof=upstream[mode]
        for fold in folds[mode]:
            print(f"OUTER_PREP {mode} {fold.fold_id}: train={len(fold.train)} valid={len(fold.validation)}",flush=True)
            cache[(mode,fold.fold_id)]=_make_outer_fold_cache(root,data,taxonomy,mode,fold,issue_oof,severity_oof)

    configs_results={};leader_rows=[]
    for config in CONFIGS:
        cfg=config["config_id"];fold_rows=[];cm_rows=[];oof_parts=[];per_class_true=[];per_class_pred=[]
        if config["use_stacked_features"]:
            for mode in modes:
                for fold in folds[mode]:
                    if fold.fold_id not in selection_ids: continue
                    c=cache[(mode,fold.fold_id)]
                    if c["stack_train"] is None:
                        reusable=c["severity_oof"].reset_index() if mode=="temporal" else None
                        c["stack_train"]=chronological_severity_crossfit(c["train"],c["inner_issue"],taxonomy,
                            duplicate_purged=(mode=="duplicate_purged"),reusable_temporal_oof=reusable)
                        if set(c["stack_train"].feedback_id.astype(str))!=set(c["train"].feedback_id.astype(str)):
                            raise ValueError(f"Stacked severity features do not align for {mode}/{fold.fold_id}")
                        c["stack_train"].to_csv(out_dir/"progress"/f"stacked_training_features_{mode}_{fold.fold_id}.csv",index=False)
                        print(f"STACK_FEATURES_COMPLETE {mode} {fold.fold_id}: {len(c['stack_train'])} causal rows",flush=True)
        for mode in modes:
            issue_oof,severity_oof=upstream[mode]
            for fold in folds[mode]:
                if fold.fold_id not in selection_ids: continue
                c=cache[(mode,fold.fold_id)]; model=ActionabilityClassifier(C=1.0,class_weight=config["class_weight"],random_state=SEED,use_stacked_features=config["use_stacked_features"])
                if config["use_stacked_features"]:
                    issue_train=c["stack_train"].predicted_issue_type_id.astype(str).to_numpy();severity_train=c["stack_train"].predicted_severity.astype(str).to_numpy()
                    issue_valid=c["issue_valid"];severity_valid=c["severity_valid"]
                    stack_feature_fit=0.0
                else:
                    issue_train=severity_train=issue_valid=severity_valid=None;stack_feature_fit=0.0
                model.feature_pipeline_=c["pipeline"]
                t0=perf_counter();model.fit_matrix(c["X_train"],c["train"].actionable.astype(int),issue_train,severity_train);fit_s=perf_counter()-t0
                t0=perf_counter();raw=model.predict_matrix(c["X_valid"],issue_valid,severity_valid);pred_s=perf_counter()-t0
                constrained=enforce_actionability_constraints(raw,c["issue_valid"],taxonomy)
                for state,pred in (("raw",raw),("nonactionable_category_rule",constrained)):
                    row,cm=_eval_frame(c["valid"],pred,c["issue_valid"],c["severity_valid"],state,mode,fold.fold_id,cfg)
                    row.update({"train_records":len(c["train"]),"purged_train_records":c["purged_train_records"],
                        "validation_records":len(c["valid"]),"feature_fit_seconds":c["feature_fit_seconds"],
                        "valid_transform_seconds":c["valid_transform_seconds"],"model_fit_seconds":fit_s,
                        "predict_seconds":pred_s,"fit_seconds":c["feature_fit_seconds"]+fit_s+stack_feature_fit,
                        "inference_ms_per_record":1000*(c["valid_transform_seconds"]+pred_s)/len(c["valid"])})
                    fold_rows.append(row);cm_rows.append(cm.iloc[0].to_dict())
                oof=c["valid"][["feedback_id","week_index","created_at","actionable","issue_type_id","severity"]].copy()
                oof=oof.rename(columns={"actionable":"actionable_true","issue_type_id":"issue_type_id_true","severity":"severity_true"})
                oof["mode"]=mode;oof["fold_id"]=fold.fold_id;oof["actionable_pred_raw"]=raw
                oof["actionable_pred_constrained"]=constrained;oof["issue_type_id_predicted"]=c["issue_valid"]
                oof["severity_predicted"]=c["severity_valid"];oof_parts.append(oof)
        # Persist each completed configuration immediately.
        dest=out_dir/"selection"/cfg;dest.mkdir(parents=True,exist_ok=True)
        fold_df=pd.DataFrame(fold_rows);oof_df=pd.concat(oof_parts,ignore_index=True)
        fold_df.to_csv(dest/"fold_metrics.csv",index=False);pd.DataFrame(cm_rows).to_csv(dest/"confusion_long.csv",index=False)
        oof_df.to_csv(dest/"oof_folds_1_3.csv",index=False)
        summary={"config_id":cfg,"class_weight":config["class_weight"],"use_stacked_features":config["use_stacked_features"]}
        for mode in modes:
            part=oof_df[oof_df["mode"].eq(mode)]
            for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
                met,_=actionability_metrics(part.actionable_true,part[col],part.severity_predicted,part.severity_true)
                for key,val in met.items(): summary[f"{mode}_{state}_{key}"]=val
            summary[f"{mode}_raw_feature_fit_plus_model_fit_seconds"]=float(fold_df[(fold_df["mode"]==mode)&(fold_df.constraint_state=="raw")].fit_seconds.sum())
            summary[f"{mode}_mean_inference_ms_per_record"]=float(fold_df[(fold_df["mode"]==mode)&(fold_df.constraint_state=="raw")].inference_ms_per_record.mean())
        summary["selection_positive_f1_mean"]=(summary["temporal_nonactionable_category_rule_positive_f1"]+summary["duplicate_purged_nonactionable_category_rule_positive_f1"])/2
        summary["selection_high_critical_precision_mean"]=(summary["temporal_nonactionable_category_rule_high_critical_actionable_precision"]+summary["duplicate_purged_nonactionable_category_rule_high_critical_actionable_precision"])/2
        summary["selection_runtime_seconds_both_modes"]=summary["temporal_raw_feature_fit_plus_model_fit_seconds"]+summary["duplicate_purged_raw_feature_fit_plus_model_fit_seconds"]
        leader_rows.append(summary);leader=pd.DataFrame(leader_rows).sort_values(["selection_positive_f1_mean","selection_high_critical_precision_mean"],ascending=False)
        leader.to_csv(out_dir/"leaderboard_progress.csv",index=False)
        configs_results[cfg]={"config":config,"oof":oof_df,"metrics":fold_df}
        print(f"CONFIG_COMPLETE {cfg}: temporal F1={summary['temporal_nonactionable_category_rule_positive_f1']:.4f}, duplicate-purged F1={summary['duplicate_purged_nonactionable_category_rule_positive_f1']:.4f}, HC precision={summary['selection_high_critical_precision_mean']:.4f}",flush=True)

    # Select on folds 1-3 only; preserve baseline high/critical precision where possible.
    base_selection={}
    for mode in modes:
        b=baseline[(baseline["mode"]==mode)&(baseline.fold_id.isin(selection_ids))&(baseline.constraint_state=="nonactionable_category_rule")]
        base_selection[mode]={"positive_f1":float(np.average(b.positive_f1,weights=b.n_records)),
            "high_critical_actionable_precision":float(np.average(b.high_critical_actionable_precision,weights=b.n_records))}
    baseline_hc=np.mean([v["high_critical_actionable_precision"] for v in base_selection.values()])
    lead=pd.DataFrame(leader_rows)
    eligible=lead[lead.selection_high_critical_precision_mean.ge(baseline_hc)]
    ranked=(eligible if not eligible.empty else lead).sort_values(["selection_positive_f1_mean","selection_high_critical_precision_mean"],ascending=False).reset_index(drop=True)
    ranked.to_csv(out_dir/"experiment_leaderboard.csv",index=False)
    selected_id=str(ranked.iloc[0].config_id);selected=next(c for c in CONFIGS if c["config_id"]==selected_id)
    (out_dir/"selection.json").write_text(json.dumps({"selection_folds":[1,2,3],"confirmation_fold":4,
        "baseline_high_critical_precision_selection_folds":baseline_hc,
        "selection_rule":"Rank by mean positive F1 across temporal and duplicate-purged folds 1-3, among models with high/critical alert precision at least the selection-fold baseline; tie-break by that precision. Fold 4 is only confirmation.",
        "selected_config":selected},indent=2),encoding="utf-8")
    print(f"SELECTION_LOCKED {selected_id}",flush=True)

    # Confirm only the selected model on fold 4.
    selected_oof={};confirmation=[]
    for mode in modes:
        issue_oof,severity_oof=upstream[mode];fold=build_temporal_splits(data,duplicate_purged=(mode=="duplicate_purged"),fold_specs=FOLD_SPECS[3:])[0]
        c=cache[(mode,fold.fold_id)];model=ActionabilityClassifier(C=1.0,class_weight=selected["class_weight"],random_state=SEED,use_stacked_features=selected["use_stacked_features"])
        if selected["use_stacked_features"]:
            issue_train=c["stack_train"].predicted_issue_type_id.astype(str).to_numpy();severity_train=c["stack_train"].predicted_severity.astype(str).to_numpy();issue_valid=c["issue_valid"];severity_valid=c["severity_valid"]
        else: issue_train=severity_train=issue_valid=severity_valid=None
        model.feature_pipeline_=c["pipeline"];model.fit_matrix(c["X_train"],c["train"].actionable.astype(int),issue_train,severity_train)
        raw=model.predict_matrix(c["X_valid"],issue_valid,severity_valid);constrained=enforce_actionability_constraints(raw,c["issue_valid"],taxonomy)
        frame=c["valid"][["feedback_id","week_index","created_at","actionable","issue_type_id","severity"]].copy().rename(columns={"actionable":"actionable_true","issue_type_id":"issue_type_id_true","severity":"severity_true"})
        frame["mode"]=mode;frame["fold_id"]=fold.fold_id;frame["actionable_pred_raw"]=raw;frame["actionable_pred_constrained"]=constrained;frame["issue_type_id_predicted"]=c["issue_valid"];frame["severity_predicted"]=c["severity_valid"]
        selected_oof[mode]=pd.concat([configs_results[selected_id]["oof"][configs_results[selected_id]["oof"]["mode"].eq(mode)],frame],ignore_index=True)
        for state,pred in (("raw",raw),("nonactionable_category_rule",constrained)):
            m,_=actionability_metrics(frame.actionable_true,pred,c["severity_valid"],frame.severity_true)
            confirmation.append({"mode":mode,"fold_id":"fold_4","constraint_state":state,**m})
    pd.DataFrame(confirmation).to_csv(out_dir/"fold4_confirmation.csv",index=False)

    # Aggregate OOF results and baseline comparisons, with post-hoc slices by
    # both true and predicted issue/severity (never training features).
    metric_rows=[];slice_issue=[];slice_severity=[];cm_rows=[];final_parts=[]
    baseline_source=pd.read_csv(root/"reports"/"validation"/"baseline_oof_predictions.csv",dtype={"feedback_id":str})
    for mode in modes:
        chosen=selected_oof[mode].sort_values(["week_index","feedback_id"])
        base_parts=[]
        for fold in build_temporal_splits(data,duplicate_purged=(mode=="duplicate_purged")):
            part=baseline_source[baseline_source.fold_id.eq(fold.fold_id)].copy()
            labels=fold.validation.set_index("feedback_id").loc[part.feedback_id.astype(str)]
            issue=part.baseline_issue_type_id.astype(str).to_numpy();severity=part.baseline_severity.astype(str).to_numpy()
            pred=part.baseline_actionable.astype(int).to_numpy();constr=enforce_actionability_constraints(pred,issue,taxonomy)
            basepart=pd.DataFrame({"feedback_id":part.feedback_id.astype(str),"week_index":part.week_index,
                "actionable_true":part.actionable.astype(int),"actionable_pred_raw":pred,"actionable_pred_constrained":constr,
                "issue_type_id_true":labels.issue_type_id.astype(str).to_numpy(),"issue_type_id_predicted":issue,
                "severity_true":labels.severity.astype(str).to_numpy(),"severity_predicted":severity})
            base_parts.append(basepart)
        baseline_oof=pd.concat(base_parts,ignore_index=True)
        for model_name,frame in ((selected_id,chosen),("official_baseline",baseline_oof)):
            for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
                met,cm=actionability_metrics(frame.actionable_true,frame[col],frame.severity_predicted,frame.severity_true)
                metric_rows.append({"mode":mode,"model":model_name,"constraint_state":state,**met})
                cm_rows.append({"mode":mode,"model":model_name,"constraint_state":state,**cm})
            true_issue=grouped_actionability_metrics(frame,"issue_type_id_true","actionable_pred_constrained").assign(mode=mode,model=model_name,grouping="true_issue_type")
            pred_issue=grouped_actionability_metrics(frame,"issue_type_id_predicted","actionable_pred_constrained").assign(mode=mode,model=model_name,grouping="predicted_issue_type")
            slice_issue.extend(pd.concat([true_issue,pred_issue],ignore_index=True).to_dict("records"))
            true_sev=grouped_actionability_metrics(frame,"severity_true","actionable_pred_constrained").assign(mode=mode,model=model_name,grouping="true_severity")
            pred_sev=grouped_actionability_metrics(frame,"severity_predicted","actionable_pred_constrained").assign(mode=mode,model=model_name,grouping="predicted_severity")
            slice_severity.extend(pd.concat([true_sev,pred_sev],ignore_index=True).to_dict("records"))
        chosen.to_csv(out_dir/f"selected_oof_{mode}.csv",index=False);final_parts.append(chosen.assign(model=selected_id))
    pd.DataFrame(metric_rows).to_csv(out_dir/"selected_vs_baseline_metrics.csv",index=False)
    pd.DataFrame(cm_rows).to_csv(out_dir/"selected_vs_baseline_confusion.csv",index=False)
    pd.DataFrame(slice_issue).to_csv(out_dir/"performance_by_issue_category.csv",index=False)
    pd.DataFrame(slice_severity).to_csv(out_dir/"performance_by_severity.csv",index=False)
    pd.concat(final_parts,ignore_index=True).to_csv(out_dir/"selected_oof_predictions.csv",index=False)

    # Full-data fit. Stacked final training features reuse only temporal OOF
    # predictions with matching expanding boundaries; early rows are cross-fit.
    if selected["use_stacked_features"]:
        early_issue=pd.read_csv(root/"reports"/"classification"/"severity"/"progress"/"inner_issue_oof_temporal_fold_1.csv",dtype={"feedback_id":str})
        issue_val=upstream["temporal"][0].reset_index()
        final_issue=pd.concat([early_issue[["feedback_id","predicted_issue_type_id"]],
            issue_val[["feedback_id","issue_type_id_pred"]].rename(columns={"issue_type_id_pred":"predicted_issue_type_id"})],ignore_index=True)
        if set(final_issue.feedback_id.astype(str))!=set(data.feedback_id.astype(str)):
            raise ValueError("final actionability issue OOF features do not cover public training rows")
        severity_val=upstream["temporal"][1].reset_index()
        final_stack=chronological_severity_crossfit(data,final_issue,taxonomy,False,reusable_temporal_oof=severity_val)
        final_stack.to_csv(out_dir/"final_training_stacked_features.csv",index=False)
        issue_final=final_stack.predicted_issue_type_id.astype(str).to_numpy();severity_final=final_stack.predicted_severity.astype(str).to_numpy()
    else: issue_final=severity_final=None
    final_model=ActionabilityClassifier(C=1.0,class_weight=selected["class_weight"],random_state=SEED,use_stacked_features=selected["use_stacked_features"])
    t0=perf_counter();final_model.fit(data,data.actionable.astype(int),issue_final,severity_final);final_fit=perf_counter()-t0
    model_path.parent.mkdir(parents=True,exist_ok=True);joblib.dump(final_model,model_path,compress=3)
    metadata={"model_path":str(model_path),"selected_config":selected,"training_records":len(data),
        "classes":final_model.classes_.tolist(),"feature_count":int(final_model.n_features_in_),"fit_seconds":final_fit,
        "confidence":"LinearSVC decision score; not a calibrated probability.",
        "taxonomy_constraint":"Apply predicted issue taxonomy non-actionable category flag as actionable=0 after model prediction.",
        "trained_on":"Public feedback_labels_train.csv only; no hidden labels."}
    (out_dir/"selected_model_metadata.json").write_text(json.dumps(metadata,indent=2),encoding="utf-8")
    summary={"selected_config":selected,"selection_folds":[1,2,3],"confirmation_fold":4,
        "fold4_caveat":"Fold 4 had previously been inspected during issue/severity model development; this expanding-window temporal OOF fold is reported as confirmation, not as an independent holdout.",
        "selected_oof_metrics":metric_rows,"fold4_confirmation":confirmation,
        "full_data_fit_seconds":final_fit,"model_path":str(model_path),
        "threshold_tuning":"Not performed; default LinearSVC decision boundary improved the F1/precision trade-off sufficiently. Scores are not probabilities.",
        "hidden_test_performance":"Not measured."}
    (out_dir/"actionability_summary.json").write_text(json.dumps(summary,indent=2,default=str),encoding="utf-8")
    print(json.dumps(summary,indent=2,default=str),flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,default=ROOT)
    ap.add_argument("--out-dir",type=Path,default=ROOT/"reports"/"classification"/"actionability")
    ap.add_argument("--model-path",type=Path,default=ROOT/"models"/"actionability_classifier.joblib")
    args=ap.parse_args();run(args.root,args.out_dir,args.model_path)


if __name__=="__main__":main()
