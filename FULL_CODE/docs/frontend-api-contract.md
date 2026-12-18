# Frontend API Contract — ZENITH RT-05

**Contract status:** Steps 15.2–15.7. Health, authentication, regional store selection, feedback preview and persistence, CSV upload, and historical-plus-live dashboard APIs are implemented. Live feedback is app-owned and marked `live_unscored`; it never modifies organiser data, official submissions, historical alert flags, regional briefs, or evaluation metrics. See [the generated OpenAPI schema](openapi.json) for the complete typed contract.

## Base URL and local development

- Base URL: `http://localhost:8000` (use the same hostname as the frontend so local cookie sessions remain same-site)
- Frontend origin allowed by default: `http://localhost:3000`
- Start from the repository root after dependencies are installed:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api.main:app --app-dir FULL_CODE --host 127.0.0.1 --port 8000 --reload
```

`--reload` is for local development only. The default model artifacts live under the ignored root `models/` directory. The API checks the selected issue, severity-margin, and actionability artifacts plus `data/issue_taxonomy.csv` and `data/store_master.csv`. It calls `PredictionEngine.load(..., rebuild_missing=False)`: startup never retrains models. Missing or unloadable artifacts leave liveness up and make readiness return HTTP 503. All application endpoints except health require login. Bind only to `127.0.0.1` for this local prototype.

## Implemented endpoints

### `GET /health/live`

Liveness only. It does not require model files.

```json
{
  "status": "alive",
  "service": "zenith-rt05-api"
}
```

### `GET /health/ready`

HTTP 200 only after required files are checked and the prediction engine loads.

```json
{
  "status": "ready",
  "model_engine": "loaded",
  "auto_rebuild_enabled": false
}
```

When unavailable, the response uses the standard error envelope and HTTP 503. Example:

```json
{
  "error": {
    "code": "engine_not_ready",
    "message": "Required model/data files missing: issue_type_classifier.joblib",
    "details": null,
    "request_id": "server-request-id"
  }
}
```

## Implemented local authentication

Authentication is offline and uses Argon2id password hashes and SQLite server-side sessions. There is no public registration route or external identity provider. Supported roles are `administrator` (all regions) and `regional_manager` (one exact store-master region). Session tokens are random and only their SHA-256 hashes are stored. Sessions expire after eight hours by default; the absolute maximum is configurable up to 24 hours. Login failures are rate-limited per normalized email/IP bucket (five failures in 15 minutes by default, followed by a 15-minute lockout).

The app database defaults to ignored `app_data/zenith_live.sqlite3`; `ZENITH_APP_DATA_DIR` changes that location. Create accounts from an interactive local shell (password is prompted twice and is never passed on the command line):

```powershell
.\.venv\Scripts\python.exe FULL_CODE\api\user_admin.py create-user --name "Local Administrator" --email "admin@example.local" --role administrator
.\.venv\Scripts\python.exe FULL_CODE\api\user_admin.py create-user --name "East Manager" --email "manager@example.local" --role regional_manager --region "East"
```

Regional manager regions are validated against `data/store_master.csv`. For a nondefault private database directory, set `ZENITH_APP_DATA_DIR` before running the command and API.

### `POST /v1/auth/login` — implemented

Request:

```json
{"username": "operator@example.local", "password": "user-entered-secret"}
```

Send `Origin: http://localhost:3000`. Successful login sets an `HttpOnly`, `SameSite=Lax` session cookie and a readable CSRF cookie. The session cookie is `Secure` when configured for HTTPS. No session bearer token is returned in JSON. `csrf_token` in the response body is needed for future state-changing requests.

```json
{
  "user": {"user_id":"user-uuid","name":"Regional Manager","email":"operator@example.local","role":"regional_manager","assigned_region":"East"},
  "authenticated": true,
  "session_expires_at": "2026-12-18T16:00:00Z",
  "csrf_token": "random-session-bound-csrf-token"
}
```

