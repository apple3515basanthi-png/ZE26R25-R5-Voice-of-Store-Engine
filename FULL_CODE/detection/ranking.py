"""Evidence-qualified alert ranking and heuristic confidence for RT-05.

The module consumes saved beta-binomial scores and never chooses evidence from
true labels. It does not write the official submission flags.
"""
from __future__ import annotations

import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from detection.foundation import official_evidence_store_match
from preprocessing.text import normalize_text


QUALIFICATION_TAIL_MAX = 0.05
QUALIFICATION_MIN_ISSUE_TEXTS = 2
MAX_FLAGS_PER_WEEK = 3


def validate_candidate_evidence(candidate: pd.Series | dict,
                                feedback: pd.DataFrame,
                                prediction_map: dict[str, str],
                                stores: pd.DataFrame) -> dict:
    """Apply existence/store/week/predicted-issue checks and unique-text policy.

    The passed prediction map explicitly determines the evidence context:
    causal validation or final submission predictions. Ground truth is never
    accepted as a parameter.
    """
    c = dict(candidate)
    store_id = str(c["store_id"])
    issue = str(c["issue_type_id"])
    week = pd.Timestamp(c["week_start"]).normalize()
    raw = c.get("supporting_feedback_ids", "")
    ids = [p.strip().upper() for p in str(raw or "").replace(",", ";").split(";") if p.strip()]
    ids = list(dict.fromkeys(ids))
    indexed = feedback.set_index(feedback.feedback_id.astype(str).str.upper(), drop=False)
    eligible: list[str] = []
    text_groups: set[str] = set()
    rejected: list[dict] = []
    for fid in ids:
        if fid not in indexed.index:
            rejected.append({"feedback_id":fid,"reason":"unknown_feedback_id"})
            continue
        row = indexed.loc[fid]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        store_ok, store_reason = official_evidence_store_match(row, store_id, stores)
        if not store_ok:
            rejected.append({"feedback_id":fid,"reason":store_reason})
            continue
        row_week = pd.Timestamp(row.get("week_start", pd.Timestamp(row.created_at).normalize() -
            pd.Timedelta(days=pd.Timestamp(row.created_at).weekday()))).normalize()
        if row_week != week:
            rejected.append({"feedback_id":fid,"reason":"other_week"})
            continue
        if str(prediction_map.get(fid, "")) != issue:
            rejected.append({"feedback_id":fid,"reason":"other_issue_type_in_prediction_set"})
            continue
        normalized = normalize_text(row.get("text", ""))
        if not normalized:
            rejected.append({"feedback_id":fid,"reason":"empty_normalized_text"})
            continue
        if normalized in text_groups:
            rejected.append({"feedback_id":fid,"reason":"duplicate_normalized_text"})
            continue
        text_groups.add(normalized)
        eligible.append(str(row.feedback_id))
    reasons = sorted({r["reason"] for r in rejected})
    return {"eligible_evidence_ids":eligible,"eligible_distinct_texts":len(text_groups),
            "eligible_evidence_count":len(eligible),"evidence_qualified":len(eligible)>=2,
            "evidence_rejection_details":rejected,"evidence_rejection_reasons":";".join(reasons)}


def _bounded(values, upper: float = 1.0) -> np.ndarray:
    return np.clip(np.nan_to_num(np.asarray(values,dtype=float),nan=0.0,posinf=upper,neginf=0.0),0.0,upper)


