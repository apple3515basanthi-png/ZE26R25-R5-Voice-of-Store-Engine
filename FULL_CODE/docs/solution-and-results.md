# Zeail — solution, architecture and verified results

| Team | Details |
|---|---|
| Team ID | ZE26R25 |
| Members | Basanthi and Keerthi |
| Event | ZENITH '26 |
| Problem | RT-05 — Turning Store Chatter Into Action: The Voice-of-Store Engine |
| Expected archive | `ZE26R25_R5.zip` |

## Problem and solution

Retail feedback arrives through reviews, app comments, staff shift notes and
call-centre transcripts. The project turns those multilingual, noisy messages
into issue, severity and actionability labels, then detects unusual store-level
issue increases and routes them to responsible functions. A Streamlit dashboard
and one-page weekly regional briefs make the results available to operations
teams.

The data is synthetic and supplied for the challenge. The output is a prediction
for every feedback record plus evidence-backed emerging-issue flags. Policy
severity floors and nonactionable-category constraints are applied before
outputs are used for routing.

## Architecture

```mermaid
flowchart TD
    subgraph Input[Organiser data]
      F[feedback.csv]
      L[Public training labels]
      T[Issue taxonomy]
      S[Store master and week calendar]
    end
    F --> V[Schema validation and Unicode/text features]
    L --> CV[Chronological training folds]
    V --> IC[Word + character + context issue classifier]
    CV --> IC
    IC --> SC[Severity classifier]
    T --> SC
    SC --> SF[Official severity floors]
    IC --> AC[Actionability classifier]
    T --> AC
    AC --> AN[Nonactionable-category constraint]
    SF --> P[R5_predictions.csv]
    AN --> P
    F --> ASOF[As-of cutoff and causal weekly aggregation]
    IC --> ASOF
    SC --> ASOF
    AC --> ASOF
    S --> ASOF
    ASOF --> BB[Hierarchical beta-binomial scoring]
    BB --> ER[Evidence eligibility and operational ranking]
    ER --> E[R5_emerging_flags.csv]
    P --> ROUTE[Policy routing and regional briefs]
    E --> ROUTE
    ROUTE --> UI[Offline six-page Streamlit dashboard]
```

The causal path filters feedback to the requested week before prediction joins,
locality resolution, duplicate grouping, aggregation, historical baselines and
evidence selection. Each historical training fold uses labels from earlier
weeks. The standalone detector reads its required CSVs from the directory
containing `--feedback`; it does not require `reports/` or saved model files.

### Key engineering choices

- Word 1–2 gram and character 3–5 gram TF-IDF preserve multilingual and
  misspelled text patterns. Context features include channel, rating
  missingness, text length, token count and shorthand indicators.
- Linear SVM classifiers share fold-local feature pipelines. The issue model
  uses class balancing with C=1.0; severity uses the selected text/context
  Linear SVM with a +0.10 critical decision-margin adjustment and official
  taxonomy floors; actionability uses the selected text/context Linear SVM and
  the official nonactionable-category constraint.
- Duplicate text is grouped for statistical aggregation and validation, while
  every original feedback row remains in the classification submission.
- Store-specific historical rates are smoothed with strictly prior regional
  and chain information. The selected hierarchical beta-binomial score is
  accompanied by operational priority signals.
- Evidence must satisfy the official store/locality, same-week and predicted
  issue checks, with at least two distinct eligible feedback IDs. The
  three-flags-per-week cap is applied deterministically.

## Technology and repository layout

**Runtime:** Python 3.14.2. The pinned direct requirements are in
[`../requirements.txt`](../requirements.txt).

```text
FULL_CODE/
  preprocessing/      data validation, text normalization, locality and features
  validation/         temporal folds and evaluation metrics
  detection/          causal aggregation, statistical scores, ranking and policy evidence
  policy/             owner routing and escalation recommendations
  briefs/             regional aggregation and HTML brief rendering
  dashboard/          data loading, filters, six dashboard pages and theme helpers
  evaluation/         consolidator, provenance-labelled public metrics snapshot
  tests/              preprocessing, model, detector, dashboard and integration tests
  issue_classifier.py severity_classifier.py actionability_classifier.py
  predict.py          full-public experimental prediction workflow
  create_causal_submission.py  causal official prediction generator
  detect.py           official one-week/all-weeks detector CLI
  app.py              Streamlit entry point
  docs/               team documentation
  .streamlit/         project-local dashboard theme
```

