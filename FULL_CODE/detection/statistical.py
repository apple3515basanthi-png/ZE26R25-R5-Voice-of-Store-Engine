"""Lightweight causal statistical scores for store-level issue increases.

Scores are candidate diagnostics only. This module does not rank alerts, map
confidence, or apply a weekly alert budget.
"""
from __future__ import annotations

from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.stats import betabinom


STORE_GROUP = ["store_id", "issue_type_id"]
REGION_GROUP = ["region", "issue_type_id"]
CHAIN_GROUP = ["issue_type_id"]


def _prior_sum(frame: pd.DataFrame, groups: list[str], column: str, window: int) -> pd.Series:
    return frame.groupby(groups, sort=False, dropna=False)[column].transform(
        lambda s: s.shift(1).rolling(window, min_periods=1).sum()).fillna(0.0)


def _prior_mean(frame: pd.DataFrame, groups: list[str], column: str, window: int) -> pd.Series:
    return frame.groupby(groups, sort=False, dropna=False)[column].transform(
        lambda s: s.shift(1).rolling(window, min_periods=1).mean())


def _prior_nonzero_weeks(frame: pd.DataFrame, groups: list[str], column: str, window: int) -> pd.Series:
    binary = frame[column].gt(0).astype(float)
    return binary.groupby([frame[g] for g in groups], sort=False, dropna=False).transform(
        lambda s: s.shift(1).rolling(window, min_periods=1).sum()).fillna(0.0)


def _prepare_prior_context(store_panel: pd.DataFrame, regional_panel: pd.DataFrame,
                           chain_panel: pd.DataFrame, window: int = 8) -> pd.DataFrame:
    required = {"store_id", "region", "issue_type_id", "week_start", "is_actionable_category",
                "total_store_feedback_volume", "unique_store_feedback_volume", "raw_issue_feedback_count",
                "issue_feedback_count", "actionable_issue_count", "high_severity_count",
                "critical_severity_count", "supporting_feedback_ids"}
    missing = required - set(store_panel.columns)
    if missing:
        raise ValueError(f"store aggregation panel missing {sorted(missing)}")
    if window < 1:
        raise ValueError("window must be positive")
    f = store_panel.copy()
    f["week_start"] = pd.to_datetime(f.week_start, errors="raise").dt.normalize()
    f["is_actionable_category"] = pd.to_numeric(f.is_actionable_category, errors="raise").astype(int)
    numeric = ["total_store_feedback_volume", "unique_store_feedback_volume", "raw_issue_feedback_count",
               "issue_feedback_count", "actionable_issue_count", "high_severity_count", "critical_severity_count"]
    for c in numeric:
        f[c] = pd.to_numeric(f[c], errors="raise").astype(float)
    f = f.sort_values(STORE_GROUP + ["week_start"], kind="mergesort").reset_index(drop=True)
    if f.duplicated(STORE_GROUP + ["week_start"]).any():
        raise ValueError("weekly store/issue panel must contain one row per key")
    if (f.issue_feedback_count.gt(f.unique_store_feedback_volume)).any():
        raise ValueError("deduplicated issue counts cannot exceed unique store feedback volume")
    if (f.raw_issue_feedback_count.gt(f.total_store_feedback_volume)).any():
        raise ValueError("raw issue counts cannot exceed raw store feedback volume")

    # Strictly lagged rolling support. Histories include zero weeks and exclude
    # the current row through shift(1).
    for col, out in (("issue_feedback_count", "hist_store_issue"),
                     ("unique_store_feedback_volume", "hist_store_volume"),
                     ("raw_issue_feedback_count", "hist_store_raw_issue"),
                     ("total_store_feedback_volume", "hist_store_raw_volume")):
        f[out] = _prior_sum(f, STORE_GROUP, col, window)
    f["hist_store_nonzero_weeks"] = _prior_nonzero_weeks(f, STORE_GROUP, "issue_feedback_count", window)
    f["hist_store_weeks"] = f.groupby(STORE_GROUP, sort=False).cumcount().clip(upper=window).astype(float)

    def aggregate_prior(source: pd.DataFrame, groups: list[str], prefix: str) -> pd.DataFrame:
        d = source.copy()
        d["week_start"] = pd.to_datetime(d.week_start, errors="raise").dt.normalize()
        d["issue_feedback_count"] = pd.to_numeric(d.issue_feedback_count, errors="raise").astype(float)
        d["unique_store_feedback_volume"] = pd.to_numeric(d.unique_store_feedback_volume, errors="raise").astype(float)
        d = d.sort_values(groups + ["week_start"], kind="mergesort").reset_index(drop=True)
        d[f"hist_{prefix}_issue"] = _prior_sum(d, groups, "issue_feedback_count", window)
        d[f"hist_{prefix}_volume"] = _prior_sum(d, groups, "unique_store_feedback_volume", window)
        d[f"hist_{prefix}_weeks"] = d.groupby(groups, sort=False, dropna=False).cumcount().clip(upper=window).astype(float)
        return d[groups + ["week_start", f"hist_{prefix}_issue", f"hist_{prefix}_volume", f"hist_{prefix}_weeks"]]

    regional = aggregate_prior(regional_panel, REGION_GROUP, "region")
    chain = aggregate_prior(chain_panel, CHAIN_GROUP, "chain")
    f = f.merge(regional, on=REGION_GROUP + ["week_start"], how="left", validate="many_to_one")
    f = f.merge(chain, on=CHAIN_GROUP + ["week_start"], how="left", validate="many_to_one")
    hist_cols = [c for c in f if c.startswith("hist_")]
    f[hist_cols] = f[hist_cols].fillna(0.0)
    return f


