# Causal submission and evaluation scopes

For the team, architecture, dependency inventory, verified results and
limitations, see [solution-and-results.md](solution-and-results.md). The
required package filename and root allowlist are in
[package-layout.md](package-layout.md).

## Causal prediction generation

From the project root, generate the official classification CSV directly from
the organiser data:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\create_causal_submission.py --output submission\R5_predictions.csv
```

The generator reads only `data/feedback.csv`, `data/feedback_labels_train.csv`,
`data/week_calendar.csv`, `data/issue_taxonomy.csv`, and `data/store_master.csv`.
It does not read `reports/`, saved predictions, the submission flags, or model
artifacts. It uses the frozen model settings through the existing causal fold
predictor: keyword cold-start for weeks 1–6, expanding-window predictions for
weeks 7–13, and predictions from public-label-trained models for later weeks.
Training labels always precede the rows being predicted. The complete output
must pass schema, ID coverage, category, severity floor and actionability checks
before it is written.

The official detector command remains:

```text
python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}
```

It reads all required data from the directory containing `{feedback}`, uses
only records through the requested week's Sunday, and applies the same causal
prediction routine. The bounded all-weeks verification command is:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\detect.py --feedback data\feedback.csv --all-weeks --out submission\R5_emerging_flags.csv
```

After generating submission predictions and flags, rebuild owner-routing
recommendations and the dashboard's regional briefs from the current
submission:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\validate_policy.py
.\.venv\Scripts\python.exe FULL_CODE\generate_briefs.py --all
```

## Full-public experimental prediction workflow

`FULL_CODE/predict.py` remains available for the original full-public experiment.
It fits the frozen configurations on all 3,000 public labels and predicts every
feedback row. Those predictions include the public training rows used to fit
the models, so evaluation on weeks 1–13 is in-sample and is not the final
submission benchmark. Example output paths keep the experiment separate:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\predict.py --input data\feedback.csv --output reports\classification\full_public_experiment\R5_predictions.csv --diagnostics reports\classification\full_public_experiment\diagnostics.csv
```

## Evaluation scopes

`FULL_CODE/evaluation/evaluation_snapshot.json` is a provenance-labelled,
versioned record of validated public results. It distinguishes expanding-window
temporal OOF classification, the historical full-public in-sample experiment,
the official evaluator result for the causal submission, the single public
worked-incident result, and the still-unknown hidden-test result. Snapshot
metrics are saved references, not metrics freshly computed by the dashboard.
When detailed generated reports are absent, the dashboard and report
consolidator use this snapshot as a clearly labelled fallback.

## Dashboard launch and theme

The supported Streamlit project configuration is in `FULL_CODE/.streamlit/`.
Start the application from `FULL_CODE/` so Streamlit discovers that
project-local configuration:

```powershell
Push-Location FULL_CODE
..\.venv\Scripts\python.exe -m streamlit run app.py
Pop-Location
```

## Test command

```powershell
.\.venv\Scripts\python.exe -m unittest FULL_CODE.tests.test_causal_submission FULL_CODE.tests.test_dashboard_full FULL_CODE.tests.test_detection_foundation
```