Bad credentials (unknown, disabled, or wrong password) receive the same `401` error body. Repeated failures receive a generic `429` response. Login requires an allowed Origin; this protects against login CSRF.

### `POST /v1/auth/logout` — implemented

Requires an authenticated session, allowed Origin, and the CSRF header. It revokes the server-side session and clears both cookies.

```json
{"logged_out": true}
```

### `GET /v1/auth/me` — implemented

Requires the session cookie and returns the authenticated name, email, role, assigned region, and the current CSRF token (if still present and valid).

```json
{"user_id":"user-uuid","name":"Regional Manager","email":"operator@example.local","role":"regional_manager","assigned_region":"East","authenticated":true,"csrf_token":"random-session-bound-csrf-token"}
```

### Next.js browser requests

Use `credentials: "include"` for every API request. After login, keep `csrf_token` in memory and send it as `X-CSRF-Token` on POST requests; browsers send the allowed `Origin` automatically. After a page reload, call `/v1/auth/me` to recover the CSRF token from the same-site CSRF cookie. The session cookie is `HttpOnly` and must never be copied into JavaScript storage. A `401` means the session is missing, expired, revoked, or the account was disabled; clear client auth state and present the login screen. A `403` means the origin/CSRF check failed or the user lacks region access. Logout uses the same credentialed request plus CSRF header.

The server defaults to `127.0.0.1`; loopback restrictions remain enabled. For HTTPS deployment, configure an HTTPS frontend origin and set `ZENITH_SESSION_COOKIE_SECURE=true`. `ZENITH_SESSION_COOKIE_SAMESITE` accepts `lax`, `strict`, or `none`; `none` requires Secure. Never bind this prototype publicly before review of deployment hardening.

The client must not assume CORS is the CSRF defense: state-changing routes independently require an allowed Origin and a session-bound CSRF token. Future state-changing router endpoints should use `get_current_principal` and `require_csrf` from `FULL_CODE/api/auth.py`; use `require_region_access` for regional resources.

## Implemented store selection and planned dashboard contracts

Store selection is implemented at `GET /v1/stores` as documented above. The remaining dashboard routes in this section are schema proposals and are not live yet; when added, they must depend on `get_current_principal` and enforce the same role/region boundary.

All dashboard endpoints accept optional common filters where relevant:

- `region`: exact region label or `Unresolved / Chain-Wide`
- `week_start`: Monday date as `YYYY-MM-DD`
- `store_id`: store ID
- `severity`: `low`, `medium`, `high`, or `critical`

`GET /v1/stores` is implemented and returns `StoreListResponse` using store master records (store ID, name, city, state, region, and format). Administrators see all stores; regional managers see only their assigned region. An out-of-scope `region` filter returns 403.

```json
{"items":[{"store_id":"ST-001","store_name":"…","city":"…","state":"…","region":"East","format":"…"}],"total":1}
```

`GET /v1/overview` returns `OverviewResponse`, with counts for total feedback, operational issues, actionable feedback, high/critical feedback, emerging alerts, affected stores and unresolved feedback, plus explicit evaluation scope. Metrics are optional and retain provenance; no metrics are recomputed or invented by this contract.

Example:

The zeros and null below illustrate the schema only; they are not current dashboard values.

```json
{
  "filters": {"region": "All Regions", "week_start": "All Weeks", "store_id": "All Stores", "severity": "All Severities"},
  "total_feedback": 0,
  "operational_issues": 0,
  "actionable_feedback": 0,
  "high_critical_feedback": 0,
  "emerging_alerts": 0,
  "affected_stores": 0,
  "unresolved_feedback": 0,
  "evaluation_scope": "official_public_causal_submission",
  "evaluation_metrics": null
}
```