def _score_base(frame: pd.DataFrame, method: str) -> pd.DataFrame:
    k = frame.issue_feedback_count.to_numpy(float)
    n = frame.unique_store_feedback_volume.to_numpy(float)
    raw_k = frame.raw_issue_feedback_count.to_numpy(float)
    raw_n = frame.total_store_feedback_volume.to_numpy(float)
    current_rate = np.divide(k, n, out=np.zeros_like(k), where=n > 0)
    result = pd.DataFrame({
        "method": method,
        "week_start": frame.week_start.astype(str).to_numpy(),
        "store_id": frame.store_id.astype(str).to_numpy(),
        "issue_type_id": frame.issue_type_id.astype(str).to_numpy(),
        "current_issue_count": k.astype(int),
        "raw_current_issue_count": raw_k.astype(int),
        "store_feedback_volume": n.astype(int),
        "raw_store_feedback_volume": raw_n.astype(int),
        "historical_store_support_weeks": frame.hist_store_weeks.astype(int).to_numpy(),
        "historical_store_exposure_unique": frame.hist_store_volume.astype(int).to_numpy(),
        "historical_store_nonzero_issue_weeks": frame.hist_store_nonzero_weeks.astype(int).to_numpy(),
        "historical_region_exposure_unique": frame.hist_region_volume.astype(int).to_numpy(),
        "historical_chain_exposure_unique": frame.hist_chain_volume.astype(int).to_numpy(),
        "current_complaint_rate": current_rate,
        "actionable_issue_count": frame.actionable_issue_count.astype(int).to_numpy(),
        "high_severity_count": frame.high_severity_count.astype(int).to_numpy(),
        "critical_severity_count": frame.critical_severity_count.astype(int).to_numpy(),
        "supporting_feedback_ids": frame.supporting_feedback_ids.fillna("").astype(str).to_numpy(),
        "supporting_evidence_count": frame.supporting_feedback_ids.fillna("").map(
            lambda x: sum(bool(part.strip()) for part in x.split(";"))).astype(int).to_numpy(),
        "supporting_evidence_available": frame.supporting_feedback_ids.fillna("").map(
            lambda x: sum(bool(part.strip()) for part in x.split(";")) >= 2).to_numpy(),
        "counting_basis": "unique normalized feedback texts",
    })
    result["relative_increase"] = np.nan
    result["historical_expected_count"] = np.nan
    result["historical_expected_rate"] = np.nan
    result["scored_current_rate"] = np.nan
    result["anomaly_score"] = np.nan
    result["tail_probability"] = np.nan
    result["prior_rate_source"] = ""
    return result


