"""Leakage-safe weekly feedback aggregation and causal classifier predictions.

This module prepares data for later anomaly scoring. It intentionally defines
no alert thresholds or final anomaly score.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CODE = ROOT / "FULL_CODE"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from actionability_classifier import ActionabilityClassifier, enforce_actionability_constraints
from critical_severity_margin import CriticalMarginSeverity
from detection.cold_start import label_cold_start
from issue_classifier import IssueTypeClassifier
from preprocessing.data import load_feedback, load_labels, load_stores
from preprocessing.locality import add_locality_inference, locality_from_store_name
from preprocessing.text import normalized_duplicate_group_id, normalize_text
from severity_classifier import SeverityClassifier, enforce_policy_floors
from validation.splits import FOLD_SPECS

AGGREGATE_COLUMNS = [
    "store_id", "issue_type_id", "week_start", "total_store_feedback_volume",
    "unique_store_feedback_volume", "raw_issue_feedback_count", "issue_feedback_count",
    "actionable_issue_count", "high_severity_count", "critical_severity_count",
    "unique_normalized_feedback_count", "complaint_rate", "supporting_feedback_ids",
]


def week_start_for_dates(values) -> pd.Series:
    """Return Monday dates for timestamps, preserving a Series index."""
    parsed = pd.to_datetime(values, errors="coerce")
    return (parsed.dt.normalize() - pd.to_timedelta(parsed.dt.day_of_week, unit="D")).dt.normalize()


def filter_as_of_week(feedback: pd.DataFrame, as_of_week_start: str | pd.Timestamp) -> pd.DataFrame:
    """Keep only rows through Sunday 23:59:59 of the requested Monday week."""
    monday = pd.Timestamp(as_of_week_start).normalize()
    if monday.weekday() != 0:
        raise ValueError("as_of_week_start must be a Monday")
    timestamps = pd.to_datetime(feedback.created_at, errors="raise")
    return feedback.loc[timestamps.lt(monday + pd.Timedelta(days=7))].copy()


def _dedup_key(text, feedback_id) -> str:
    normalized = normalize_text(text)
    # Empty messages carry no evidence for exact-text deduplication.
    return normalized_duplicate_group_id(normalized) if normalized else f"EMPTY:{feedback_id}"


def add_causal_locality_inference(feedback: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """Resolve missing IDs using only stores opened by that feedback week's end."""
    frame = feedback.copy()
    if "week_start" not in frame:
        frame["week_start"] = week_start_for_dates(frame.created_at)
    known = stores.copy()
    if "opened_date" in known:
        known["opened_date"] = pd.to_datetime(known.opened_date, errors="coerce")
    results = []
    for monday, part in frame.groupby("week_start", sort=True):
        if "opened_date" in known:
            eligible = known[known.opened_date.isna() | known.opened_date.le(pd.Timestamp(monday) + pd.Timedelta(days=6))]
        else:
            eligible = known
        results.append(add_locality_inference(part, eligible))
    return pd.concat(results, axis=0).sort_index() if results else add_locality_inference(frame, stores)


def _calendar(calendar: pd.DataFrame) -> pd.DataFrame:
    required = {"week_start", "week_end", "week_index"}
    if required - set(calendar.columns):
        raise ValueError(f"week calendar missing {sorted(required - set(calendar.columns))}")
    result = calendar.copy()
    result["week_start"] = pd.to_datetime(result.week_start, errors="raise").dt.normalize()
    result["week_end"] = pd.to_datetime(result.week_end, errors="raise").dt.normalize()
    result["week_index"] = pd.to_numeric(result.week_index, errors="raise").astype(int)
    if result.week_start.duplicated().any() or result.week_start.dt.day_of_week.ne(0).any():
        raise ValueError("week calendar must have unique Monday starts")
    return result.sort_values("week_start").reset_index(drop=True)


