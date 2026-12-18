#!/usr/bin/env python3
"""Read-only exploratory analysis for the ZENITH RT-05 pack.

Reads the canonical data/, baseline outputs in submission/, and the public
training labels. Writes reproducible summaries under reports/eda/ only.
No models are fitted and no input files are modified.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NON_ISSUES = {"NI01", "NI02", "NI03"}
ISSUE_TYPES = [f"IT{i:02d}" for i in range(1, 31)] + ["NI01", "NI02", "NI03"]
SEVERITIES = ["low", "medium", "high", "critical"]


def safe_json(obj):
    if isinstance(obj, (np.integer,)): return int(obj)
    if isinstance(obj, (np.floating,)): return float(obj)
    if isinstance(obj, (np.ndarray,)): return obj.tolist()
    if isinstance(obj, (pd.Timestamp,)): return obj.isoformat()
    if pd.isna(obj): return None
    raise TypeError(f"Cannot JSON serialize {type(obj)}")


def norm_exact(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def f1_table(y_true, y_pred, labels):
    rows = []
    for label in labels:
        tp = int(((y_true == label) & (y_pred == label)).sum())
        fp = int(((y_true != label) & (y_pred == label)).sum())
        fn = int(((y_true == label) & (y_pred != label)).sum())
        support = tp + fn
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / support if support else 0.0
        rows.append({"label": label, "support": support, "precision": precision,
                     "recall": recall, "f1": 2*precision*recall/(precision+recall) if precision+recall else 0.0})
    return pd.DataFrame(rows)


def near_duplicate_pairs(frame: pd.DataFrame, text_col="text", threshold=0.92):
    """Conservative candidate blocked pairwise similarity, on distinct labeled texts.

    Restricts comparisons to same first-four-word bucket and within a 20% length
    band. Large boilerplate buckets are deterministically capped for speed.
    """
    unique = frame[["feedback_id", text_col, "issue_type_id"]].copy()
    unique["norm"] = unique[text_col].map(norm_exact)
    unique = unique[unique["norm"].str.len().ge(10)].drop_duplicates("norm")
    buckets = defaultdict(list)
    for row in unique.itertuples(index=False):
        toks = row.norm.split()
        key = " ".join(toks[:4])
        buckets[key].append(row)
    pairs = []
    for items in buckets.values():
        items.sort(key=lambda r: len(r.norm))
        if len(items) > 100:
            items = items[:100]
        for i, left in enumerate(items):
            for right in items[i+1:]:
                if len(right.norm) > len(left.norm) * 1.20:
                    break
                matcher = SequenceMatcher(None, left.norm, right.norm, autojunk=True)
                if matcher.quick_ratio() < threshold:
                    continue
                sim = matcher.ratio()
                if sim >= threshold:
                    pairs.append({"feedback_id_a": left.feedback_id, "feedback_id_b": right.feedback_id,
                                  "similarity": round(sim, 4), "same_issue_type": left.issue_type_id == right.issue_type_id,
                                  "text_a": left.text[:240], "text_b": right.text[:240]})
    return pd.DataFrame(pairs)


def run(data_dir: Path, predictions_path: Path, labels_path: Path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    fb = pd.read_csv(data_dir / "feedback.csv", dtype={"feedback_id": str, "store_id": str}, keep_default_na=False)
    labels = pd.read_csv(labels_path, dtype=str, keep_default_na=False)
    pred = pd.read_csv(predictions_path, dtype=str, keep_default_na=False)
    tax = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(data_dir / "store_master.csv", dtype=str, keep_default_na=False)
    cal = pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False)
    fb["created_at"] = pd.to_datetime(fb.created_at, errors="coerce")
    fb["week_start"] = fb.created_at.dt.to_period("W-SUN").dt.start_time
    fb["text"] = fb.text.fillna("").astype(str)
    fb["char_length"] = fb.text.str.len()
    fb["token_count"] = fb.text.str.findall(r"\b[\w']+\b").str.len()

    labelled = labels.merge(fb[["feedback_id", "text", "channel", "created_at", "week_start", "store_id", "rating"]],
                            on="feedback_id", how="left", validate="one_to_one")
    labelled = labelled.merge(pred.add_suffix("_pred"), left_on="feedback_id", right_on="feedback_id_pred", how="left", validate="one_to_one")
    labelled = labelled.merge(tax[["issue_type_id", "issue_type", "owner_function", "policy_severity_floor", "is_actionable_category"]],
                              on="issue_type_id", how="left", validate="many_to_one")

    # Label distribution and taxonomy relationships.
    cat = labels.issue_type_id.value_counts().reindex(ISSUE_TYPES, fill_value=0).rename_axis("issue_type_id").reset_index(name="count")
    cat["share"] = cat["count"] / len(labels)
    cat = cat.merge(tax[["issue_type_id", "issue_type", "owner_function", "policy_severity_floor", "is_actionable_category"]], on="issue_type_id", how="left")
    cat.to_csv(out_dir / "category_distribution.csv", index=False)
    severity = labels.severity.value_counts().reindex(SEVERITIES, fill_value=0).rename_axis("severity").reset_index(name="count")
    severity["share"] = severity["count"] / len(labels)
    severity.to_csv(out_dir / "severity_distribution.csv", index=False)
    actionable = labels.actionable.astype(int).value_counts().reindex([0,1], fill_value=0).rename_axis("actionable").reset_index(name="count")
    actionable["share"] = actionable["count"] / len(labels)
    actionable.to_csv(out_dir / "actionability_distribution.csv", index=False)
    sev_cross = pd.crosstab(labels.issue_type_id, labels.severity).reindex(index=ISSUE_TYPES, columns=SEVERITIES, fill_value=0)
    sev_cross.to_csv(out_dir / "issue_by_severity.csv")
    act_cross = pd.crosstab(labels.issue_type_id, labels.actionable).reindex(index=ISSUE_TYPES, columns=["0","1"], fill_value=0)
    act_cross.to_csv(out_dir / "issue_by_actionable.csv")
    floor_counts = labelled.groupby(["policy_severity_floor", "severity"], dropna=False).size().rename("count").reset_index()
    floor_counts.to_csv(out_dir / "severity_by_policy_floor.csv", index=False)
    cat_act = labelled.groupby(["is_actionable_category", "actionable"], dropna=False).size().rename("count").reset_index()
    cat_act.to_csv(out_dir / "actionability_by_category_policy.csv", index=False)
    floor_order = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    floor_violation = labelled[(labelled.policy_severity_floor.map(floor_order) > labelled.severity.map(floor_order))]
    floor_violation[["feedback_id","issue_type_id","severity","policy_severity_floor"]].to_csv(out_dir / "below_policy_floor.csv", index=False)

    # Text and channel profiles.
    fb.groupby("channel").agg(records=("feedback_id","size"), mean_chars=("char_length","mean"), median_chars=("char_length","median"),
                               p90_chars=("char_length",lambda x:x.quantile(.9)), mean_tokens=("token_count","mean"), median_tokens=("token_count","median"))\
      .reset_index().to_csv(out_dir / "channel_text_profile.csv", index=False)
    fb.channel.value_counts().rename_axis("channel").reset_index(name="count").assign(share=lambda x:x["count"]/len(fb)).to_csv(out_dir / "channel_distribution.csv", index=False)
    tokens = fb.text.str.lower().str.findall(r"\b[\w']+\b")
    # These lexical sets are transparent indicators, not a language detector.
    hi = {"hai","nahi","nahin","kya","ka","ki","ke","mein","mera","meri","bahut","accha","acha","kharab","khatam","saman","paise","paisa","gaali","pagar","khaali"}
    ta = {"illa","irukku","venum","pannunga","romba","nalla","kudunga","porul","thanni","azhugi","puzhu","vaanga","seri"}
    mr = {"aahe","nahi","khup","changla","pagar","saaman","rikam","sampla","pahije","kide","ghya","bhaji"}
    en = {"the","is","was","are","not","no","and","but","with","store","staff","refund","product","please","app","bill","shelf","again","very"}
    lower_text = fb.text.str.lower()
    token_sets = tokens.map(set)
    fb["has_hinglish_cues"] = token_sets.map(lambda x: bool(x & hi))
    fb["has_tamil_translit_cues"] = token_sets.map(lambda x: bool(x & ta))
    fb["has_marathi_translit_cues"] = token_sets.map(lambda x: bool(x & mr))
    fb["has_english_cues"] = token_sets.map(lambda x: bool(x & en))
    fb["has_nonascii_char"] = fb.text.map(lambda t:any(ord(c)>127 for c in t))
    fb["has_elongation"] = lower_text.map(lambda t: bool(re.search(r"([a-z])\1\1", t)))
    fb["has_ellipsis_or_truncation"] = fb.text.str.contains(r"(?:\.\.\.|…|\[inaudible\]|\b(?:contd|cont\.)\b)", case=False, regex=True)
    fb["has_digit_or_order_ref"] = fb.text.str.contains(r"\d", regex=True)
    fb["has_jargon_cue"] = lower_text.str.contains(r"\b(?:frzr|grn|oos|fefo|sm|amc)\b", regex=True)
    lang_summary = {col:{"count":int(fb[col].sum()),"share":float(fb[col].mean())} for col in ["has_hinglish_cues","has_tamil_translit_cues","has_marathi_translit_cues","has_english_cues","has_nonascii_char","has_elongation","has_ellipsis_or_truncation","has_digit_or_order_ref","has_jargon_cue"]}
    lang_summary["english_plus_code_mixed_cue"]={"count":int((fb.has_english_cues & (fb.has_hinglish_cues|fb.has_tamil_translit_cues|fb.has_marathi_translit_cues)).sum()),"share":float((fb.has_english_cues & (fb.has_hinglish_cues|fb.has_tamil_translit_cues|fb.has_marathi_translit_cues)).mean())}
    fb.loc[fb.has_hinglish_cues|fb.has_tamil_translit_cues|fb.has_marathi_translit_cues|fb.has_elongation|fb.has_ellipsis_or_truncation|fb.has_jargon_cue,
           ["feedback_id","channel","text","has_hinglish_cues","has_tamil_translit_cues","has_marathi_translit_cues","has_elongation","has_ellipsis_or_truncation","has_jargon_cue"]].head(120).to_csv(out_dir / "text_pattern_examples.csv", index=False)

    # Repeated text analysis (literal and normalized) on all records.
    fb["norm_text"] = fb.text.map(norm_exact)
    raw_sizes=fb.groupby("text", dropna=False).size()
    norm_sizes=fb.groupby("norm_text", dropna=False).size()
    exact_dup_rows=int((raw_sizes[raw_sizes>1]-1).sum())
    norm_dup_rows=int((norm_sizes[norm_sizes>1]-1).sum())
    exact_groups=int((raw_sizes>1).sum()); norm_groups=int((norm_sizes>1).sum())
    # Labeled repeat consistency, useful for leakage analysis.
    lab_norm=labelled.assign(norm_text=labelled.text.map(norm_exact))
    repeat_groups=lab_norm[lab_norm.norm_text.ne("")].groupby("norm_text").filter(lambda g:len(g)>1)
    inconsistent_groups=int(repeat_groups.groupby("norm_text").issue_type_id.nunique().gt(1).sum()) if len(repeat_groups) else 0
    near=near_duplicate_pairs(labelled)
    near.to_csv(out_dir / "near_duplicate_labeled_pairs.csv", index=False)

    # Missing-store and locality name matching; exact locality token containment only.
    locality={r.store_id:r.store_name.split(" ",2)[2].strip() for r in stores.itertuples()}
    local_patterns=[(sid,name,re.compile(r"(?<!\w)"+re.escape(name)+r"(?!\w)",re.I)) for sid,name in locality.items()]
    missing=fb[fb.store_id.eq("")].copy()
    def match_localities(text): return [(sid,name) for sid,name,rx in local_patterns if rx.search(text)]
    matched=missing.text.map(match_localities)
    n_match=int(matched.map(bool).sum()); n_unique=int(matched.map(lambda x:len(x)==1).sum()); n_multi=int(matched.map(lambda x:len(x)>1).sum())
    locality_rows=[]
    for row,matches in zip(missing.itertuples(),matched):
        if matches: locality_rows.append({"feedback_id":row.feedback_id,"created_at":row.created_at,"channel":row.channel,"candidate_store_ids":";".join(x[0] for x in matches),"candidate_localities":";".join(x[1] for x in matches),"text":row.text[:300]})
    pd.DataFrame(locality_rows).to_csv(out_dir / "missing_store_locality_candidates.csv", index=False)
    # Estimate exact-token locality matcher precision where store_id is known.
    known=fb[fb.store_id.ne("")]
    known_match=known.text.map(match_localities)
    n_known_any=int(known_match.map(bool).sum())
    n_known_correct=int(sum(any(sid==r.store_id for sid,_ in ms) for r,ms in zip(known.itertuples(),known_match)))
    n_known_wrong=int(sum(bool(ms) and not any(sid==r.store_id for sid,_ in ms) for r,ms in zip(known.itertuples(),known_match)))

    # Weekly volume at full, channel, region, store and store-size normalized levels.
    store_dim=stores[["store_id","region","format","avg_weekly_footfall","size_sqft"]].copy()
    store_dim["avg_weekly_footfall"]=pd.to_numeric(store_dim.avg_weekly_footfall,errors="coerce")
    weekly=fb.groupby(["week_start","channel"],dropna=False).size().rename("records").reset_index()
    weekly.to_csv(out_dir / "weekly_volume_by_channel.csv",index=False)
    known_fb=fb[fb.store_id.ne("")].merge(store_dim,on="store_id",how="left",validate="many_to_one")
    weekly_store=known_fb.groupby(["week_start","store_id","region","format"],dropna=False).size().rename("records").reset_index()
    weekly_store=weekly_store.merge(store_dim[["store_id","avg_weekly_footfall"]],on="store_id",how="left")
    weekly_store["records_per_10k_footfall"]=weekly_store.records/weekly_store.avg_weekly_footfall*10000
    weekly_store.to_csv(out_dir / "weekly_volume_by_store_region.csv",index=False)
    weekly_region=known_fb.groupby(["week_start","region","channel"],dropna=False).size().rename("records").reset_index()
    weekly_region.to_csv(out_dir / "weekly_volume_by_region_channel.csv",index=False)
    wsum=fb.groupby("week_start").agg(records=("feedback_id","size"),known_store_records=("store_id",lambda s:(s!="").sum())).reset_index()
    wsum["missing_store_records"]=wsum.records-wsum.known_store_records
    wsum.to_csv(out_dir / "weekly_volume_summary.csv",index=False)

    # Baseline train-sample classification report/confusions.
    issue_metrics=f1_table(labelled.issue_type_id.to_numpy(),labelled.issue_type_id_pred.to_numpy(),ISSUE_TYPES)
    sev_metrics=f1_table(labelled.severity.to_numpy(),labelled.severity_pred.to_numpy(),SEVERITIES)
    act_metrics=f1_table(labelled.actionable.astype(str).to_numpy(),labelled.actionable_pred.astype(str).to_numpy(),["1"])
    # Preserve scorable report by full confusion matrices.
    pd.crosstab(labelled.issue_type_id,labelled.issue_type_id_pred,dropna=False).reindex(index=ISSUE_TYPES,columns=ISSUE_TYPES,fill_value=0).to_csv(out_dir/"baseline_issue_confusion.csv")
    pd.crosstab(labelled.severity,labelled.severity_pred,dropna=False).to_csv(out_dir/"baseline_severity_confusion.csv")
    pd.crosstab(labelled.actionable.astype(str),labelled.actionable_pred,dropna=False).to_csv(out_dir/"baseline_actionable_confusion.csv")
    issue_metrics=issue_metrics.merge(cat[["issue_type_id","issue_type","policy_severity_floor"]],left_on="label",right_on="issue_type_id",how="left").drop(columns="issue_type_id")
    issue_metrics.to_csv(out_dir/"baseline_issue_class_metrics.csv",index=False)
    sev_metrics.to_csv(out_dir/"baseline_severity_class_metrics.csv",index=False)
    act_metrics.to_csv(out_dir/"baseline_actionable_class_metrics.csv",index=False)
    mistakes=labelled[labelled.issue_type_id.ne(labelled.issue_type_id_pred)].groupby(["issue_type_id","issue_type_id_pred"]).size().rename("count").reset_index().sort_values("count",ascending=False)
    mistakes.to_csv(out_dir/"baseline_top_issue_confusions.csv",index=False)
    worst=issue_metrics.sort_values(["f1","support"],ascending=[True,False]).head(10)

    # Compact aggregate facts, all derived from source tables.
    trainweek=labelled.week_start.dt.strftime("%Y-%m-%d").value_counts().sort_index()
    severe_types=set(tax.loc[tax.policy_severity_floor.isin(["high","critical"]),"issue_type_id"])
    severe_lbl=labelled[labelled.issue_type_id.isin(severe_types)]
    summary={
      "inputs":{"feedback_rows":len(fb),"training_label_rows":len(labels),"prediction_rows":len(pred),"store_count":len(stores),"calendar_weeks":len(cal)},
      "label_distribution":{"category_counts":dict(zip(cat.issue_type_id,cat["count"])),"category_min":int(cat["count"].min()),"category_max":int(cat["count"].max()),"category_imbalance_max_over_min":float(cat["count"].max()/cat["count"].min()),"zero_support_categories":cat.loc[cat["count"].eq(0),"issue_type_id"].tolist(),"severity_counts":dict(zip(severity.severity,severity["count"])),"actionable_counts":dict(zip(actionable.actionable.astype(str),actionable["count"])),"labels_by_week":{str(k):int(v) for k,v in trainweek.items()}},
      "text":{"char_length":{"mean":float(fb.char_length.mean()),"median":float(fb.char_length.median()),"p90":float(fb.char_length.quantile(.9)),"p99":float(fb.char_length.quantile(.99)),"min":int(fb.char_length.min()),"max":int(fb.char_length.max())},"token_count":{"mean":float(fb.token_count.mean()),"median":float(fb.token_count.median()),"p90":float(fb.token_count.quantile(.9))},"patterns":lang_summary,"language_cue_note":"Small transparent token cue lists are rough indicators only, not reliable language identification."},
      "duplicates":{"raw_exact_duplicate_excess_rows":exact_dup_rows,"raw_exact_duplicate_groups":exact_groups,"normalized_duplicate_excess_rows":norm_dup_rows,"normalized_duplicate_groups":norm_groups,"labeled_normalized_repeat_rows":int(len(repeat_groups)),"labeled_repeat_groups_with_conflicting_issue_type":inconsistent_groups,"near_duplicate_labeled_pairs_threshold_0_92":int(len(near)),"near_duplicate_pairs_different_issue_type":int((~near.same_issue_type).sum()) if len(near) else 0,"near_duplicate_method":"Pairs only among labeled examples; NFKC/casefold/token-punctuation normalization, shared first four normalized tokens, 80-120% length ratio, quick-ratio prefilter, SequenceMatcher >=0.92. Buckets above 100 rows are deterministically capped; this is a candidate screen, not corpus-wide recall."},
      "store_locality":{"missing_store_rows":len(missing),"missing_store_with_locality_match":n_match,"missing_store_unique_locality_match":n_unique,"missing_store_ambiguous_multi_match":n_multi,"known_store_rows_with_any_locality_match":n_known_any,"known_store_rows_correct_locality_match":n_known_correct,"known_store_rows_wrong_locality_match":n_known_wrong,"known_match_precision_when_any_locality_match":n_known_correct/n_known_any if n_known_any else None,"locality_note":"Exact case-insensitive locality token matches only; real-world aliases/short localities are not established."},
      "weekly_volume":{"weekly_total_min":int(wsum.records.min()),"weekly_total_max":int(wsum.records.max()),"weekly_total_mean":float(wsum.records.mean()),"known_store_records":int((fb.store_id!="").sum()),"missing_store_records":int((fb.store_id=="").sum()),"stores_with_feedback":int(known_fb.store_id.nunique()),"median_store_week_count":float(weekly_store.records.median()),"store_week_normalized_rate_median_per_10k_footfall":float(weekly_store.records_per_10k_footfall.median())},
      "policy_and_actionability":{"labeled_records_below_taxonomy_severity_floor":int(len(floor_violation)),"label_actionable_nonissue_count":int(((labels.issue_type_id.isin(NON_ISSUES))&(labels.actionable.astype(int)==1)).sum()),"label_nonactionable_issue_count":int(((~labels.issue_type_id.isin(NON_ISSUES))&(labels.actionable.astype(int)==0)).sum()),"policy_high_floor_types":sorted(severe_types)},
      "baseline":{"train_rows_scored":len(labelled),"missing_joined_predictions":int(labelled.issue_type_id_pred.isna().sum()),"macro_f1":float(issue_metrics.f1.mean()),"worst_issue_types":worst[["label","issue_type","support","precision","recall","f1"]].to_dict("records"),"issue_type_errors":int(labelled.issue_type_id.ne(labelled.issue_type_id_pred).sum()),"severity_errors":int(labelled.severity.ne(labelled.severity_pred).sum()),"actionable_errors":int(labelled.actionable.astype(int).ne(labelled.actionable_pred.astype(int)).sum())}
    }
    (out_dir/"eda_summary.json").write_text(json.dumps(summary,indent=2,default=safe_json),encoding="utf-8")
    # Human-readable brief with methods and interpretation caveats.
    md=["# RT-05 EDA summary", "", "Generated by `FULL_CODE/eda.py`; inputs are the public pack data, public training labels, and saved baseline predictions.", "", "## Dataset and labels", "",
        f"- Feedback: {len(fb):,}; public labeled sample: {len(labels):,}; stores: {len(stores)}; calendar weeks: {len(cal)}.",
        f"- Label category support ranges from {cat['count'].min()} to {cat['count'].max()} (max/min {cat['count'].max()/cat['count'].min():.2f}).",
        f"- Severity: {', '.join(f'{r.severity} {int(r.count)} ({r.share:.1%})' for r in severity.itertuples())}.",
        f"- Actionable: {int(actionable.loc[actionable.actionable.astype(str)=='1','count'].iloc[0])} positive, {int(actionable.loc[actionable.actionable.astype(str)=='0','count'].iloc[0])} negative.", "",
        "## Text, duplicates, and locality", "",
        f"- Text length: median {fb.char_length.median():.0f} chars; p90 {fb.char_length.quantile(.9):.0f}; median {fb.token_count.median():.0f} whitespace-like tokens.",
        f"- Literal duplicate excess rows: {exact_dup_rows}; normalized duplicate excess rows: {norm_dup_rows}; labeled near-duplicate candidate pairs at >=0.92: {len(near)}.",
        f"- Missing store ID: {len(missing)}. Exact locality matching found {n_unique} unique candidates and {n_multi} ambiguous records. In known-store rows, exact locality hits matched the recorded store {n_known_correct}/{n_known_any} times.",
        "- Code-mix indicators use small cue lists and are not language classification; see `eda_summary.json` and `text_pattern_examples.csv`.", "",
        "## Baseline training-sample errors", "",
        f"- Issue macro-F1 on the public labeled sample: {issue_metrics.f1.mean():.4f}; issue errors: {summary['baseline']['issue_type_errors']:,}/{len(labels):,}.",
        f"- Worst-supported-class F1 values by ascending score: {', '.join(f'{r.label} {r.f1:.3f} (n={r.support})' for r in worst.itertuples())}.",
        "- Full confusion matrices and per-class precision/recall/F1 are separate CSVs in this directory.", "",
        "## Important limits", "",
        "- The labeled sample deliberately over-samples rare types; its class percentages are not stream prevalence.",
        "- Training-sample error metrics are in-sample with respect to the fixed baseline rules and are not hidden-test estimates.",
        "- Near-duplicate search is blocked and run on labeled records only; it can miss paraphrases outside candidate blocks.",
        "- All time summaries use feedback timestamps and the provided calendar. Emerging detection must remain as-of and causal.", ""]
    (out_dir/"EDA_REPORT.md").write_text("\n".join(md),encoding="utf-8")
    print(json.dumps({"output_dir":str(out_dir),"summary":summary},indent=2,default=safe_json))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir",type=Path,default=ROOT/"data")
    ap.add_argument("--predictions",type=Path,default=ROOT/"submission"/"R5_predictions.csv")
    ap.add_argument("--labels",type=Path,default=ROOT/"data"/"feedback_labels_train.csv")
    ap.add_argument("--out-dir",type=Path,default=ROOT/"reports"/"eda")
    a=ap.parse_args()
    run(a.data_dir,a.predictions,a.labels,a.out_dir)

if __name__=="__main__": main()
