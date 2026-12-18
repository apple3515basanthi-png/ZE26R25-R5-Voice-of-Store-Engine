"""Causal severity stacking helpers and slice metrics for actionability."""
from __future__ import annotations

import numpy as np
import pandas as pd

from actionability_classifier import actionability_metrics, enforce_actionability_constraints
from severity_classifier import (SeverityClassifier,
                                 enforce_policy_floors)
from validation.splits import purge_duplicate_overlap


NO_SEVERITY_HISTORY = "__NO_HISTORY__"


def chronological_severity_crossfit(outer_train: pd.DataFrame, issue_predictions: pd.DataFrame,
                                    taxonomy: pd.DataFrame, duplicate_purged: bool,
                                    reusable_temporal_oof: pd.DataFrame | None = None,
                                    min_prior_weeks: int = 3,
                                    classifier_factory=SeverityClassifier) -> pd.DataFrame:
    """Create severity-as-feature predictions using only earlier outer-train labels.

    Temporal mode can reuse issue/severity OOF for weeks 7+ because those
    predictions were made by the exact same expanding training boundaries.
    Duplicate-purged mode recomputes every inner prediction because outer
    training rows may have been purged and thus differ from the stored folds.
    """
    issue = issue_predictions.set_index("feedback_id") if "feedback_id" in issue_predictions.columns else issue_predictions
    reusable = None
    if reusable_temporal_oof is not None:
        reusable = reusable_temporal_oof.set_index("feedback_id") if "feedback_id" in reusable_temporal_oof.columns else reusable_temporal_oof
    first_week = int(outer_train.week_index.min())
    rows = []
    for week in sorted(outer_train.week_index.astype(int).unique()):
        target = outer_train[outer_train.week_index.astype(int).eq(int(week))].copy()
        target_ids = target.feedback_id.astype(str).tolist()
        target_issue = issue.loc[target_ids, "predicted_issue_type_id" if "predicted_issue_type_id" in issue else "issue_type_id_pred"].astype(str).to_numpy()
        if int(week) - first_week < min_prior_weeks:
            severity = np.repeat(NO_SEVERITY_HISTORY, len(target))
            source = "no_sufficient_history"
            train_end, train_count, purged = 0, 0, 0
        elif not duplicate_purged and reusable is not None and int(week) >= 7:
            sev_col = "severity_pred_raw"
            if not set(target_ids).issubset(set(reusable.index.astype(str))):
                raise ValueError(f"Missing compatible temporal severity OOF rows for week {week}")
            severity = reusable.loc[target_ids, sev_col].astype(str).to_numpy()
            source = "reused_compatible_temporal_oof"
            train_end, train_count, purged = int(week) - 1, 0, 0
        else:
            past = outer_train[outer_train.week_index.astype(int).lt(int(week))].copy()
            if duplicate_purged:
                past, purged = purge_duplicate_overlap(past, target)
            else:
                purged = 0
            if (past.week_index.nunique() < min_prior_weeks or past.severity.nunique() < 2
                    or past.empty):
                severity = np.repeat(NO_SEVERITY_HISTORY, len(target))
                source = "no_sufficient_history"
                train_end, train_count = int(past.week_index.max()) if len(past) else 0, len(past)
            else:
                if not pd.to_datetime(past.created_at).max() < pd.to_datetime(target.created_at).min():
                    raise ValueError("severity cross-fit must predict strictly later records")
                model = classifier_factory(C=1.0, class_weight=None, random_state=20261217,
                                           use_issue_features=False)
                model.fit(past, past.severity.astype(str))
                severity = model.predict(target).astype(str)
                source = "inner_temporal_severity_model"
                train_end, train_count = int(past.week_index.max()), len(past)
        if source != "no_sufficient_history":
            severity = enforce_policy_floors(severity, target_issue, taxonomy).astype(str)
        rows.extend({"feedback_id": fid, "week_index": int(week),
                     "predicted_issue_type_id": str(ip), "predicted_severity": str(sp),
                     "severity_prediction_source": source, "severity_train_end_week": int(train_end),
                     "severity_inner_train_records": int(train_count), "severity_inner_purged_records": int(purged)}
                    for fid, ip, sp in zip(target_ids, target_issue, severity))
    result = pd.DataFrame(rows)
    if len(result) != len(outer_train) or result.feedback_id.duplicated().any():
        raise RuntimeError("severity cross-fit did not yield one prediction per outer-train row")
    return result