def add_priority_and_confidence(candidates: pd.DataFrame) -> pd.DataFrame:
    """Attach the one selected operational ranking and an uncalibrated heuristic confidence."""
    frame=candidates.copy()
    score=pd.to_numeric(frame.anomaly_score,errors="coerce").fillna(0).to_numpy(float)
    relative=pd.to_numeric(frame.relative_increase,errors="coerce").fillna(0).to_numpy(float)
    count=pd.to_numeric(frame.current_issue_count,errors="coerce").fillna(0).to_numpy(float)
    actionable=np.divide(frame.actionable_issue_count.to_numpy(float),count,
        out=np.zeros(len(frame),dtype=float),where=count>0)
    severe=(frame.high_severity_count.to_numpy(float)+2*frame.critical_severity_count.to_numpy(float))
    severe=np.divide(severe,count,out=np.zeros(len(frame),dtype=float),where=count>0)
    evidence=pd.to_numeric(frame.eligible_evidence_count,errors="coerce").fillna(0).to_numpy(float)
    exposure=pd.to_numeric(frame.historical_store_exposure_unique,errors="coerce").fillna(0).to_numpy(float)
    stat_component=_bounded(score/8.0)
    rate_component=_bounded(np.log1p(np.maximum(relative,0.0))/np.log(9.0))
    actionable_component=_bounded(actionable)
    severity_component=_bounded(severe)
    evidence_component=_bounded(evidence/5.0)
    reliability_component=_bounded(np.log1p(exposure)/np.log1p(500.0))
    frame["statistical_strength_component"]=stat_component
    frame["rate_increase_component"]=rate_component
    frame["actionable_proportion_component"]=actionable_component
    frame["severity_priority_component"]=severity_component
    frame["evidence_support_component"]=evidence_component
    frame["historical_reliability_component"]=reliability_component
    # Fixed, interpretable weights; no incident-specific tuning.
    frame["operational_priority_score"]=(.55*stat_component+.15*rate_component+
        .10*actionable_component+.10*severity_component+.05*evidence_component+
        .05*reliability_component)
    # A bounded heuristic index, explicitly not an incident probability.
    frame["heuristic_confidence"]=_bounded(.45*stat_component+.15*rate_component+
        .10*actionable_component+.10*severity_component+.15*evidence_component+
        .05*reliability_component)
    frame["confidence_semantics"]="heuristic 0-1 priority/support index; not a calibrated incident probability"
    frame["priority_reason"]=[
        f"beta-binomial score {s:.2f}; rate increase {r:.0%}; actionable {a:.0%}; "
        f"high/critical {h}/{c}; {e} distinct eligible evidence texts"
        for s,r,a,h,c,e in zip(score,relative,actionable,frame.high_severity_count,
                               frame.critical_severity_count,evidence.astype(int))]
    return frame


def rank_alert_candidates(candidates: pd.DataFrame, ranking: str,
                          max_per_week: int = MAX_FLAGS_PER_WEEK) -> pd.DataFrame:
    """Deterministically rank already-qualified candidates and apply a weekly cap."""
    if ranking not in {"statistical_only","operational_priority"}:
        raise ValueError("ranking must be statistical_only or operational_priority")
    if max_per_week < 0:
        raise ValueError("max_per_week must be nonnegative")
    frame=candidates.copy()
    if frame.empty:
        frame["ranking_method"]=[];frame["weekly_rank"]=pd.Series(dtype=int)
        frame["selected_within_budget"]=pd.Series(dtype=bool)
        return frame
    frame["week_start"]=pd.to_datetime(frame.week_start).dt.strftime("%Y-%m-%d")
    score_col="anomaly_score" if ranking=="statistical_only" else "operational_priority_score"
    tie_cols=["current_issue_count","store_id","issue_type_id"] if ranking=="statistical_only" else ["anomaly_score","current_issue_count","store_id","issue_type_id"]
    tie_ascending=([False,True,True] if ranking=="statistical_only"
                   else [False,False,True,True])
    frame=frame.sort_values(["week_start",score_col,*tie_cols],ascending=[True,False,*tie_ascending],
                            kind="mergesort").drop_duplicates(
                                ["week_start","store_id","issue_type_id"],keep="first")
    frame["weekly_rank"]=frame.groupby("week_start",sort=False).cumcount()+1
    frame["ranking_method"]=ranking
    frame["selected_within_budget"]=frame.weekly_rank.le(max_per_week)
    return frame


def _candidate_frame(scores: pd.DataFrame) -> pd.DataFrame:
    f=scores.copy()
    f["week_start"]=pd.to_datetime(f.week_start).dt.strftime("%Y-%m-%d")
    f["qualification_statistical"]=(pd.to_numeric(f.tail_probability,errors="coerce").le(QUALIFICATION_TAIL_MAX) &
                                     pd.to_numeric(f.current_issue_count,errors="coerce").ge(QUALIFICATION_MIN_ISSUE_TEXTS))
    f["qualification_reason"]=np.where(f.qualification_statistical,"","weak_or_insufficient_statistical_signal")
    return f