def score_official_style(frame: pd.DataFrame, window: int = 8) -> pd.DataFrame:
    """Reference: raw rolling count z-score, using prior eight raw-count weeks.

    Formula: z=(raw_current - mean(prior raw counts))/max(population_sd, 1).
    This intentionally matches the baseline's raw-record count units.
    """
    out = _score_base(frame, "official_style_rolling_count_z")
    mu = _prior_mean(frame, STORE_GROUP, "raw_issue_feedback_count", window).to_numpy(float)
    sd = frame.groupby(STORE_GROUP, sort=False)["raw_issue_feedback_count"].transform(
        lambda s: s.shift(1).rolling(window, min_periods=1).std(ddof=0)).to_numpy(float)
    raw_volume = _prior_sum(frame, STORE_GROUP, "total_store_feedback_volume", window).to_numpy(float)
    raw_issue = _prior_sum(frame, STORE_GROUP, "raw_issue_feedback_count", window).to_numpy(float)
    current_raw_rate = np.divide(frame.raw_issue_feedback_count.to_numpy(float),
                                 frame.total_store_feedback_volume.to_numpy(float),
                                 out=np.zeros(len(frame), dtype=float),
                                 where=frame.total_store_feedback_volume.to_numpy(float) > 0)
    historical_raw_rate = np.divide(raw_issue, raw_volume, out=np.zeros(len(frame), dtype=float), where=raw_volume > 0)
    score = np.divide(frame.raw_issue_feedback_count.to_numpy(float) - mu, np.maximum(np.nan_to_num(sd, nan=0.0), 1.0),
                      out=np.full(len(frame), np.nan), where=np.isfinite(mu))
    out["counting_basis"] = "raw feedback records / raw feedback volume"
    out["historical_expected_count"] = mu
    out["historical_expected_rate"] = historical_raw_rate
    out["scored_current_rate"] = current_raw_rate
    out["relative_increase"] = np.divide(current_raw_rate, historical_raw_rate,
        out=np.full(len(frame), np.nan), where=historical_raw_rate > 0) - 1.0
    out["anomaly_score"] = score
    out["historical_support_weeks"] = frame.hist_store_weeks.astype(int).to_numpy()
    out["reference_candidate_gate"] = (frame.raw_issue_feedback_count.to_numpy() >= 3) & \
        (frame.hist_store_weeks.to_numpy() >= 4) & (score >= 3)
    return out


def score_smoothed_rate(frame: pd.DataFrame, prior_strength: float = 50.0,
                        chain_alpha: float = 1.0, chain_beta: float = 99.0) -> pd.DataFrame:
    """Hierarchically smoothed complaint-rate change (all rates use unique texts).

    The chain starts with Beta(chain_alpha, chain_beta). Region posterior means
    add 50 chain pseudo-feedback records; store means add 50 regional posterior
    pseudo-records. Current rates are also shrunk toward the store pre-week mean
    by 50 pseudo-records. Score=log2(smoothed current rate / prior store rate).
    """
    out = _score_base(frame, "hierarchical_smoothed_rate_log2_change")
    chain_rate = (frame.hist_chain_issue.to_numpy(float) + chain_alpha) / (
        frame.hist_chain_volume.to_numpy(float) + chain_alpha + chain_beta)
    region_rate = (frame.hist_region_issue.to_numpy(float) + prior_strength * chain_rate) / (
        frame.hist_region_volume.to_numpy(float) + prior_strength)
    store_rate = (frame.hist_store_issue.to_numpy(float) + prior_strength * region_rate) / (
        frame.hist_store_volume.to_numpy(float) + prior_strength)
    n = frame.unique_store_feedback_volume.to_numpy(float)
    k = frame.issue_feedback_count.to_numpy(float)
    current_smoothed = (k + prior_strength * store_rate) / (n + prior_strength)
    relative = current_smoothed / store_rate - 1.0
    out["historical_expected_rate"] = store_rate
    out["historical_expected_count"] = n * store_rate
    out["scored_current_rate"] = current_smoothed
    out["relative_increase"] = relative
    out["anomaly_score"] = np.log2(np.maximum(current_smoothed, np.finfo(float).tiny) /
                                   np.maximum(store_rate, np.finfo(float).tiny))
    out["prior_rate_source"] = np.where(frame.hist_region_volume.gt(0),
        "store_history_shrunk_to_region_then_chain", "store_history_shrunk_to_chain")
    out["historical_support_weeks"] = frame.hist_store_weeks.astype(int).to_numpy()
    out["historical_parent_expected_rate"] = region_rate
    return out


