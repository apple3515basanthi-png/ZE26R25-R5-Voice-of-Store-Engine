# ZEAIL — ZENITH RT-05 Voice-of-Store Engine

| Team | Details |
|---|---|
| Team name / ID | Zeail / ZE26R25 |
| Members | Basanthi and Keerthi |
| Event | ZENITH '26 |
| Problem | RT-05 — Turning Store Chatter Into Action: The Voice-of-Store Engine |
| Expected archive | `ZE26R25_R5.zip` |

## Problem and solution

Saffron Retail receives multilingual customer reviews, app comments, staff
shift notes and call-centre tickets. This project classifies each record into
one of 33 issue categories, predicts severity and actionability, detects
causal store-level issue increases, routes issues to owners, and presents
weekly regional briefs in an offline Streamlit dashboard.

The classifier uses word and character TF-IDF with contextual features. The
detector builds prior-only weekly statistics, scores anomalies with a
hierarchical beta-binomial model, and selects evidence that meets the official
store, week and issue checks. Policy severity floors and nonactionable-category
constraints are applied before routing.

```mermaid
flowchart LR
    CSV[Organiser CSVs] --> PRE[Validation and text/context features]
    PRE --> IC[Issue classifier]
    IC --> SC[Severity classifier and policy floors]
    IC --> AC[Actionability classifier and constraints]
    SC --> PRED[R5_predictions.csv]
    AC --> PRED
    CSV --> CAUSAL[As-of causal weekly aggregation]
    IC --> CAUSAL
    CAUSAL --> STAT[Beta-binomial anomaly scoring]
    STAT --> RANK[Evidence validation and weekly ranking]
    RANK --> FLAGS[R5_emerging_flags.csv]
    PRED --> ROUTE[Owner routing and regional briefs]
    FLAGS --> ROUTE
    ROUTE --> APP[Six-page offline dashboard]
```

## Verified results and scope

| Measure | Verified result | Scope |
|---|---:|---|
| Predictions | 39,769 unique rows | Full feedback stream |
| Emerging flags | 78; all 78 evidence sets pass; 3/week | All 26 weeks |
| Public scored flags | 39 valid, 0 rejected | Weeks 1–13, official evaluator |
| Classification | 0.905217 | Expanding-window temporal OOF, 1,686 rows, weeks 7–13 |
| Actionable precision | 0.913340 | Same temporal OOF scope |
| Causal public classification | 0.766430 | Official evaluator, 3,000 public labels |
| Causal public lead / primary | 0.666667 / 0.726525 | Official evaluator, public incident EX-1 |
| EX-1 lead time | 2 weeks | One public worked incident |
| Causal prediction rebuild | 73.5 seconds | Isolated workspace, organiser CSVs only |
| Detector runtime | 157.6 seconds | All-weeks run, below 600 seconds |
| Regional briefs | 130 | 5 regions × 26 weeks |

These public results do not estimate hidden-test performance. The earlier
0.999930 classification / 0.866625 primary result was a historical full-public
in-sample experiment and is not the current submission score. The temporal OOF
score is an expanding-window estimate; its fourth fold was previously
inspected. Full definitions and limitations are in
[the solution and results guide](FULL_CODE/docs/solution-and-results.md) and
[the causal workflow guide](FULL_CODE/docs/causal-submission-and-evaluation.md).

## Setup and organiser data

Use Python 3.14.2 and place the organiser CSV files inside
`<project root>/data/`:

- `feedback.csv`
- `feedback_labels_train.csv`
- `emerging_incidents_train.csv`
- `issue_taxonomy.csv`
- `store_master.csv`
- `week_calendar.csv`

The archive excludes organiser data and model binaries. The API needs three
ignored model files under `models/`. Rebuild them offline from the public
3,000-row label set after placing the organiser files. This uses the frozen
configurations and does not generate or overwrite a submission file:

```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'FULL_CODE'); from predict import rebuild_models; print(rebuild_models(only_missing=False))"
```

Create the environment and install the pinned runtime dependencies:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r FULL_CODE\requirements.txt
```

No pretrained language model, external identity provider or network service is
used at inference time. The causal classification generator can rebuild its
fold-local models from public labels. The API loads the three local model
artifacts described above and reports not-ready when they are absent.

## Generate submissions

Generate the classification file from organiser data:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\create_causal_submission.py --output submission\R5_predictions.csv
```

The organiser's required one-week detector command is kept verbatim in
`submission/detector_cmd.txt`:

```text
python FULL_CODE/detect.py --feedback {feedback} --as-of {asof} --out {out}
```