def _complete_weekly_grid(observed: pd.DataFrame, stores: pd.DataFrame, taxonomy: pd.DataFrame,
                           calendar: pd.DataFrame) -> pd.DataFrame:
    cols = [c for c in ("store_id", "region", "opened_date") if c in stores.columns]
    store_frame = stores[cols].copy()
    if "region" not in store_frame:
        store_frame["region"] = pd.NA
    if "opened_date" not in store_frame:
        store_frame["opened_date"] = pd.NaT
    store_frame["opened_date"] = pd.to_datetime(store_frame.opened_date, errors="coerce")
    observed_stores = observed.groupby("store_id", as_index=False).week_start.min().rename(columns={"week_start": "first_observed_week"})
    store_frame = store_frame.merge(observed_stores, on="store_id", how="outer", validate="one_to_one")
    store_frame["opened_date"] = store_frame.opened_date.fillna(store_frame.first_observed_week).fillna(calendar.week_start.min())
    issues = taxonomy.issue_type_id.astype(str).tolist()
    weeks = calendar.week_start.tolist()
    grid = pd.MultiIndex.from_product([store_frame.store_id.astype(str), issues, weeks],
                                      names=["store_id", "issue_type_id", "week_start"]).to_frame(index=False)
    if "is_actionable_category" in taxonomy:
        issue_flags = taxonomy[["issue_type_id", "is_actionable_category"]].copy()
        issue_flags["is_actionable_category"] = pd.to_numeric(issue_flags.is_actionable_category, errors="coerce").fillna(0).astype(int)
        grid = grid.merge(issue_flags, on="issue_type_id", how="left", validate="many_to_one")
    else:
        grid["is_actionable_category"] = 1
    grid = grid.merge(store_frame, on="store_id", how="left", validate="many_to_one")
    week_end = calendar.set_index("week_start").week_end
    grid = grid[grid.week_start.map(week_end).ge(grid.opened_date.dt.normalize())].copy()
    volumes = observed.groupby(["store_id", "week_start"], as_index=False).agg(
        total_store_feedback_volume=("total_store_feedback_volume", "max"),
        unique_store_feedback_volume=("unique_store_feedback_volume", "max"))
    issue_stats = observed.drop(columns=["total_store_feedback_volume", "unique_store_feedback_volume"])
    merged = grid.merge(volumes, on=["store_id", "week_start"], how="left", validate="many_to_one")
    metrics = ["total_store_feedback_volume", "unique_store_feedback_volume", "raw_issue_feedback_count",
               "issue_feedback_count", "actionable_issue_count", "high_severity_count", "critical_severity_count",
               "unique_normalized_feedback_count", "supporting_feedback_ids"]
    merged = merged.merge(issue_stats, on=["store_id", "issue_type_id", "week_start"], how="left", validate="one_to_one")
    for col in metrics:
        if col == "supporting_feedback_ids":
            merged[col] = merged[col].fillna("")
        else:
            merged[col] = pd.to_numeric(merged[col], errors="coerce").fillna(0).astype(int)
    denominator = merged.unique_store_feedback_volume
    merged["complaint_rate"] = np.divide(merged.issue_feedback_count, denominator,
        out=np.zeros(len(merged), dtype=float), where=denominator.to_numpy() > 0)
    merged.loc[merged.is_actionable_category.ne(1), "complaint_rate"] = 0.0
    return merged[["store_id", "issue_type_id", "week_start", "total_store_feedback_volume",
                   "unique_store_feedback_volume", "raw_issue_feedback_count", "issue_feedback_count",
                   "actionable_issue_count", "high_severity_count", "critical_severity_count",
                   "unique_normalized_feedback_count", "region", "is_actionable_category", "complaint_rate", "supporting_feedback_ids"]]