def rank_from_saved_artifacts(root: Path, out_dir: Path) -> dict:
    """Produce historical causal and final-prediction evidence validations separately."""
    started=perf_counter()
    foundation=root/"reports"/"detection"/"foundation"
    stats=root/"reports"/"detection"/"statistical"
    data=root/"data"
    out_dir.mkdir(parents=True,exist_ok=True)
    beta=pd.read_csv(stats/"beta_binomial_scores.csv",dtype={"store_id":str,"issue_type_id":str})
    feedback=pd.read_csv(foundation/"causal_detector_predictions.csv",dtype=str,keep_default_na=False)
    feedback["week_start"]=pd.to_datetime(feedback.week_start,errors="raise").dt.strftime("%Y-%m-%d")
    stores=pd.read_csv(data/"store_master.csv",dtype=str,keep_default_na=False)
    causal_map=dict(zip(feedback.feedback_id.astype(str).str.upper(),feedback.issue_type_id.astype(str)))
    final_pred=pd.read_csv(root/"submission"/"R5_predictions.csv",dtype=str,keep_default_na=False)
    final_map=dict(zip(final_pred.feedback_id.astype(str).str.upper(),final_pred.issue_type_id.astype(str)))
    candidates=_candidate_frame(beta)
    eligible=candidates[candidates.qualification_statistical].copy()
    causal_valid=[];final_valid=[]
    for row in eligible.to_dict("records"):
        causal_valid.append(validate_candidate_evidence(row,feedback,causal_map,stores))
        final_valid.append(validate_candidate_evidence(row,feedback,final_map,stores))
    for prefix,results in (("causal",causal_valid),("final_submission",final_valid)):
        detail=pd.DataFrame(results,index=eligible.index)
        detail.to_csv(out_dir/f"{prefix}_evidence_validation.csv",index_label="candidate_index")
        candidates.loc[eligible.index,f"{prefix}_eligible_evidence_ids"]=detail.eligible_evidence_ids.map(lambda ids:";".join(ids))
        candidates.loc[eligible.index,f"{prefix}_eligible_evidence_count"]=detail.eligible_evidence_count
        candidates.loc[eligible.index,f"{prefix}_evidence_qualified"]=detail.evidence_qualified
        candidates.loc[eligible.index,f"{prefix}_evidence_rejection_reasons"]=detail.evidence_rejection_reasons
    candidates["causal_evidence_qualified"]=candidates.causal_evidence_qualified.fillna(False).astype(bool)
    candidates["final_submission_evidence_qualified"]=candidates.final_submission_evidence_qualified.fillna(False).astype(bool)
    candidates["rejection_reason_causal"]=np.where(~candidates.qualification_statistical,
        candidates.qualification_reason,np.where(~candidates.causal_evidence_qualified,"causal_evidence_failed",""))
    candidates["rejection_reason_final_submission"]=np.where(~candidates.qualification_statistical,
        candidates.qualification_reason,np.where(~candidates.final_submission_evidence_qualified,"final_submission_evidence_failed",""))
    candidates.to_csv(out_dir/"provisional_candidates.csv",index=False)
    causal_pool=candidates[candidates.qualification_statistical & candidates.causal_evidence_qualified].copy()
    causal_pool["eligible_evidence_count"]=causal_pool["causal_eligible_evidence_count"]
    causal_pool=add_priority_and_confidence(causal_pool)
    final_pool=candidates[candidates.qualification_statistical & candidates.final_submission_evidence_qualified].copy()
    final_pool["eligible_evidence_count"]=final_pool["final_submission_eligible_evidence_count"]
    final_pool=add_priority_and_confidence(final_pool)
    ranking_outputs={}
    for evidence_mode,pool in (("causal",causal_pool),("final_submission",final_pool)):
        ranked_parts=[]
        for strategy in ("statistical_only","operational_priority"):
            ranked=rank_alert_candidates(pool,strategy)
            ranked.to_csv(out_dir/f"{evidence_mode}_{strategy}_ranking.csv",index=False)
            ranked_parts.append(ranked)
            ranking_outputs[(evidence_mode,strategy)]=ranked
        alerts=pd.concat([x[x.selected_within_budget] for x in ranked_parts],ignore_index=True)
        alerts.to_csv(out_dir/f"provisional_alerts_{evidence_mode}.csv",index=False)
    weeks=sorted(candidates.week_start.astype(str).unique())
    budget=[]
    for evidence_mode in ("causal","final_submission"):
        for strategy in ("statistical_only","operational_priority"):
            selected=ranking_outputs[(evidence_mode,strategy)]
            counts=selected[selected.selected_within_budget].groupby("week_start").size().to_dict()
            for week in weeks:
                n=int(counts.get(week,0))
                budget.append({"evidence_mode":evidence_mode,"ranking_method":strategy,
                               "week_start":week,"selected_alerts":n,
                               "budget":MAX_FLAGS_PER_WEEK,"within_budget":n<=MAX_FLAGS_PER_WEEK})
    budget_frame=pd.DataFrame(budget)
    budget_frame.to_csv(out_dir/"weekly_budget_summary.csv",index=False)
    rows=[]
    for mode in ("causal","final_submission"):
        qualified=candidates.qualification_statistical
        evidence_col=f"{mode}_evidence_qualified"
        check=candidates[qualified]
        for strategy in ("statistical_only","operational_priority"):
            ranked=ranking_outputs[(mode,strategy)]
            selected=ranked[ranked.selected_within_budget]
            rows.append({"evidence_mode":mode,"ranking_method":strategy,
                "all_scored_candidates":len(candidates),"statistically_qualified_candidates":int(qualified.sum()),
                "evidence_valid_candidates":int(check[evidence_col].sum()),
                "rejected_by_statistical_screen":int((~qualified).sum()),
                "rejected_by_evidence":int((~check[evidence_col]).sum()),
                "selected_alerts":len(selected),"weeks":len(weeks),
                "mean_alerts_per_week":float(selected.groupby("week_start").size().reindex(weeks,fill_value=0).mean()),
                "max_alerts_per_week":int(selected.groupby("week_start").size().max()) if len(selected) else 0,
                "mean_selected_heuristic_confidence":float(selected.heuristic_confidence.mean()) if len(selected) else None})
    comparison=pd.DataFrame(rows)
    comparison.to_csv(out_dir/"ranking_comparison_summary.csv",index=False)
    summary={"scope":"provisional ranking only; official flags were not modified",
        "input_score_artifact":str(stats/"beta_binomial_scores.csv"),
        "classifier_retraining":False,"statistical_computation_reused":True,
        "statistical_qualification":{"beta_binomial_tail_probability_max":QUALIFICATION_TAIL_MAX,
             "minimum_unique_issue_texts":QUALIFICATION_MIN_ISSUE_TEXTS,
             "rationale":"A conventional 5% one-sided posterior predictive screening level plus at least two distinct issue texts. Not selected against the public incident."},
        "ranking_weights":{"operational_priority":{"beta_binomial_strength":.55,"relative_rate_increase":.15,
            "actionable_proportion":.10,"high_critical_severity":.10,"distinct_evidence_support":.05,
            "historical_reliability":.05},
            "statistical_only":"beta-binomial anomaly score descending; ties by current unique issue count descending, then store and issue category ascending."},
        "confidence_formula":{"heuristic_confidence":{"statistical_strength":.45,"relative_rate_increase":.15,
            "actionable_proportion":.10,"high_critical_severity":.10,"distinct_evidence_support":.15,
            "historical_reliability":.05},"mapping":"Components clipped to [0,1]: beta score/8; log2(1+positive relative increase)/log2(9); actionability proportion; clipped (high+2*critical)/count; distinct evidence count/5; log1p(prior exposure)/log1p(500). Weighted sum clipped to [0,1]. This is heuristic, not calibrated probability."},
        "weekly_budget":{"maximum":MAX_FLAGS_PER_WEEK,"one_per_store_week_issue":True,"weak_candidates_fill_budget":False},
        "ranking_comparison":comparison.to_dict("records"),
        "runtime_seconds":perf_counter()-started}
    (out_dir/"ranking_summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False,default=str),encoding="utf-8")
    return summary
