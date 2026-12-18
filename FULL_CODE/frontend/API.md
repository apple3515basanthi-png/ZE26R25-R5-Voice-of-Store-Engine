# Frontend API integration

The frontend's authoritative wire contracts are [`../docs/frontend-api-contract.md`](../docs/frontend-api-contract.md) and [`../docs/openapi.json`](../docs/openapi.json). The older endpoint descriptions that were previously in this file have been replaced by these current integration notes.

## Configuration

- `NEXT_PUBLIC_API_BASE_URL` is the FastAPI origin only, default `http://localhost:8000`; do not add `/v1`.
- `NEXT_PUBLIC_USE_MOCK_DATA` defaults to `true`. Set it to `false` in `.env.local` to use the live backend.
- Use a consistent hostname for frontend/backend access (for example both through `localhost`) for `SameSite=Lax` cookies. Add the frontend origin to the backend's explicit credentialed CORS allowlist.

Restart Next.js after changing environment variables.

## Implemented routes

Auth uses `POST /v1/auth/login`, `GET /v1/auth/me`, and `POST /v1/auth/logout`. Session cookies are sent with `credentials: include`; CSRF tokens remain in memory and are sent as `X-CSRF-Token` for state-changing calls. A reload restores the CSRF token through `/v1/auth/me`.

Dashboard services cover `GET /v1/overview`, `/v1/emerging-issues`, `/v1/feedback`, `/v1/feedback/{feedback_id}`, `/v1/owner-routing`, `/v1/weekly-briefs`, and `/v1/model-performance`; store options come from `/v1/stores`. Scope and pagination query names follow the OpenAPI snake_case schema.

Feedback entry uses `POST /v1/feedback/preview` for an ephemeral classification and `POST /v1/feedback` for a persisted record. CSV import posts multipart form field `file` to `/v1/feedback/upload`. Persisted single and batch submissions revalidate overview, emerging issue, feedback, and routing dashboard requests.

The shared client handles the backend error envelope, FastAPI validation details, request IDs, timeouts, network failures, 401 session expiry, and idempotency keys. Regional manager scope is locked in the UI; the backend remains the authority for region access and unresolved records.

## Run locally

```powershell
Copy-Item .env.example .env.local
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

Use `pnpm build` then `pnpm start` for the production build. For the laptop with the Python service, set `NEXT_PUBLIC_API_BASE_URL` to the service origin and `NEXT_PUBLIC_USE_MOCK_DATA=false` in `.env.local`. Configure the backend CORS allowlist for the frontend origin. The local frontend build alone does not demonstrate end-to-end integration; verify login, cookies, CSRF, dashboard reads, feedback creation, and CSV upload against the running backend after transfer.