`GET /v1/emerging-issues` returns `list[EmergingIssueResponse]`. Alert fields include Monday `as_of_week_start`, store ID, one of the 33 taxonomy issue IDs (`IT01`–`IT30`, `NI01`–`NI03`), confidence from 0 to 1 (a heuristic score, not a probability), evidence IDs, complaint count/rate, severity, and actionable count. Evidence must remain validated against the published prediction set.

```json
[{"as_of_week_start":"YYYY-MM-DD","store_id":"ST-001","issue_type_id":"IT10","confidence":0.0,"evidence_feedback_ids":["…","…"],"current_issue_count":2,"current_complaint_rate":0.0,"effective_severity":"high","actionable_count":2}]
```

`GET /v1/owner-routing` returns `list[OwnerRoutingResponse]`, including taxonomy owner, store-routing status, escalation level/rank, task-created status, action and response target.

```json
[{"feedback_id":"server-generated-uuid","issue_type_id":"IT10","owner_function":"Store Ops","store_routing_status":"store_routed","escalation_level":"L3_urgent_functional_escalation","priority_rank":3,"operational_task_created":true,"recommended_action":"…","suggested_response_target":"…"}]
```

`GET /v1/weekly-briefs` returns `list[WeeklyBriefResponse]`, filtered by region/week. It references generated brief summaries and an authenticated download URL; it does not expose server filesystem paths or generate briefs during a request.

```json
[{"region":"East","week_start":"YYYY-MM-DD","is_quiet_week":false,"summary":"…","brief_id":"…","download_url":"/v1/weekly-briefs/…/download"}]
```

`GET /v1/model-performance` returns `ModelPerformanceResponse`. It separates temporal OOF, official public causal submission, full-public in-sample experiment, and hidden-test (`unknown`) scopes. The `freshly_computed` field must reflect provenance.

```json
{"provenance":"validated evaluation snapshot","freshly_computed":false,"scopes":{"temporal_oof":null,"official_public_causal":null,"full_public_in_sample":null,"hidden_test":"unknown"}}
```

## Implemented feedback preview

All feedback preview/create/upload and feedback retrieval/list endpoints require an authenticated session. POST preview, create, and upload also require the exact allowed `Origin` and the session's `X-CSRF-Token`. Regional managers may only select stores and access feedback resolved to their assigned region. Unresolved records are administrator-only because they cannot be safely attributed to a manager's region. CSV upload applies the same rule per row and reports out-of-region or unresolved rows as rejected.

### `POST /v1/feedback/preview`

Accepts `FeedbackCreateRequest` and returns `FeedbackPreviewResponse` using the existing trained classifiers, locality resolver, taxonomy floors, actionability constraint, owner router, and escalation policy. It generates an ephemeral UUID for the prediction, preserves the original text, and returns owner/action/priority and explicitly uncalibrated model diagnostics. It performs no database write, task dispatch, emerging-issue detection, or official file update. Only loopback client connections are accepted; non-loopback requests receive 403.

Request:

```json
{
  "text": "The freezer is warm and dairy products are soft.",
  "channel": "in_app",
  "rating": 1,
  "store_id": null,
  "created_at": null
}
```

Response shape (prediction values vary with the actual model output):

```json
{
  "feedback_id": "ephemeral-server-generated-uuid",
  "issue_type_id": "IT10",
  "issue_type": "taxonomy display name",
  "severity": "high",
  "actionable": true,
  "owner_function": "Store Ops",
  "store_id_original": null,
  "store_id_resolved": null,
  "store_id_provenance": "no_locality_match",
  "escalation_level": "L3_urgent_functional_escalation",
  "priority_rank": 3,
  "operational_task_created": true,
  "recommended_action": "Policy recommendation based on the actual output",
  "suggested_response_target": "Policy response target",
  "confidence": {
    "issue_type": {"type": "decision_margin_gap", "value": 0.0, "calibrated": false},
    "severity": {"type": "decision_margin_gap_not_probability", "value": 0.0, "calibrated": false},
    "actionability": {"type": "decision_score_not_probability", "value": 0.0, "calibrated": false}
  },
  "text": "The freezer is warm and dairy products are soft.",
  "channel": "in_app",
  "rating": 1,
  "created_at": "2026-12-18T12:30:00Z",
  "created_by": null,
  "persisted": false,
  "preview_only": true
}
```