def score_beta_binomial(frame: pd.DataFrame, prior_strength: float = 50.0,
                        chain_alpha: float = 1.0, chain_beta: float = 99.0) -> pd.DataFrame:
    """Beta-binomial posterior predictive upper-tail score for deduplicated counts.

    Given pre-week posterior Beta(a,b), current k of n unique feedback texts
    follows BetaBinomial(n,a,b). Score=-log10(P[X>=k]); no current/future data
    enter a or b. The hierarchical Beta prior is the same as the smoothed-rate
    method, with prior strength fixed at 50 pseudo-records.
    """
    out = _score_base(frame, "hierarchical_beta_binomial_tail")
    chain_rate = (frame.hist_chain_issue.to_numpy(float) + chain_alpha) / (
        frame.hist_chain_volume.to_numpy(float) + chain_alpha + chain_beta)
    region_rate = (frame.hist_region_issue.to_numpy(float) + prior_strength * chain_rate) / (
        frame.hist_region_volume.to_numpy(float) + prior_strength)
    a = frame.hist_store_issue.to_numpy(float) + prior_strength * region_rate
    b = (frame.hist_store_volume.to_numpy(float) - frame.hist_store_issue.to_numpy(float)) + prior_strength * (1.0 - region_rate)
    if np.any(a <= 0) or np.any(b <= 0):
        raise ValueError("Beta-binomial parameters must be positive")
    n = frame.unique_store_feedback_volume.to_numpy(int)
    k = frame.issue_feedback_count.to_numpy(int)
    tail = np.ones(len(frame), dtype=float)
    active = n > 0
    tail[active] = betabinom.sf(k[active] - 1, n[active], a[active], b[active])
    tail = np.clip(tail, np.finfo(float).tiny, 1.0)
    expected_rate = a / (a + b)
    current_rate = np.divide(k, n, out=np.zeros(len(frame), dtype=float), where=n > 0)
    out["historical_expected_rate"] = expected_rate
    out["historical_expected_count"] = n * expected_rate
    out["scored_current_rate"] = current_rate
    out["relative_increase"] = current_rate / expected_rate - 1.0
    out["tail_probability"] = tail
    out["anomaly_score"] = -np.log10(tail)
    out["prior_rate_source"] = np.where(frame.hist_region_volume.gt(0),
        "store_history_shrunk_to_region_then_chain", "store_history_shrunk_to_chain")
    out["historical_support_weeks"] = frame.hist_store_weeks.astype(int).to_numpy()
    out["posterior_alpha"] = a
    out["posterior_beta"] = b
    out["historical_parent_expected_rate"] = region_rate
    return out


def score_all_methods(store_panel: pd.DataFrame, regional_panel: pd.DataFrame,
                      chain_panel: pd.DataFrame, window: int = 8) -> dict[str, pd.DataFrame]:
    """Return score tables by method for operational taxonomy categories only."""
    context = _prepare_prior_context(store_panel, regional_panel, chain_panel, window)
    candidates = context[context.is_actionable_category.eq(1)].copy()
    if candidates.empty:
        raise ValueError("no operational issue categories found")
    return {
        "official_style": score_official_style(candidates, window),
        "smoothed_rate": score_smoothed_rate(candidates),
        "beta_binomial": score_beta_binomial(candidates),
    }


def load_and_score_foundation(root: Path, out_dir: Path) -> tuple[dict[str, pd.DataFrame], dict]:
    """Load saved Step 7.1 CSV artifacts only; save each method as it completes."""
    started = perf_counter()
    source = root / "reports" / "detection" / "foundation"
    out_dir.mkdir(parents=True, exist_ok=True)
    store = pd.read_csv(source / "weekly_store_issue_aggregation.csv", dtype={"store_id":str,"issue_type_id":str})
    region = pd.read_csv(source / "regional_issue_history.csv", dtype={"region":str,"issue_type_id":str})
    chain = pd.read_csv(source / "chain_issue_history.csv", dtype={"issue_type_id":str})
    context = _prepare_prior_context(store, region, chain, window=8)
    operational = context[context.is_actionable_category.eq(1)].copy()
    outputs = {}
    for name, scorer in (("official_style", score_official_style),
                         ("smoothed_rate", score_smoothed_rate),
                         ("beta_binomial", score_beta_binomial)):
        result = scorer(operational, window=8) if name == "official_style" else scorer(operational)
        result.to_csv(out_dir / f"{name}_scores.csv", index=False)
        outputs[name] = result
    return outputs, {"source": str(source), "saved_causal_predictions_reused": True,
                     "saved_weekly_aggregation_reused": True, "classifier_retraining": False,
                     "weeks": int(store.week_start.nunique()), "stores": int(store.store_id.nunique()),
                     "operational_candidates_per_method": int(len(next(iter(outputs.values())))),
                     "runtime_seconds": perf_counter() - started}