def aggregate_weekly_as_of(feedback: pd.DataFrame, predictions: pd.DataFrame,
                           calendar: pd.DataFrame, stores: pd.DataFrame,
                           taxonomy: pd.DataFrame, as_of_week_start: str | pd.Timestamp | None = None
                           ) -> tuple[pd.DataFrame, dict]:
    """Aggregate rows only through requested Sunday; duplicate text is counted once per store/week/category.

    Raw store volume remains a record count. Issue, actionable, severity, and
    unique-volume statistics use distinct nonempty normalized texts; empty
    messages each remain independent. No official classification rows are
    removed or rewritten.
    """
    started = perf_counter()
    required_fb = {"feedback_id", "created_at", "store_id", "text"}
    if required_fb - set(feedback.columns):
        raise ValueError(f"feedback missing {sorted(required_fb - set(feedback.columns))}")
    required_pred = {"feedback_id", "issue_type_id", "severity", "actionable"}
    if required_pred - set(predictions.columns):
        raise ValueError(f"predictions missing {sorted(required_pred - set(predictions.columns))}")
    cal = _calendar(calendar)
    fb = feedback.copy()
    fb["created_at"] = pd.to_datetime(fb.created_at, errors="raise")
    # Filter before locality matching, normalized grouping, prediction joins,
    # count tables or baselines so post-cutoff rows cannot affect those steps.
    if as_of_week_start is not None:
        fb = filter_as_of_week(fb, as_of_week_start)
    fb["week_start"] = week_start_for_dates(fb.created_at)
    fb = fb.merge(cal[["week_start", "week_index"]], on="week_start", how="left", validate="many_to_one")
    if fb.week_index.isna().any():
        raise ValueError("feedback timestamps do not map to the official week calendar")
    preds = predictions[["feedback_id", "issue_type_id", "severity", "actionable"]].copy()
    if preds.feedback_id.duplicated().any():
        raise ValueError("prediction feedback_id values must be unique")
    fb = fb.merge(preds, on="feedback_id", how="left", validate="one_to_one", indicator=True)
    if not fb._merge.eq("both").all():
        raise ValueError(f"{int((~fb._merge.eq('both')).sum())} as-of feedback rows have no prediction")
    fb = fb.drop(columns="_merge")
    fb["actionable"] = pd.to_numeric(fb.actionable, errors="raise").astype(int)
    fb = add_causal_locality_inference(fb, stores)
    evidence_match = [official_evidence_store_match(row, resolved, stores)[0]
                      if pd.notna(resolved) and str(resolved).strip() else False
                      for (_, row), resolved in zip(fb.iterrows(), fb.store_id_resolved)]
    fb["official_evidence_store_eligible"] = np.asarray(evidence_match, dtype=bool)
    fb["_dedup_key"] = [_dedup_key(t, fid) for t, fid in zip(fb.text, fb.feedback_id)]
    fb["_record_store"] = fb.store_id_resolved.fillna("").astype(str)

    missing_store_mask = fb._record_store.eq("")
    store_rows = fb.loc[~missing_store_mask].copy()
    raw_volume = store_rows.groupby(["_record_store", "week_start"], observed=True).size().rename("total_store_feedback_volume")
    unique_volume = store_rows.drop_duplicates(["_record_store", "week_start", "_dedup_key"]).groupby(
        ["_record_store", "week_start"], observed=True).size().rename("unique_store_feedback_volume")
    # Deduplicate per store/week/text across predicted categories too, so an
    # identical message cannot inflate two issue counts because context made
    # its predictions differ. The earliest deterministic row owns that group.
    # If it cannot prove store locality, use an eligible duplicate instead.
    dedup_all = store_rows.sort_values(["created_at", "feedback_id"], kind="mergesort")
    dedup_all = dedup_all.drop_duplicates(
        ["_record_store", "week_start", "_dedup_key", "official_evidence_store_eligible"], keep="first")
    dedup = dedup_all[dedup_all.official_evidence_store_eligible].copy()
    group_keys = ["_record_store", "issue_type_id", "week_start"]
    observed = dedup.groupby(group_keys, observed=True).agg(
        issue_feedback_count=("feedback_id", "size"),
        actionable_issue_count=("actionable", "sum"),
        high_severity_count=("severity", lambda s: int(s.astype(str).eq("high").sum())),
        critical_severity_count=("severity", lambda s: int(s.astype(str).eq("critical").sum())),
        unique_normalized_feedback_count=("_dedup_key", "nunique"),
        supporting_feedback_ids=("feedback_id", lambda s: ";".join(s.astype(str))),
    ).reset_index().rename(columns={"_record_store": "store_id"})
    raw_issue = store_rows.groupby(group_keys, observed=True).size().rename("raw_issue_feedback_count").reset_index().rename(columns={"_record_store":"store_id"})
    observed = observed.merge(raw_issue, on=["store_id", "issue_type_id", "week_start"], how="left", validate="one_to_one")
    volume_frame = raw_volume.reset_index().rename(columns={"_record_store":"store_id"}).merge(
        unique_volume.reset_index().rename(columns={"_record_store":"store_id"}),
        on=["store_id", "week_start"], validate="one_to_one")
    observed = observed.merge(volume_frame, on=["store_id", "week_start"], how="left", validate="many_to_one")
    observed["complaint_rate"] = np.divide(observed.issue_feedback_count, observed.unique_store_feedback_volume,
        out=np.zeros(len(observed), dtype=float), where=observed.unique_store_feedback_volume.to_numpy() > 0)
    weekly = _complete_weekly_grid(observed, stores, taxonomy, cal)
    if as_of_week_start is not None:
        cutoff_week = pd.Timestamp(as_of_week_start).normalize()
        weekly = weekly[weekly.week_start.le(cutoff_week)].copy()
    weekly = weekly.sort_values(["week_start", "store_id", "issue_type_id"], kind="mergesort").reset_index(drop=True)
    quality = {
        "as_of_week_start": str(pd.Timestamp(as_of_week_start).date()) if as_of_week_start is not None else None,
        "feedback_rows_in_scope": int(len(fb)),
        "feedback_rows_with_store_assignment": int((~missing_store_mask).sum()),
        "feedback_rows_without_resolved_store": int(missing_store_mask.sum()),
        "original_store_id_missing": int(fb.store_id.fillna("").astype(str).str.strip().eq("").sum()),
        "exact_locality_inferred": int(fb.store_id_provenance.eq("exact_locality_name").sum()),
        "ambiguous_locality": int(fb.store_id_provenance.eq("ambiguous_exact_locality").sum()),
        "no_locality_match": int(fb.store_id_provenance.eq("no_locality_match").sum()),
        "provided_store_id": int(fb.store_id_provenance.eq("provided").sum()),
        "official_evidence_store_eligible_rows": int(fb.official_evidence_store_eligible.sum()),
        "duplicate_rows_collapsed_for_issue_statistics": int(len(store_rows) - len(dedup)),
        "blank_text_rows_kept_as_individual_records": int(sum(not normalize_text(x) for x in store_rows.text)),
        "weekly_panel_rows_including_zeroes": int(len(weekly)),
        "zero_count_panel_rows": int(weekly.issue_feedback_count.eq(0).sum()),
        "runtime_seconds": perf_counter() - started,
    }
    return weekly, quality