For a local all-weeks reproduction:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\detect.py --feedback data\feedback.csv --all-weeks --out submission\R5_emerging_flags.csv
```

Detector confidence is a bounded heuristic support score, not a calibrated
probability. See the causal workflow guide for the separately documented
full-public in-sample experimental workflow and its limitations.

## Policy, briefs and dashboard

Rebuild owner-routing outputs and the 130 regional briefs from the current
submission:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\validate_policy.py
.\.venv\Scripts\python.exe FULL_CODE\generate_briefs.py --all
```

The dashboard pages are Executive Overview, Emerging Issues, Feedback
Explorer, Owner Routing, Regional Weekly Briefs, and Model Performance. Its
theme configuration is in `FULL_CODE/.streamlit/`; run from that directory:

```powershell
Push-Location FULL_CODE
..\.venv\Scripts\python.exe -m streamlit run app.py
Pop-Location
```

## FastAPI and Next.js frontend

Create a local administrator interactively. The password is prompted and is
not supplied on the command line:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\api\user_admin.py create-user --name "Local Administrator" --email "admin@example.local" --role administrator
```

Start the loopback-only backend in one PowerShell window from the project root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --app-dir FULL_CODE --host 127.0.0.1 --port 8000
```

In a second window, install from the committed pnpm lockfile and launch the
frontend from `FULL_CODE\frontend`:

```powershell
Set-Location FULL_CODE\frontend
Copy-Item .env.example .env.local
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

The example environment selects the live API at `http://localhost:8000`.
Open `http://localhost:3000` and use `localhost` consistently for both apps so
the SameSite session cookie is sent. The API requires login and CSRF protection
for writes. Production frontend commands are `corepack pnpm build` and
`corepack pnpm start` from that directory.

Manual browser verification confirmed that the dashboard loads live backend
data and new feedback is classified by the live model. CSV upload and feedback
survival across an application restart were not part of that browser check.
The six-page Streamlit dashboard remains available as an offline fallback.

## Evaluation and tests

The public evaluator is organiser-provided and excluded from this archive. If
the organiser has supplied `evaluate.py` separately at the project root, the
validated public evaluation command is:

```powershell
.\.venv\Scripts\python.exe evaluate.py --submission submission\R5_predictions.csv --flags submission\R5_emerging_flags.csv --truth data\feedback_labels_train.csv --incidents data\emerging_incidents_train.csv --feedback data\feedback.csv --stores data\store_master.csv --out reports\evaluation\causal_submission_official_score.json
```

Run the complete test suite with:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s FULL_CODE\tests
```

Frontend checks, from `FULL_CODE\frontend`:

```powershell
corepack pnpm exec tsc --noEmit
corepack pnpm build
```

Recorded test runs are separate: the Step 12.2 full-suite run passed 90 tests;
the latest focused regression run passed 26 tests, and the five dashboard
tests were rerun after moving the theme configuration. The focused and
dashboard counts overlap and must not be added together as unique tests.

## AI and originality disclosure

ChatGPT, Codex and Google Antigravity assisted with implementation, analysis,
testing and documentation. The project-specific pipeline was developed for
RT-05 using the organiser's synthetic dataset, taxonomy and evaluator rules.
Its cold-start keyword fallback follows the organiser baseline approach; the
classifiers, causal aggregation, evidence checks, routing and dashboard are
implemented in `FULL_CODE/`. No hidden labels, real customer data, external
pretrained model or online inference service were used. Basanthi and Keerthi
should confirm this disclosure accurately represents their contributions and
review the final submission before upload.

## Archive layout

The expected archive name is `ZE26R25_R5.zip`. Its root allowlist and excluded
development files are documented in
[the package layout guide](FULL_CODE/docs/package-layout.md). Do not zip the
entire development workspace.

The package root contains only `README.md`, `.gitignore`, `FULL_CODE/` and
`submission/`. Frontend source is in `FULL_CODE/frontend/`. Exclude dependency
installations, `.next`, `.venv`, datasets, model binaries, reports, credentials,
local databases, backups, transfer ZIPs, `baseline/`, `sample_submission/` and
the organiser evaluator.

## Known limitations

- Hidden-test performance is unknown. The temporal OOF score is an
  expanding-window estimate, and the fourth fold was previously inspected.
- Detector cold start uses a conservative fallback until labelled history is
  available. Only one public incident is available for public incident
  scoring.
- The detector reaches the three-alert weekly limit in the evaluated period;
  generalisation under other incident patterns remains uncertain.
- Some feedback has missing or unresolved store assignments and cannot support
  store-level evidence. Confidence values are heuristic scores, not calibrated
  probabilities.
- The public lead score is based on one worked incident and is not a general
  detection guarantee.
