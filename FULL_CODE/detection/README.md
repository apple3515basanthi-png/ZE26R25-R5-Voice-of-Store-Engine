# Detection data foundation

This package contains causal aggregation, statistical scoring, evidence validation, ranking, and the standalone detector CLI. The foundation module builds weekly store/issue panels; `statistical.py` computes lagged anomaly scores; `ranking.py` qualifies and ranks evidence-backed candidates; and `detect.py` writes flags for an as-of week.

## Causal contract

For any as-of week, only feedback dated through that week's Sunday is included. Filtering happens before prediction joins, locality resolution, duplicate grouping, aggregation, historical baselines, or evidence selection. Historical baselines are lagged: a week's baseline uses only earlier calendar weeks. Regional and chain panels use the same strictly prior history rule.

For public historical classifier predictions, weeks 1–6 are an explicit cold-start period scored by the organiser's static keyword baseline. Weeks 7–13 use the existing expanding-window training boundaries: train through week 6 to predict weeks 7–8; through week 8 for weeks 9–10; through week 10 for week 11; and through week 11 for weeks 12–13. OOF labels are reconciled against the saved classifier OOF predictions. Weeks after the public label period are predicted with the frozen models trained only on public labels ending before those weeks. The output is produced independently; it is not read from the final submission CSV.

Missing store IDs are resolved conservatively against stores opened by the feedback week's end. Original ID, inferred ID, resolved ID, and provenance remain separate in the resolution audit. Evidence IDs are retained only when they pass the evaluator's exact store/locality test. Unresolved or ambiguous records remain out of store-level panels and are counted in the quality audit.

Raw store feedback volume is retained as a record count. Issue, actionability and severity counts use exact normalized text groups within store/week across predicted categories, so one text group cannot inflate multiple issue types; nonempty repeated texts count once, while empty texts remain separate. Raw per-category counts are also retained for audit. Original classification outputs are never removed or changed. Supporting IDs contain the deterministic representative for each eligible unique text group.

The submitted detector `confidence` value is a bounded heuristic score derived from anomaly strength, rate change, actionability/severity signals, evidence support, and historical reliability. It is **not a calibrated probability**.

## Commands

### Fresh-checkout causal foundation

Place the organiser's CSV files in the project `data/` directory and keep the
three official files in `submission/`. A full foundation build does not need
the organiser's `baseline/` directory. Missing frozen post-training model
artifacts are rebuilt offline through `predict.rebuild_models` from the 3,000
public labels. Missing classification OOF comparison reports are recorded as
skipped reconciliation checks; they are not treated as verified matches.
Generated models and reports remain local/ignored.

```powershell
.venv\Scripts\python.exe FULL_CODE\predict.py --rebuild-models
.venv\Scripts\python.exe FULL_CODE\build_detection_foundation.py
```

The first command creates the final classification output and ignored model
artifacts. The second creates the causal historical predictions, weekly
panels, and evidence audit. It fits the expanding-window historical folds and
uses the frozen final models only for weeks after public labels end.

The standalone official detector can create the complete flags file in one
offline invocation; it reads the required source CSVs from the directory
containing `--feedback`:

```powershell
.venv\Scripts\python.exe FULL_CODE\detect.py --feedback data\feedback.csv --all-weeks --out submission\R5_emerging_flags.csv
```

For the organiser's one-week command interface, use the exact placeholders in
`submission/detector_cmd.txt`.

From the project root, run the complete causal prediction and foundation report build:

```powershell
.venv\Scripts\python.exe FULL_CODE\build_detection_foundation.py
```

Once causal predictions exist, regenerate aggregates and audits without refitting classifiers:

```powershell
.venv\Scripts\python.exe FULL_CODE\build_detection_foundation.py --reuse-causal-predictions
```

Run foundation tests:

```powershell
.venv\Scripts\python.exe -m unittest discover -s FULL_CODE\tests -p test_detection_foundation.py -v
```

All data-derived report files are local and Git-ignored. Do not treat weeks 1–6 cold-start predictions as supervised model outputs, or use the full-public submission predictions as historical backfilled predictions.