def _synthetic_inputs() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, str]]:
    """Synthetic-only scenarios; IDs/dates below are generated fixtures, not detector rules."""
    weeks = pd.date_range("2026-01-05", periods=10, freq="7D")
    rows = []
    scenario_by_store = {}
    specs = {
        "syn_sudden": ("sudden", 1, 100, 20, 200),
        "syn_stable_volume": ("stable_rate_volume_jump", 1, 100, 10, 1000),
        "syn_sparse": ("sparse_small_store", 0, 5, 1, 5),
        "syn_zero_history": ("zero_historical_complaints", 0, 100, 5, 100),
        "syn_duplicate": ("duplicate_inflation", 1, 100, 1, 1),
        "syn_chain_a": ("chain_wide_increase", 1, 100, 8, 100),
        "syn_chain_b": ("chain_wide_increase", 1, 100, 8, 100),
        "syn_chain_c": ("chain_wide_increase", 1, 100, 8, 100),
    }
    for store, (scenario, hist_k, hist_n, cur_k, cur_n) in specs.items():
        scenario_by_store[store] = scenario
        for i, week in enumerate(weeks):
            last = i == len(weeks) - 1
            k = cur_k if last else hist_k
            n = cur_n if last else hist_n
            raw_k = 20 if last and scenario == "duplicate_inflation" else k
            raw_n = 20 if last and scenario == "duplicate_inflation" else n
            # In the duplicate fixture 20 raw records collapse to one unique
            # normalized text, represented by one evidence identifier.
            evidence_n = 1 if last and scenario == "duplicate_inflation" else k
            rows.append({"store_id":store,"region":"synthetic_region","issue_type_id":"IT01",
                "week_start":week,"total_store_feedback_volume":raw_n,
                "unique_store_feedback_volume":n,"raw_issue_feedback_count":raw_k,
                "issue_feedback_count":k,"actionable_issue_count":k,
                "high_severity_count":k,"critical_severity_count":0,
                "unique_normalized_feedback_count":n,"is_actionable_category":1,
                "complaint_rate":k/n if n else 0.0,
                "supporting_feedback_ids":";".join(f"{store}_e{j}" for j in range(evidence_n))})
    store = pd.DataFrame(rows)
    region = store.groupby(["region","issue_type_id","week_start"],as_index=False).agg(
        issue_feedback_count=("issue_feedback_count","sum"),
        unique_store_feedback_volume=("unique_store_feedback_volume","sum"))
    chain = store.groupby(["issue_type_id","week_start"],as_index=False).agg(
        issue_feedback_count=("issue_feedback_count","sum"),
        unique_store_feedback_volume=("unique_store_feedback_volume","sum"))
    return store, region, chain, scenario_by_store


def evaluate_synthetic_scenarios() -> dict:
    """Exercise expected score behavior without using public incident labels."""
    store, region, chain, scenario_by_store = _synthetic_inputs()
    scored = score_all_methods(store, region, chain, window=8)
    final_week = store.week_start.max().strftime("%Y-%m-%d")
    result = {}
    for method, frame in scored.items():
        current = frame[frame.week_start.eq(final_week)].copy()
        current["scenario"] = current.store_id.map(scenario_by_store)
        groups = current.groupby("scenario", sort=True).agg(
            stores=("store_id","size"), mean_score=("anomaly_score","mean"),
            max_score=("anomaly_score","max"), mean_relative_increase=("relative_increase","mean"),
            total_unique_current_issue_count=("current_issue_count","sum"),
            total_raw_current_issue_count=("raw_current_issue_count","sum")).reset_index()
        if method == "beta_binomial":
            tails=current.groupby("scenario").tail_probability.min().rename("min_tail_probability")
            groups=groups.merge(tails,on="scenario",how="left",validate="one_to_one")
        result[method] = groups.to_dict("records")
    return result