def add_historical_baselines(weekly: pd.DataFrame, window_weeks: int = 8,
                             as_of_week_start: str | pd.Timestamp | None = None) -> pd.DataFrame:
    """Attach rolling baselines from strictly earlier calendar weeks only."""
    if window_weeks < 1:
        raise ValueError("window_weeks must be positive")
    frame = weekly.copy()
    frame["week_start"] = pd.to_datetime(frame.week_start, errors="raise").dt.normalize()
    if as_of_week_start is not None:
        frame = frame[frame.week_start.le(pd.Timestamp(as_of_week_start).normalize())].copy()
    frame = frame.sort_values(["store_id", "issue_type_id", "week_start"], kind="mergesort")
    metrics = ["issue_feedback_count", "actionable_issue_count", "high_severity_count",
               "critical_severity_count", "complaint_rate"]
    for metric in metrics:
        grouped = frame.groupby(["store_id", "issue_type_id"], sort=False)[metric]
        frame[f"prior_{metric}_mean_{window_weeks}w"] = grouped.transform(
            lambda s: s.shift(1).rolling(window_weeks, min_periods=1).mean())
        frame[f"prior_{metric}_std_{window_weeks}w"] = grouped.transform(
            lambda s: s.shift(1).rolling(window_weeks, min_periods=1).std(ddof=0))
    history = frame.groupby(["store_id", "issue_type_id"], sort=False).cumcount()
    frame["prior_calendar_weeks_available"] = history.astype(int)
    frame["prior_history_sparse"] = frame.prior_calendar_weeks_available.lt(window_weeks)
    # NaN means no preceding observations; don't convert it into an apparent zero baseline.
    return frame.reset_index(drop=True)


