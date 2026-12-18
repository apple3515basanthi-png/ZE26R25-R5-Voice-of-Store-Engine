# Statistical candidate scores

These scores consume the saved causal Step 7.1 prediction and weekly aggregation artifacts. The classifiers are not trained or reloaded. Scores are not final alert selections; this step does not rank, map confidence, or enforce the weekly flag budget.

## Counting units

The official-style reference uses raw records: current issue count and store volume include duplicate submissions, matching the organizer baseline's count basis. The rate and beta-binomial approaches use distinct normalized nonempty texts within store/week across predicted categories. Their numerator is therefore a subset of their unique-text feedback denominator. Empty messages remain separate in the foundation. The official submission still contains every record.

## Methods

1. **Rolling count z-score reference:** `z = (raw_current_count - mean(prior 8 raw weekly counts)) / max(population_sd(prior 8 counts), 1)`. The reference gate mirrors the baseline's count and history guards for burden reporting; scores are still retained for all rows.
2. **Hierarchical smoothed rate change:** Start the chain rate at Beta(1, 99). Shrink each regional pre-week rate toward the chain with 50 pseudo-feedback records; shrink each store's pre-week rate toward the regional rate with 50 pseudo-records. Shrink the current store rate toward its pre-week store rate with another 50 pseudo-records. The score is `log2(smoothed_current_rate / historical_store_rate)`.
3. **Beta-binomial posterior predictive tail:** Build `a = historical_store_issue + 50 * regional_prior_rate` and `b = historical_store_nonissue + 50 * (1 - regional_prior_rate)`, with the same chain-to-region prior. For `k` issue texts out of `n` unique store feedback texts this week, compute `P[X >= k]` under `BetaBinomial(n, a, b)`; score is `-log10(tail_probability)`.

All regional, chain, and store inputs are lagged by one week and use the preceding eight calendar weeks. Current-week chain or region activity never enters the prior. Consequently, a genuine chain-wide rise can score at many stores against their earlier history.

## Commands

Run scores against the saved foundation artifacts:

```powershell
.venv\Scripts\python.exe FULL_CODE\run_statistical_detection.py
```

Run statistical tests:

```powershell
.venv\Scripts\python.exe -m unittest discover -s FULL_CODE\tests -p test_detection_statistical.py -v
```

Reported score cutoffs are descriptive workload probes only. They are not selected alert thresholds and are not tuned against the public incident example.