The response above is a schema illustration, not a fixed prediction. Priority rank 0–4 and escalation labels follow the existing policy; `operational_task_created` describes the policy recommendation and does not dispatch a task. Confidence numbers are model decision diagnostics, not calibrated probabilities. The preview's ephemeral ID is not inserted into the official prediction/evidence sets and must not be used as a persistent feedback key.

## Implemented persistent live feedback contracts

### `POST /v1/feedback`

Creates one app record, predicts it with the frozen engine, routes it, and persists it in a separate SQLite application database. The server creates the feedback ID and receipt timestamp; the client must not choose the ID. `created_at` is an optional source/event timestamp. New records do not change organiser CSVs, official predictions, flags, reports, or historical evaluation. This and the live read endpoints are restricted to loopback clients until Step 15.6 authentication exists. Loopback is a development restriction, not authentication.

Request (`FeedbackCreateRequest`):

```json
{
  "text": "Freezer is warm and dairy products feel soft.",
  "channel": "in_app",
  "rating": 1,
  "store_id": "ST-001",
  "created_at": "2026-12-18T12:30:00Z"
}
```

Only `text` is required. `rating` is an integer 1–5 or null. The four organiser channel names are `online_review`, `in_app`, `staff_shift_note`, and `call_centre_ticket`; channel is intentionally an open string because the existing preprocessing accepts unseen channel values. `store_id`, channel, rating, and event timestamp may be omitted. The original text is preserved. Blank/whitespace-only text is invalid. A supplied store ID must exist in store master; missing IDs may remain unresolved or be inferred only by the existing unique exact-locality match.

Optional `Idempotency-Key` header (up to 200 characters) prevents duplicate records on retry. Reusing a key with a different request returns 409. A successful first create returns HTTP 201; a replay returns the same record.

Response (`FeedbackResponse`, HTTP 201):

Prediction values below illustrate the response shape only; actual values come from the engine and official policy functions.

```json
{
  "feedback_id": "server-generated-uuid",
  "issue_type_id": "IT10",
  "issue_type": "Refrigeration / cold-chain failure",
  "severity": "high",
  "actionable": true,
  "owner_function": "Store Ops",
  "store_id_original": "ST-001",
  "store_id_resolved": "ST-001",
  "store_id_provenance": "provided",
  "escalation_level": "L3_urgent_functional_escalation",
  "priority_rank": 3,
  "operational_task_created": true,
  "recommended_action": "Check chiller/freezer temperatures immediately…",
  "suggested_response_target": "Suggested urgent functional review…",
  "confidence": {
    "issue_type": {"type": "decision_margin_gap", "value": 0.0, "calibrated": false},
    "severity": {"type": "decision_margin_gap", "value": 0.0, "calibrated": false},
    "actionability": {"type": "decision_score_not_probability", "value": 0.0, "calibrated": false}
  },
  "text": "Freezer is warm and dairy products feel soft.",
  "channel": "in_app",
  "rating": 1,
  "created_at": "2026-12-18T12:30:00Z",
  "created_by": "user-uuid",
  "persisted": true
}
```

Values shown for predicted fields above illustrate the response shape only; actual values come from the loaded model and official policy functions. Severity is one of `low`, `medium`, `high`, `critical`; `actionable` is boolean; issue IDs are the 33 taxonomy codes; owner functions are `Store Ops`, `HR`, `Supply Chain`, `Merchandising`, `Digital`, `None (not actionable)`. Escalation values are `no_action`, `monitor_only`, `watch_only_safety_review`, `L1_routine_weekly_action`, `L2_priority_queue`, `L3_urgent_functional_escalation`, `L4_immediate_incident_command`. Priority rank is integer 0–4.