The detector and causal submission use Python, Pandas, NumPy, Scikit-learn and
SciPy. The dashboard uses Streamlit, Jinja2 and Altair. Joblib is used by the
separate full-public model-artifact workflow. MiniLM, PyTorch and Transformers
are not installed or used.

## Data placement and setup

Copy the organiser CSVs into `<project root>/data/`:

| File | Role |
|---|---|
| `feedback.csv` | All 39,769 records |
| `feedback_labels_train.csv` | 3,000 public training labels |
| `emerging_incidents_train.csv` | Public worked incident for local evaluation |
| `issue_taxonomy.csv` | 33 categories, policy floors and owners |
| `store_master.csv` | Store and locality metadata |
| `week_calendar.csv` | Week boundaries and labelled-period metadata |

Create the environment and install the exact direct package pins:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r FULL_CODE\requirements.txt
```

The causal submission generator reads only those organiser inputs. It does not
depend on ignored model artifacts, reports or temporary prediction files.

## Reproduction commands

Generate the classification submission:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\create_causal_submission.py --output submission\R5_predictions.csv
```

The required organiser detector interface, verbatim from
[`submission/detector_cmd.txt`](../../submission/detector_cmd.txt), is:

```text
python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}
```

Generate the full flags file locally:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\detect.py --feedback data\feedback.csv --all-weeks --out submission\R5_emerging_flags.csv
```

Regenerate routing outputs and the 130 regional briefs from the current
submission:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\validate_policy.py
.\.venv\Scripts\python.exe FULL_CODE\generate_briefs.py --all
```

Launch the dashboard from `FULL_CODE/` so Streamlit reads its project-local
theme configuration:

```powershell
Push-Location FULL_CODE
..\.venv\Scripts\python.exe -m streamlit run app.py
Pop-Location
```

The six pages are Executive Overview, Emerging Issues, Feedback Explorer,
Owner Routing, Regional Weekly Briefs and Model Performance. If generated
reports are absent in a fresh checkout, run the routing and brief commands
above; the dashboard's public evaluation snapshot does not require those
reports.