def summarize_scores(outputs: dict[str, pd.DataFrame]) -> tuple[dict, pd.DataFrame]:
    """Distribution and illustrative screen burden; no alert policy is selected."""
    summaries = {}
    weekly_rows = []
    for method, frame in outputs.items():
        score = pd.to_numeric(frame.anomaly_score, errors="coerce")
        quantiles = score.quantile([.5,.9,.95,.99]).to_dict()
        if method == "official_style":
            gate = frame.reference_candidate_gate.astype(bool)
            screen = "official-style reference: raw count>=3, >=4 prior weeks, z>=3"
        elif method == "smoothed_rate":
            gate = (frame.relative_increase.ge(1.0) & frame.current_issue_count.ge(3) &
                    frame.supporting_evidence_available)
            screen = "diagnostic only: smoothed rate >=2x prior rate, >=3 unique texts, >=2 eligible evidence IDs"
        else:
            gate = (frame.tail_probability.le(.01) & frame.current_issue_count.ge(3) &
                    frame.supporting_evidence_available)
            screen = "diagnostic only: posterior predictive tail<=0.01, >=3 unique texts, >=2 eligible evidence IDs"
        summaries[method] = {"candidate_rows_scored":int(len(frame)),
            "finite_scores":int(score.notna().sum()),"score_quantiles":{str(k):float(v) for k,v in quantiles.items()},
            "positive_score_rows":int(score.gt(0).sum()),"diagnostic_screen":screen,
            "diagnostic_screen_rows":int(gate.sum()),
            "mean_diagnostic_candidates_per_week":float(gate.groupby(frame.week_start).sum().mean()),
            "median_diagnostic_candidates_per_week":float(gate.groupby(frame.week_start).sum().median()),
            "weeks_with_any_diagnostic_candidate":int(gate.groupby(frame.week_start).sum().gt(0).sum())}
        per_week = frame.assign(_screen=gate.to_numpy()).groupby("week_start",as_index=False).agg(
            scored_store_issue_pairs=("store_id","size"),
            diagnostic_candidate_count=("_screen","sum"),
            score_median=("anomaly_score","median"),score_p95=("anomaly_score",lambda x:x.quantile(.95)))
        per_week.insert(0,"method",method)
        weekly_rows.append(per_week)
    return summaries, pd.concat(weekly_rows,ignore_index=True)


def run_statistical_analysis(root: Path, out_dir: Path) -> dict:
    """Score saved foundation artifacts and persist method results incrementally."""
    started = perf_counter()
    outputs, meta = load_and_score_foundation(root, out_dir)
    summaries, weekly = summarize_scores(outputs)
    weekly.to_csv(out_dir / "weekly_score_behavior.csv",index=False)
    combined = pd.concat(outputs.values(),ignore_index=True)
    combined.to_csv(out_dir / "all_method_candidate_scores.csv",index=False)
    synthetic = evaluate_synthetic_scenarios()
    def clean(value):
        if isinstance(value, dict):
            return {str(k):clean(v) for k,v in value.items()}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, (float,np.floating)) and not np.isfinite(value):
            return None
        if isinstance(value, np.integer):
            return int(value)
        return value
    (out_dir / "synthetic_scenario_results.json").write_text(
        __import__("json").dumps(clean(synthetic),indent=2,allow_nan=False,default=str),encoding="utf-8")
    report = {"scope":"statistical candidate scoring only; no final ranking, confidence mapping or alert budget",
        "methods":summaries,"synthetic_scenarios":synthetic,"run":meta,
        "history_window_weeks":8,"hierarchical_prior":{"chain_beta_prior_alpha":1.0,
            "chain_beta_prior_beta":99.0,"region_pseudo_records_from_chain":50.0,
            "store_pseudo_records_from_region":50.0,"current_rate_pseudo_records":50.0},
        "counting_units":{"official_style":"raw feedback records and raw store record volume",
            "smoothed_rate_and_beta_binomial":"unique normalized nonempty text groups and unique store feedback volume",
            "duplicate_effect":"Raw duplicates remain visible in raw reference counts; statistical rate and beta-binomial methods use foundation's cross-category deduplicated counts."},
        "runtime_seconds_including_synthetic":perf_counter()-started}
    (out_dir / "statistical_summary.json").write_text(
        __import__("json").dumps(clean(report),indent=2,allow_nan=False,default=str),encoding="utf-8")
    return report