### `GET /v1/feedback/{feedback_id}`

Returns a `FeedbackResponse` from historical or live records; unknown IDs return 404. Regional managers receive only records in their assigned region.

### `GET /v1/feedback`

Returns `FeedbackPage`. Supports `region`, `week_start` (Monday `YYYY-MM-DD`), `store_id`, `severity`, `actionable=true|false`, `channel`, `search`, `limit` (default 50, range 1–100), `offset` (default 0, non-negative), and `source=live|historical|all`. `source=live` remains the default. Combined rows de-duplicate by feedback ID and historical data wins collisions. Results use newest record first, with feedback ID as a tie-breaker. Regional authorization is applied on the server.

```json
{"items":[],"limit":50,"offset":0,"total":0,"next_offset":null}
```

### `POST /v1/feedback/upload`

Implemented multipart CSV upload (`file` form field) using the same input columns and per-row validation as `POST /v1/feedback`. Columns: required `text`, optional `channel`, `rating`, `store_id`, `created_at`; unknown columns are rejected. Maximum file size is 1 MiB and maximum rows are 500. Each valid row is committed independently; invalid rows appear in `errors` with the CSV row number (header is row 1). Optional `Idempotency-Key` applies per row with `:row:<CSV row number>` suffix. Authentication, CSRF, Origin and regional checks apply.

```json
{"accepted":0,"rejected":0,"items":[],"errors":[]}
```

## Shared errors, pagination, and authentication expectations

Implemented routes use this error envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": [{"loc": ["body", "rating"], "msg": "Input should be less than or equal to 5", "type": "less_than_equal"}],
    "request_id": "request-uuid"
  }
}
```

Expected statuses: `401` missing/expired/revoked session or generic invalid credentials, `403` disallowed Origin, invalid CSRF token, non-loopback login, or an out-of-region filter/store selection, `404` missing record/brief (including a feedback ID outside a regional manager's scope, to avoid revealing that record's existence), `409` idempotency conflict, `413` upload limit exceeded, `422` invalid request/CSV, `429` temporary login rate limit, `503` prediction engine/storage or required historical artifact unavailable, `500` unexpected server failure. Internal machine paths are not returned. Responses include an `X-Request-ID` header.

## Live data storage and aggregation

The SQLite file defaults to ignored root `app_data/zenith_live.sqlite3`. Set `ZENITH_APP_DATA_DIR` to choose another local directory. `FULL_CODE/api/storage/sqlite_store.py` initializes a versioned schema and uses parameterized SQL and per-record transactions. The `provenance` value is `live_unscored`; these records are not eligible for historical model evaluation. `FULL_CODE/api/services/live_aggregation.py` exposes `summarize_live_feedback(records)` for new-record counts, operational/actionable/high-critical counts, owner and priority distributions, and affected stores. Historical dashboard artifacts remain separate until Step 15.7.

Cookie sessions require `HttpOnly`, `SameSite=Lax` (or stricter when compatible), configurable `Secure`, CSRF protection on state-changing requests, server-side expiry/revocation, rate-limited login, and Argon2id hashed passwords. The browser should not store passwords or session secrets in local storage. CORS allows credentials only from explicit configured origins; default is `http://localhost:3000`, and wildcard origins are rejected.

## Pydantic schema module

Typed request/response classes are in `FULL_CODE/api/schemas.py` and attached to implemented routes. Dashboard metrics are computed from the shared dashboard data loader and existing policy functions; saved model-performance disclosures come from the provenance-labelled evaluation snapshot and are not freshly computed.

## Dashboard APIs (Step 15.7)

All six dashboard data surfaces are implemented; the existing Streamlit UI remains available independently. All routes require an authenticated session. Regional managers are forced to their assigned region and cannot access unresolved/out-of-region stores. Pagination uses `limit` (default 50, maximum 100) and zero-based `offset`; list responses include `items`, `total`, and `next_offset`.

