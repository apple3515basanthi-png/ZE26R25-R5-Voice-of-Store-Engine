# Emerging issue alert ranking

Consumes `reports/detection/statistical/beta_binomial_scores.csv`; it does not
retrain classifiers or recompute statistical scores. A candidate first needs
posterior predictive tail probability <= 0.05 and at least two unique issue
texts. That screen is a simple one-sided statistical threshold and minimum
support requirement, not tuned to the public incident.

Two rankings are emitted. Statistical-only sorts by beta-binomial score,
then current unique issue count, then store and category. Operational priority
is a fixed weighted sum: beta strength 0.55, positive relative-rate increase
0.15, actionable share 0.10, high/critical severity share 0.10, eligible
distinct evidence support 0.05, and prior store exposure reliability 0.05.
Weights emphasize the requested primary statistical signal; operational
signals only resolve practical priority. No weight search is performed.

Confidence is a bounded heuristic index, not a calibrated probability. It
weights normalized beta strength 0.45, rate increase 0.15, actionable share
0.10, severity share 0.10, evidence support 0.15, and prior exposure 0.05.
Components are clipped to [0,1]: beta score/8; `log1p(max(relative increase,
0))/log(9)`; actionable count/current issue count; clipped
`(high + 2*critical)/current issue count`; distinct eligible texts/5; and
`log1p(prior exposure)/log1p(500)`. It describes signal and support strength,
not incident likelihood.

Evidence checks independently use the causal prediction map and the final
`submission/R5_predictions.csv` map. Each cited ID must exist, satisfy the
official exact provided-store or missing-store locality rule, be in the
candidate week, and have the corresponding issue category in the chosen
prediction map. Repeated normalized text contributes only once. At least two
distinct eligible IDs/texts are required. The true issue label is never read.

Each ranking keeps at most one row per store/week/category and selects no more
than three alerts per week. Unfilled budget remains unfilled when candidates
fail statistical or evidence qualification. This is a provisional ranking
experiment; it does not write or replace official submission flags.

Run offline from the workspace root:

```powershell
.venv\Scripts\python.exe FULL_CODE\rank_detection_alerts.py
.venv\Scripts\python.exe -m unittest FULL_CODE\tests\test_detection_ranking.py
```