def region_and_chain_history(weekly: pd.DataFrame, window_weeks: int = 8,
                             taxonomy: pd.DataFrame | None = None,
                             as_of_week_start: str | pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build regional and chain issue counts and strictly lagged baselines."""
    frame = weekly.copy()
    if as_of_week_start is not None:
        frame = frame[pd.to_datetime(frame.week_start).le(pd.Timestamp(as_of_week_start).normalize())]
    count_cols = ["issue_feedback_count", "actionable_issue_count", "high_severity_count", "critical_severity_count",
                  "total_store_feedback_volume", "unique_store_feedback_volume"]
    regional = frame.groupby(["region", "issue_type_id", "week_start"], dropna=False, as_index=False)[count_cols].sum()
    chain = frame.groupby(["issue_type_id", "week_start"], as_index=False)[count_cols].sum()
    for panel in (regional, chain):
        panel["complaint_rate"] = np.divide(panel.issue_feedback_count, panel.unique_store_feedback_volume,
            out=np.zeros(len(panel), dtype=float), where=panel.unique_store_feedback_volume.to_numpy() > 0)
        if taxonomy is not None and "is_actionable_category" in taxonomy:
            noncomplaints = set(taxonomy.loc[pd.to_numeric(taxonomy.is_actionable_category, errors="coerce").ne(1), "issue_type_id"].astype(str))
            panel.loc[panel.issue_type_id.isin(noncomplaints), "complaint_rate"] = 0.0
    count_cols.append("complaint_rate")
    regional = regional.sort_values(["region", "issue_type_id", "week_start"]).copy()
    chain = chain.sort_values(["issue_type_id", "week_start"]).copy()
    for panel, keys in ((regional, ["region", "issue_type_id"]), (chain, ["issue_type_id"])):
        for metric in count_cols:
            panel[f"prior_{metric}_mean_{window_weeks}w"] = panel.groupby(keys, dropna=False, sort=False)[metric].transform(
                lambda s: s.shift(1).rolling(window_weeks, min_periods=1).mean())
            panel[f"prior_{metric}_std_{window_weeks}w"] = panel.groupby(keys, dropna=False, sort=False)[metric].transform(
                lambda s: s.shift(1).rolling(window_weeks, min_periods=1).std(ddof=0))
    return regional.reset_index(drop=True), chain.reset_index(drop=True)


def official_evidence_store_match(feedback_row: pd.Series, store_id: str, stores: pd.DataFrame) -> tuple[bool, str]:
    """Mirror evaluator check (b): exact provided store ID or missing ID + locality substring."""
    raw_original = feedback_row.get("store_id", "")
    original = "" if raw_original is None or pd.isna(raw_original) else str(raw_original).strip().upper()
    target = str(store_id).strip().upper()
    if original:
        return original == target, "provided_store_id" if original == target else "provided_store_mismatch"
    match = stores.loc[stores.store_id.astype(str).str.upper().eq(target), "store_name"]
    if match.empty:
        return False, "unknown_flag_store"
    locality = locality_from_store_name(match.iloc[0]).lower()
    text = str(feedback_row.get("text", "")).lower()
    ok = bool(locality) and locality in text
    return ok, "missing_store_id_locality_match" if ok else "missing_store_id_locality_absent"


def audit_baseline_flag_evidence(root: Path = ROOT,
                                 as_of_week_start: str | pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reproduce official evidence checks per flag and cited ID; never edits evaluator/files."""
    data = root / "data"
    feedback = pd.read_csv(data / "feedback.csv", dtype=str, keep_default_na=False)
    stores = pd.read_csv(data / "store_master.csv", dtype=str, keep_default_na=False)
    flags = pd.read_csv(root / "submission" / "R5_emerging_flags.csv", dtype=str, keep_default_na=False)
    predictions = pd.read_csv(root / "submission" / "R5_predictions.csv", dtype=str, keep_default_na=False)
    incidents = pd.read_csv(data / "emerging_incidents_train.csv", dtype=str, keep_default_na=False)
    calendar = _calendar(pd.read_csv(data / "week_calendar.csv", dtype=str, keep_default_na=False))
    week_idx = {w.strftime("%Y-%m-%d"): int(i) for w, i in zip(calendar.week_start, calendar.week_index)}
    pred_map = dict(zip(predictions.feedback_id.astype(str), predictions.issue_type_id.astype(str)))
    indexed = feedback.set_index("feedback_id", drop=False)
    # Match evaluator's historical scoring half selection.
    first_incident_week = min(week_idx[str(x)] for x in incidents.onset_week_start)
    half_end = max(calendar.week_index) // 2
    lo, hi = (1, half_end) if first_incident_week <= half_end else (half_end + 1, int(calendar.week_index.max()))
    scored = flags[flags.as_of_week_start.map(week_idx).between(lo, hi)].copy().reset_index(drop=True)
    if as_of_week_start is not None:
        scored = scored[pd.to_datetime(scored.as_of_week_start).le(pd.Timestamp(as_of_week_start).normalize())].reset_index(drop=True)
    details = []
    summary = []
    for n, row in scored.iterrows():
        raw_ids = [x.strip().upper() for x in str(row.evidence_feedback_ids).replace(",", ";").split(";") if x.strip()]
        ids = list(dict.fromkeys(raw_ids))
        good = 0
        for fid in ids:
            reason = "valid"
            if fid not in indexed.index:
                reason = "unknown_id"
            else:
                fb_row = indexed.loc[fid]
                store_ok, store_reason = official_evidence_store_match(fb_row, row.store_id, stores)
                if not store_ok:
                    reason = "other_store"
                elif pd.to_datetime(fb_row.created_at).normalize() < pd.Timestamp(row.as_of_week_start) or pd.to_datetime(fb_row.created_at).normalize() >= pd.Timestamp(row.as_of_week_start) + pd.Timedelta(days=7):
                    reason = "other_week"
                elif pred_map.get(fid) != row.issue_type_id:
                    reason = "other_issue_type_in_your_predictions"
                else:
                    good += 1
                    reason = "valid"
            details.append({"flag_row": n, "as_of_week_start": row.as_of_week_start,
                            "store_id": row.store_id, "issue_type_id": row.issue_type_id,
                            "feedback_id": fid, "evaluator_reason": reason,
                            "predicted_issue_type": pred_map.get(fid, "")})
        rejected = good < 2
        summary.append({"flag_row": n, "as_of_week_start": row.as_of_week_start,
                        "store_id": row.store_id, "issue_type_id": row.issue_type_id,
                        "unique_evidence_ids": len(ids), "valid_evidence_ids": good,
                        "rejected": rejected,
                        "rejection_reason": "fewer_than_2_evidence_ids_pass_all_checks" if rejected else "accepted"})
    return pd.DataFrame(summary), pd.DataFrame(details)


def _fit_predict_fold(train: pd.DataFrame, target: pd.DataFrame, taxonomy: pd.DataFrame,
                      prediction_source: str) -> pd.DataFrame:
    issues = IssueTypeClassifier(feature_set="word_char_context", model_type="linear_svm", C=1.0,
                                 class_weight="balanced", random_state=20261217, max_iter=1800)
    issues.fit(train, train.issue_type_id.astype(str))
    issue_pred = issues.predict(target)
    severity = SeverityClassifier(C=1.0, class_weight=None, random_state=20261217, use_issue_features=False)
    severity.fit(train, train.severity.astype(str))
    if "critical" in set(severity.classes_.astype(str)):
        sev_model = CriticalMarginSeverity(severity, 0.10)
        severity_pred = sev_model.predict(target, issue_pred, taxonomy, enforce_floors=True)
    else:
        severity_pred = enforce_policy_floors(severity.predict(target), issue_pred, taxonomy)
    action = ActionabilityClassifier(C=1.0, class_weight=None, random_state=20261217, use_stacked_features=False)
    action.fit(train, pd.to_numeric(train.actionable, errors="raise").astype(int))
    action_raw = action.predict(target)
    action_pred = enforce_actionability_constraints(action_raw, issue_pred, taxonomy)
    return pd.DataFrame({"feedback_id": target.feedback_id.astype(str).to_numpy(),
                         "issue_type_id": issue_pred, "severity": severity_pred,
                         "actionable": action_pred.astype(int), "prediction_source": prediction_source})


def generate_causal_predictions(root: Path = ROOT) -> tuple[pd.DataFrame, dict]:
    """Predict all weeks with public-history-only models; separate from final submission inference.

    Weeks before the first validated supervised cutoff use the official fixed
    keyword baseline as a no-label cold-start fallback. Validation weeks 7–13
    are predicted by the matching expanding-window model. Later weeks are
    predicted from artifacts fit on public labels ending in week 13, which all
    precede those weeks.
    """
    started = perf_counter()
    data_dir = root / "data"
    feedback = load_feedback(data_dir / "feedback.csv", data_dir / "store_master.csv")
    labels = load_labels(data_dir / "feedback_labels_train.csv", feedback)
    calendar = _calendar(pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False))
    stores = load_stores(data_dir / "store_master.csv")
    taxonomy = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    tax_index = taxonomy.set_index("issue_type_id")
    feedback["created_at"] = pd.to_datetime(feedback.created_at, errors="raise")
    feedback["week_start"] = week_start_for_dates(feedback.created_at)
    feedback = feedback.merge(calendar[["week_start", "week_index", "labelled_period"]],
                              on="week_start", how="left", validate="many_to_one")
    if feedback.week_index.isna().any():
        raise ValueError("feedback rows do not align to official calendar")
    public = labels.merge(feedback, on="feedback_id", how="inner", suffixes=("", "_fb"), validate="one_to_one")
    public["week_index"] = public.week_index.astype(int)
    if not public.labelled_period.eq("train").all():
        raise ValueError("public labels include future/test rows")
    predictions = []
    cold_end = min(int(spec["valid_start_week"]) for spec in FOLD_SPECS) - 1
    cold_rows = feedback[feedback.week_index.le(cold_end)].copy()
    if len(cold_rows):
        cold = label_cold_start(cold_rows.copy(), tax_index)
        predictions.append(cold[["feedback_id", "issue_type_id", "severity", "actionable"]].assign(
            prediction_source="official_keyword_baseline_cold_start"))
    fold_summary = []
    for spec in FOLD_SPECS:
        train = public[public.week_index.le(int(spec["train_end_week"]))].copy()
        target = feedback[feedback.week_index.between(int(spec["valid_start_week"]), int(spec["valid_end_week"]))].copy()
        if train.empty or target.empty or not train.created_at.max() < target.created_at.min():
            raise ValueError(f"noncausal or empty {spec['fold_id']} prediction block")
        part = _fit_predict_fold(train, target, taxonomy, f"causal_{spec['fold_id']}")
        predictions.append(part)
        fold_summary.append({"fold_id": spec["fold_id"], "training_weeks_end": spec["train_end_week"],
                             "prediction_weeks": [spec["valid_start_week"], spec["valid_end_week"]],
                             "training_rows": len(train), "training_max_date": str(train.created_at.max()),
                             "prediction_rows": len(target), "prediction_min_date": str(target.created_at.min()),
                             "future_label_rows_used": 0})
    future_start = max(int(x) for x in public.week_index) + 1
    future_rows = feedback[feedback.week_index.ge(future_start)].copy()
    post_training_model_rebuild = {"rebuilt": [], "seconds": 0.0, "training_records": 0}
    if len(future_rows):
        # Use the frozen public-label configuration only for later weeks.
        # Rebuild missing ignored model artifacts offline from public labels.
        model_paths = {
            "issue": root / "models" / "issue_type_classifier.joblib",
            "severity": root / "models" / "severity_classifier_critical_margin_0p10.joblib",
            "actionability": root / "models" / "actionability_classifier.joblib",
        }
        import joblib
        if any(not path.exists() for path in model_paths.values()):
            from predict import rebuild_models

            post_training_model_rebuild = rebuild_models(data_dir, model_paths, only_missing=True)
        still_missing = [str(path) for path in model_paths.values() if not path.exists()]
        if still_missing:
            raise FileNotFoundError(f"could not rebuild causal future-week model artifacts: {still_missing}")
        issue_model, severity_model, action_model = (joblib.load(model_paths[k]) for k in ("issue", "severity", "actionability"))
        issue_pred = issue_model.predict(future_rows)
        severity_pred = severity_model.predict(future_rows, issue_pred, taxonomy, enforce_floors=True)
        action_raw = action_model.predict(future_rows)
        action_pred = enforce_actionability_constraints(action_raw, issue_pred, taxonomy)
        predictions.append(pd.DataFrame({"feedback_id": future_rows.feedback_id.astype(str).to_numpy(),
            "issue_type_id": issue_pred, "severity": severity_pred, "actionable": action_pred.astype(int),
            "prediction_source": "frozen_public_model_post_training"}))
    result = pd.concat(predictions, ignore_index=True)
    if result.feedback_id.duplicated().any() or set(result.feedback_id.astype(str)) != set(feedback.feedback_id.astype(str)):
        raise ValueError("causal predictions must cover every source feedback ID exactly once")
    result = feedback[["feedback_id", "created_at", "week_start", "week_index", "store_id", "channel", "rating", "text"]].merge(
        result, on="feedback_id", how="left", validate="one_to_one")
    oof_reconciliation = {}
    historical_rows = result[result.prediction_source.str.startswith("causal_fold_")]
    checks = [
        ("issue_type_id", root / "reports" / "classification" / "issue_type" / "selected_C1" / "selected_oof_temporal.csv", "issue_type_id_pred"),
        ("severity", root / "reports" / "classification" / "optimisation" / "critical_margin_0p10_oof_temporal.csv", "severity_pred_floored_delta_0p10"),
        ("actionable", root / "reports" / "classification" / "actionability" / "selected_oof_predictions.csv", "actionable_pred_constrained"),
    ]
    for target_col, path, reference_col in checks:
        if not path.is_file():
            oof_reconciliation[target_col] = {
                "status": "skipped_reference_report_missing",
                "reference_path": path.relative_to(root).as_posix(),
                "joined_records": 0,
                "exact_matches": 0,
                "mismatches": 0,
            }
            continue
        ref = pd.read_csv(path, dtype={"feedback_id": str})
        if "mode" in ref.columns:
            ref = ref[ref["mode"].eq("temporal")]
        joined = historical_rows[["feedback_id", target_col]].merge(
            ref[["feedback_id", reference_col]], on="feedback_id", how="inner", validate="one_to_one")
        oof_reconciliation[target_col] = {"status": "verified", "reference_path": path.relative_to(root).as_posix(),
            "joined_records": len(joined),
            "exact_matches": int(joined[target_col].astype(str).eq(joined[reference_col].astype(str)).sum()),
            "mismatches": int(joined[target_col].astype(str).ne(joined[reference_col].astype(str)).sum())}
    provenance = {"records": len(result), "cold_start_weeks": list(range(1, cold_end + 1)),
        "cold_start_method": "Official static keyword baseline; no labeled records from the future or current week used.",
        "causal_expanding_folds": fold_summary,
        "labeled_row_oof_reconciliation": oof_reconciliation,
        "post_training_weeks": [future_start, int(calendar.week_index.max())],
        "post_training_model": "Frozen classifiers trained using public labeled records ending before week 14; used only on weeks 14 onward.",
        "post_training_model_rebuild": post_training_model_rebuild,
        "separation": "No predictions were loaded from submission/R5_predictions.csv. This causal history output is separate from full-public submission inference.",
        "runtime_seconds": perf_counter() - started}
    return result, provenance