`GET /v1/overview` supports `region`, `week_start`, `store_id`, `severity`, `channel`, and `source=historical|live|all` (default `all`). It returns KPI counts plus chart-ready weekly, issue and regional series. Its `evaluation_scope` is `dashboard_counts_not_model_evaluation` and its `evaluation_metrics` is null. Live records are fetched from SQLite on each request; historical organiser data and causal predictions are loaded from the shared dashboard loader.

`GET /v1/emerging-issues` supports region/week/store/severity/channel filters and `source=historical|live|all` (default `historical`). Live feedback does not create flags, so `source=live` returns an empty page. Historical evidence is returned only if at least two distinct feedback IDs remain eligible for the alert store, week and issue. Confidence is the persisted heuristic score (`confidence_type=heuristic_not_probability`), never a calibrated incident probability.

`GET /v1/owner-routing` supports region/week/store/severity/actionable/channel/search/source filters. Disposition, department and priority summaries are computed across the filtered result set, while `items` is paginated. Historical routing uses the existing policy engine; live recommendations use the saved classification result.

`GET /v1/weekly-briefs` supports `region`, `week_start`, `limit`, and `offset`. It reads the existing 130 generated regional briefs; live feedback does not change them. Each brief includes `stores_in_region`, summary counts, typed `top_issues`, and authenticated `preview_url` and `download_url` links for `GET /v1/weekly-briefs/{region}/{week_start}/preview` and `/download` (HTML, the latter with attachment disposition). Issue wire fields retain the generated artifact names, including `affected_store_ids`/`affected_stores_count`, `current_unique_count`/`current_raw_count`, `actionable_count`, nullable `wow_delta`/`wow_pct`, `max_severity`, `owner_function`, `escalation_level`, `evidence_feedback_ids`, and quote text in `quotes[].quote`. The Next.js service normalizes this wire shape into its typed brief view model; missing required store/evidence fields raise a normalization error rather than being replaced with zero or discarded. For compatibility with already-running API processes that omit `stores_in_region`, the frontend obtains the exact region store total from the authenticated `GET /v1/stores?region=...` response.

`GET /v1/model-performance` returns provenance-labelled saved metrics. `freshly_computed` is false. It distinguishes expanding-window temporal OOF, full-public in-sample experiment, official public causal evaluation and public incident detection. Hidden-test performance remains unknown. Missing required historical artifacts produce a standard 503 error; no synthetic values are substituted.

Example envelopes (the routing example is an empty live source; use `openapi.json` for all field definitions):

```json
{"items":[],"limit":50,"offset":0,"total":0,"next_offset":null}
```

This page envelope is shared by emerging issues and weekly briefs. Owner routing uses summary totals plus a paginated item list:

```json
{"total_records":0,"actionable_tasks":0,"watch_only_records":0,"monitor_records":0,"suppressed_nonissues":0,"department_distribution":[],"priority_distribution":[],"items":[],"source":"live","source_counts":{"historical":0,"live":0},"limit":50,"offset":0,"next_offset":null}
```

Model-performance data is a provenance-labelled snapshot, never a live evaluation:

```json
{"provenance":"versioned public evaluation snapshot","freshly_computed":false,"snapshot_matches_current_submission":true,"temporal_oof":{"scope":"expanding-window temporal OOF"},"baseline_comparison":[],"full_public_in_sample":{},"official_public_causal":{},"public_incident_detection":{},"limitations":[],"hidden_test":"unknown"}
```

## OpenAPI schema

The actual FastAPI route and model schema is exported to [`openapi.json`](openapi.json) by `api.export_openapi`. Regenerate after intentional contract changes with:

```powershell
.\.venv\Scripts\python.exe FULL_CODE\api\export_openapi.py
```