def grouped_actionability_metrics(frame: pd.DataFrame, group_col: str, pred_col: str):
    """Return one-vs-rest actionable metrics by a validation slice."""
    rows=[]
    for label,part in frame.groupby(group_col,dropna=False,sort=True):
        if part.empty: continue
        tp=int(((part.actionable_true==1)&(part[pred_col]==1)).sum())
        fp=int(((part.actionable_true==0)&(part[pred_col]==1)).sum())
        fn=int(((part.actionable_true==1)&(part[pred_col]==0)).sum())
        precision=tp/(tp+fp) if tp+fp else 0.0
        recall=tp/(tp+fn) if tp+fn else 0.0
        f1=2*precision*recall/(precision+recall) if precision+recall else 0.0
        rows.append({group_col:str(label),"support":len(part),"positive_support":int((part.actionable_true==1).sum()),
                     "precision":precision,"recall":recall,"positive_f1":f1})
    return pd.DataFrame(rows)


def refresh_saved_actionability_metrics(root, out_dir):
    """Recompute stored metric tables using current precision/recall definitions."""
    from pathlib import Path
    root, out_dir = Path(root), Path(out_dir)
    candidate_rows=[]
    for config_dir in sorted((out_dir/"selection").iterdir()):
        if not config_dir.is_dir(): continue
        oof=pd.read_csv(config_dir/"oof_folds_1_3.csv")
        fold_path=config_dir/"fold_metrics.csv";fold_metrics=pd.read_csv(fold_path)
        for mode in ("temporal","duplicate_purged"):
            data=oof[oof["mode"].eq(mode)]
            for fold_id,part in data.groupby("fold_id",sort=False):
                saved=fold_metrics[(fold_metrics["mode"]==mode)&(fold_metrics.fold_id==fold_id)]
                for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
                    metrics,_=actionability_metrics(part.actionable_true,part[col],part.severity_predicted,part.severity_true)
                    ix=saved[saved.constraint_state==state].index
                    for key,value in metrics.items(): fold_metrics.loc[ix,key]=value
            for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
                metrics,_=actionability_metrics(data.actionable_true,data[col],data.severity_predicted,data.severity_true)
                candidate_rows.append((config_dir.name,mode,state,metrics))
        fold_metrics.to_csv(fold_path,index=False)
    leader=pd.read_csv(out_dir/"leaderboard_progress.csv")
    for config_id,mode,state,m in candidate_rows:
        prefix=f"{mode}_{state}_"
        for k,v in m.items(): leader.loc[leader.config_id.eq(config_id),prefix+k]=v
    for config_id in leader.config_id:
        def val(mode,state,key): return float(leader.loc[leader.config_id.eq(config_id),f"{mode}_{state}_{key}"].iloc[0])
        leader.loc[leader.config_id.eq(config_id),"selection_positive_f1_mean"]=(val("temporal","nonactionable_category_rule","positive_f1")+val("duplicate_purged","nonactionable_category_rule","positive_f1"))/2
        leader.loc[leader.config_id.eq(config_id),"selection_high_critical_precision_mean"]=(val("temporal","nonactionable_category_rule","high_critical_actionable_precision")+val("duplicate_purged","nonactionable_category_rule","high_critical_actionable_precision"))/2
        leader.loc[leader.config_id.eq(config_id),"selection_high_critical_recall_mean"]=(val("temporal","nonactionable_category_rule","high_critical_actionable_recall")+val("duplicate_purged","nonactionable_category_rule","high_critical_actionable_recall"))/2
    leader=leader.sort_values(["selection_positive_f1_mean","selection_high_critical_precision_mean"],ascending=False)
    leader.to_csv(out_dir/"leaderboard_progress.csv",index=False);leader.to_csv(out_dir/"experiment_leaderboard.csv",index=False)

    baseline_src=pd.read_csv(out_dir/"baseline_oof_predictions.csv",dtype={"feedback_id":str})
    taxonomy=pd.read_csv(root/"data"/"issue_taxonomy.csv",keep_default_na=False)
    baseline_fold_rows=[]
    for (mode,fold_id),part in baseline_src.groupby(["mode","fold_id"],sort=False):
        raw=part.baseline_actionable.astype(int).to_numpy()
        constrained=enforce_actionability_constraints(raw,part.baseline_issue_type_id.astype(str),taxonomy)
        for state,pred in (("raw",raw),("nonactionable_category_rule",constrained)):
            m,_=actionability_metrics(part.actionable.astype(int),pred,
                part.baseline_severity.astype(str),part.severity.astype(str))
            baseline_fold_rows.append({"mode":mode,"fold_id":fold_id,"model":"official_baseline",
                                       "constraint_state":state,**m})
    pd.DataFrame(baseline_fold_rows).to_csv(out_dir/"baseline_fold_metrics.csv",index=False)
    summary_rows=[]; error_rows=[]
    for mode in ("temporal","duplicate_purged"):
        selected=pd.read_csv(out_dir/f"selected_oof_{mode}.csv")
        base=baseline_src[baseline_src["mode"].eq(mode)].copy()
        base["actionable_true"]=base.actionable.astype(int)
        base["issue_type_id_true"]=base.issue_type_id.astype(str)
        base["severity_true"]=base.severity.astype(str)
        base["actionable_pred_raw"]=base.baseline_actionable.astype(int)
        base["issue_type_id_predicted"]=base.baseline_issue_type_id.astype(str)
        base["severity_predicted"]=base.baseline_severity.astype(str)
        base["actionable_pred_constrained"]=enforce_actionability_constraints(base.actionable_pred_raw,base.issue_type_id_predicted,taxonomy)
        for model_name,frame in (("svm_text",selected),("official_baseline",base)):
            for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
                m,cm=actionability_metrics(frame.actionable_true,frame[col],frame.severity_predicted,frame.severity_true)
                summary_rows.append({"mode":mode,"model":model_name,"constraint_state":state,**m})
            pred=frame.actionable_pred_constrained.astype(int).to_numpy()
            truth=frame.actionable_true.astype(int).to_numpy()
            audit=frame[["issue_type_id_true","severity_true"]].copy()
            audit["false_positive"]=(truth==0)&(pred==1)
            audit["false_negative"]=(truth==1)&(pred==0)
            for (issue_id,severity),group in audit.groupby(["issue_type_id_true","severity_true"],dropna=False):
                error_rows.append({"mode":mode,"model":model_name,"constraint_state":"nonactionable_category_rule",
                    "issue_type_id_true":issue_id,"severity_true":severity,"records":len(group),
                    "false_positives":int(group.false_positive.sum()),"false_negatives":int(group.false_negative.sum())})
        conf=pd.read_csv(out_dir/"fold4_confirmation.csv")
        fold4=selected[selected.fold_id.eq("fold_4")]
        for state,col in (("raw","actionable_pred_raw"),("nonactionable_category_rule","actionable_pred_constrained")):
            m,_=actionability_metrics(fold4.actionable_true,fold4[col],fold4.severity_predicted,fold4.severity_true)
            ix=conf[(conf["mode"]==mode)&(conf.constraint_state==state)].index
            for k,v in m.items(): conf.loc[ix,k]=v
        conf.to_csv(out_dir/"fold4_confirmation.csv",index=False)
    pd.DataFrame(summary_rows).to_csv(out_dir/"selected_vs_baseline_metrics.csv",index=False)
    pd.DataFrame(error_rows).to_csv(out_dir/"error_analysis_by_issue_severity.csv",index=False)
    summary_path=out_dir/"actionability_summary.json"
    if summary_path.exists():
        import json
        doc=json.loads(summary_path.read_text(encoding="utf-8"))
        doc["selected_oof_metrics"]=summary_rows
        doc["fold4_confirmation"]=pd.read_csv(out_dir/"fold4_confirmation.csv").to_dict("records")
        summary_path.write_text(json.dumps(doc,indent=2,default=str),encoding="utf-8")
    return pd.DataFrame(summary_rows)