def build_foundation_reports(root: Path = ROOT, out_dir: Path | None = None,
                             run_causal_predictions: bool = True,
                             as_of_week_start: str | pd.Timestamp | None = None) -> dict:
    """Create causal predictions, as-of aggregates, baselines, and evidence audits."""
    started = perf_counter()
    out = out_dir or root / "reports" / "detection" / "foundation"
    out.mkdir(parents=True, exist_ok=True)
    data_dir = root / "data"
    feedback = load_feedback(data_dir / "feedback.csv")
    calendar = _calendar(pd.read_csv(data_dir / "week_calendar.csv", dtype=str, keep_default_na=False))
    stores = load_stores(data_dir / "store_master.csv")
    taxonomy = pd.read_csv(data_dir / "issue_taxonomy.csv", dtype=str, keep_default_na=False)
    if run_causal_predictions:
        causal, causal_summary = generate_causal_predictions(root)
        causal.to_csv(out / "causal_detector_predictions.csv", index=False)
        stores_resolved = add_causal_locality_inference(feedback, stores)
        stores_resolved["created_at"] = pd.to_datetime(stores_resolved.created_at, errors="raise")
        stores_resolved["week_start"] = week_start_for_dates(stores_resolved.created_at)
        stores_resolved = stores_resolved.merge(calendar[["week_start", "week_index"]],
                                                on="week_start", how="left", validate="many_to_one")
        stores_resolved["official_evidence_store_eligible"] = [
            official_evidence_store_match(row, resolved, stores)[0]
            if pd.notna(resolved) and str(resolved).strip() else False
            for (_, row), resolved in zip(stores_resolved.iterrows(), stores_resolved.store_id_resolved)]
        stores_resolved[["feedback_id", "week_start", "week_index", "store_id", "store_id_inferred",
                         "store_id_resolved", "store_id_provenance", "store_id_candidate_ids",
                         "store_locality_match", "official_evidence_store_eligible"]].loc[
                             lambda x: x.week_start.le(pd.Timestamp(as_of_week_start).normalize())
                             if as_of_week_start is not None else slice(None)].to_csv(
                             out / "feedback_store_resolution.csv", index=False)
        predictions = causal[["feedback_id", "issue_type_id", "severity", "actionable"]]
        (out / "causal_prediction_summary.json").write_text(json.dumps(causal_summary, indent=2, default=str), encoding="utf-8")
    else:
        predictions = pd.read_csv(out / "causal_detector_predictions.csv", dtype=str, keep_default_na=False)
        causal_summary = json.loads((out / "causal_prediction_summary.json").read_text(encoding="utf-8"))
    weekly, quality = aggregate_weekly_as_of(feedback, predictions, calendar, stores, taxonomy,
                                             as_of_week_start=as_of_week_start)
    weekly = add_historical_baselines(weekly, window_weeks=8, as_of_week_start=as_of_week_start)
    regional, chain = region_and_chain_history(weekly, window_weeks=8, taxonomy=taxonomy,
                                               as_of_week_start=as_of_week_start)
    weekly.to_csv(out / "weekly_store_issue_aggregation.csv", index=False)
    regional.to_csv(out / "regional_issue_history.csv", index=False)
    chain.to_csv(out / "chain_issue_history.csv", index=False)
    quality.update({"calendar_weeks": len(calendar), "store_master_rows": len(stores),
                    "taxonomy_categories": len(taxonomy), "causal_prediction_records": len(predictions),
                    "aggregate_runtime_seconds": quality["runtime_seconds"]})
    (out / "data_quality_audit.json").write_text(json.dumps(quality, indent=2, default=str), encoding="utf-8")
    rejected, evidence_details = audit_baseline_flag_evidence(root, as_of_week_start)
    rejected.to_csv(out / "baseline_flag_evidence_audit.csv", index=False)
    evidence_details.to_csv(out / "baseline_flag_evidence_id_audit.csv", index=False)
    reason_counts = evidence_details.evaluator_reason.value_counts().to_dict() if len(evidence_details) else {}
    rejected_rows = rejected[rejected.rejected]
    evidence_summary = {"scored_baseline_flags": len(rejected), "rejected_flags": int(rejected.rejected.sum()),
        "accepted_flags": int((~rejected.rejected).sum()), "evidence_id_failure_reasons": reason_counts,
        "rejected_flags_detail": rejected_rows.to_dict("records"),
        "note": "Evidence reason counts are cited-ID-level and use evaluator priority: unknown ID, store mismatch, week mismatch, then prediction issue mismatch. A flag is rejected when fewer than two unique IDs pass all checks."}
    (out / "baseline_flag_evidence_summary.json").write_text(json.dumps(evidence_summary, indent=2, default=str), encoding="utf-8")
    summary = {"scope": "public and official feedback rows; no detector anomaly score or alert thresholds fitted",
        "requested_as_of_week_start": str(pd.Timestamp(as_of_week_start).date()) if as_of_week_start is not None else None,
        "aggregation": quality, "causal_prediction": causal_summary,
        "region_panel_rows": len(regional), "chain_panel_rows": len(chain),
        "baseline_flag_audit": evidence_summary,
        "runtime_seconds": perf_counter() - started}
    (out / "foundation_summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    return summary