Run all tests:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s FULL_CODE\tests
```

The latest focused regression command was:

```powershell
.\.venv\Scripts\python.exe -m unittest FULL_CODE.tests.test_causal_submission FULL_CODE.tests.test_evaluation_consolidation FULL_CODE.tests.test_detection_foundation FULL_CODE.tests.test_detect_cli FULL_CODE.tests.test_dashboard_full
```

## Evaluation methodology and verified results

The official classification metric is
`0.5 × issue-type macro-F1 + 0.25 × severity weighted-F1 + 0.25 × actionable positive-class F1`.
The primary score is `0.6 × classification + 0.4 × lead score`. Lead score
uses each incident's clipped lead weeks in `[-2, +4]`, maps it to
`(lead_weeks + 2) / 6`, averages the incidents, then applies
`min(1, 3 / average flags per scored week)`. The public evaluation below uses
the one worked incident, EX-1; it is not hidden-test evaluation.

| Result | Value | Scope and interpretation |
|---|---:|---|
| Temporal OOF classification | **0.905217** | Expanding-window weeks 7–13; 1,686 rows |
| Temporal OOF issue macro-F1 | 0.891795 | Same OOF records |
| Temporal OOF severity weighted-F1 | 0.914957 | Same OOF records, floors applied |
| Temporal OOF actionable F1 | 0.922321 | Same OOF records, category constraint applied |
| Temporal OOF actionable precision | **0.913340** | 938 correct actionable alerts / 1,027 predicted actionable |
| Official causal public classification | **0.766430** | `evaluate.py` on 3,000 public labels with causal predictions |
| Official causal public lead score | **0.666667** | EX-1 first valid flag was 2026-05-04, two weeks before naive detection |
| Official causal public primary | **0.726525** | Public evaluation only; not hidden-test performance |
| Flags and evidence | **78; 78 pass** | 26 weeks, 3 per week; all evidence sets checked |
| Public scored-period evidence | **39 valid, 0 rejected** | Public evaluator weeks 1–13 |
| Causal prediction rebuild | **73.5 sec** | Isolated workspace with only code and organiser data |
| All-weeks detector | **157.6 sec** | Full 39,769-row local run; under 600 seconds |
| Regional briefs | **130** | Five regions over 26 weeks |

The saved [`evaluation_snapshot.json`](../evaluation/evaluation_snapshot.json)
records sources, metric definitions, submission hashes and scopes. Dashboard
metrics from that file are saved references, not freshly computed results.

### Historical and unknown scopes

- **Historical full-public in-sample experiment:** classification 0.999930
  and primary 0.866625. Those predictions were fitted using the same 3,000
  public records being scored, so the result is not an unseen-data estimate
  and is not the current submission result. The retrospective zero-rejection
  flag candidate used later public labels for early evidence and did not match
  the detector CLI. The superseded submitted prediction/flag pair had seven
  rejected flags; both files are backed up outside the submission package.
- **Temporal OOF limitation:** the fourth expanding-window fold was inspected
  during model confirmation. The 0.905217 result is an engineering validation
  estimate, not a pristine holdout.
- **Cold start:** weeks 1–6 have no earlier public labels for supervised
  training, so the causal path uses a local keyword fallback modeled on the
  organiser baseline. This is weaker than a trained classifier and is
  disclosed in the prediction-source audit.
- **Public incident limitation:** local lead evaluation covers only EX-1.
  One worked incident cannot establish generalization to the three hidden
  incidents.
- **Alert budget:** all 26 weeks use all three allowed alert slots. This leaves
  no spare weekly budget and means lower-ranked candidates are omitted.
- **Store resolution:** 10,999 records have missing original store IDs;
  exact-locality matching resolves 3,650 and leaves 7,349 unresolved. These
  unresolved records are not assigned to a guessed store.
- **Confidence:** each flag's 0–1 confidence is a heuristic support score, not
  a calibrated probability.
- **Hidden test:** hidden labels and incidents are not available locally;
  hidden-test performance is unknown.

## AI usage, originality and third-party licenses

ChatGPT, Codex and Google Antigravity assisted with code, analysis, test and
documentation work. The team should review and understand the implementation
and confirm this declaration matches the actual contribution. Project-specific
work was built for this RT-05 task using the synthetic organiser data and
official specifications. The cold-start rules follow the organiser baseline
approach. No hidden labels, real customer data, external pretrained model or
online inference API were used. Third-party libraries and the organiser's
materials remain attributed to their respective authors.

Pinned direct dependencies and installed metadata:

| Package | Version | Declared license metadata |
|---|---:|---|
| pandas | 3.1.2 | BSD-3-Clause |
| NumPy | 2.5.5 | BSD-3-Clause, 0BSD, MIT, Zlib and CC0-1.0 components |
| scikit-learn | 1.10.0 | BSD-3-Clause |
| SciPy | 1.18.1 | BSD-family; wheel also carries third-party notices |
| joblib | 1.6.0 | BSD-3-Clause |
| Streamlit | 1.68.0 | Apache-2.0 |
| Jinja2 | 3.1.6 | BSD classifier metadata |
| Altair | 6.4.0 | BSD-3-Clause |

This is a direct-dependency inventory, not a complete legal review. The SciPy
wheel metadata includes notices for OpenBLAS (BSD-3-Clause), LAPACK
(BSD-3-Clause-Open-MPI), and the GCC runtime (GPL-3.0-or-later with
GCC-exception-3.1). The applicability and redistribution notice requirements
for bundled components, and all resolved transitive dependency licenses, need
review before adding a project `LICENSE` or making a licensing declaration.
Jinja2 exposes BSD classifier metadata rather than an SPDX expression in the
installed metadata. Requirements pin direct packages but do not lock every
transitive dependency.

## Final archive

The required archive name is **`ZE26R25_R5.zip`**. The root must contain only
the team `README.md`, `.gitignore`, `FULL_CODE/`, `submission/`, and an optional
reviewed `LICENSE`. Do not archive the entire development workspace. See
[`package-layout.md`](package-layout.md).
