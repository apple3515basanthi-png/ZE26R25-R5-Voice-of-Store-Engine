# Voice-of-Store Intelligence Engine — Frontend

Team Zeail · ZENITH ’26. Enterprise dashboard for Saffron Retail Group store operations intelligence.

Stack: Next.js 16 (App Router) · TypeScript · Tailwind CSS v4 · shadcn/ui · Recharts · SWR · Lucide.

## Run locally

Requires Node.js 20+ and pnpm (or npm).

```bash
pnpm install
cp .env.example .env.local   # optional; defaults to mock mode
pnpm dev                     # http://localhost:3000
```

Production: `pnpm build && pnpm start`.

The app has no Vercel-specific runtime dependencies and makes no external calls at runtime. Fonts (Inter, JetBrains Mono) are downloaded once by `next/font` at build time and then self-hosted.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000` | FastAPI origin (do not append `/v1`) |
| `NEXT_PUBLIC_USE_MOCK_DATA` | `true` | `true` = serve `lib/mock/*`; `false` = call the backend |

The top bar shows **Mock data** or **Live API** so the active source is always visible.

## Pages

| Route | Page |
|---|---|
| `/login` | Login |
| `/overview` | Executive Overview |
| `/emerging-issues` | Emerging Issues (alert queue + drill-down) |
| `/feedback` | Feedback Explorer |
| `/owner-routing` | Owner Routing & Operational Policy |
| `/regional-briefs` | Regional Weekly Briefs (+ A4 HTML export / print) |
| `/model-performance` | Model Performance & Validation Evidence |
| `/submit-feedback` | Submit New Feedback (single + CSV) |

## Architecture

```
lib/api/types.ts      Typed request/response contracts (source of truth for the backend)
lib/api/client.ts     fetch wrapper, config, ApiError, timeouts
lib/api/services.ts   One function per endpoint; switches between mock and HTTP
lib/mock/*            MOCK DATA ONLY — transcribed from the source dashboard PDFs
lib/scope-context.tsx Global scope filters (region / week / store / severity)
components/dashboard  Reusable primitives: Panel, KpiCard, SeverityBadge, states, AlertsTable
components/<page>     Page-specific views and charts
```

UI components never import from `lib/mock`; they only call `lib/api/services.ts`. Removing the mock layer means deleting `lib/mock` and the `if (apiConfig.useMock)` branches in `services.ts`.

## Data fidelity

Every response carries `meta.fieldQuality`, rendered as badges on panels:

- **Approximate** — values read from a chart image in the source PDF.
- **Illustrative** — the source series is not legible; placeholder shape only.
- **Partial** — only part of the dataset is visible in the source.

All Model Performance numbers are verbatim from the source. Nothing is estimated there.

### Information missing from the source PDFs

- Weekly feedback trend (W01–W25): exact values not legible → illustrative.
- Weekly alert budget chart: exact candidate counts not legible → illustrative (W01 ≈ 130, mean 49.42 from text). The chart legend in the source says "Cap = 1/wk" while the text says 3/week; the 3/week figure is used.
- Severity distribution, regional comparison, top categories, department distribution, alert-summary splits, owner-routing workload splits: read approximately from chart images.
- Only 12 of 78 emerging alerts are listed; severity/escalation/confidence and evidence only exist for the ST-XAHPU / IT18 alert.
- Feedback Explorer: predicted label, severity and text columns are cut off for the 12 listed records; only the High row of the severity breakdown is visible.
- Owner Routing: the 33-category owner map is only partially legible (21 codes); NI01–NI03 names, owners for IT14/15/20/24/26/27 and the IT17 name are not shown. The record-level preview tab is not shown.
- Regional Briefs: only Central / Week 26 is present.
- Model Performance: "Public Incident Flag Precision" final value is cut off. Fold 2/3 validation weeks appear as "W10–W9" and "W11–W11" in the source and are shown as W9–W10 and W11.
- Store names for ST-D69EG, ST-H0PEI, ST-NPYQ5, ST-BLYKN, ST-KXEU6 are not shown.

The submit-feedback mock classifier (`lib/mock/classify.ts`) is a keyword placeholder, labelled in the UI as "Mock response". It is not the trained model.

See [API.md](./API.md) for the current FastAPI integration notes. The supplied backend `openapi.json` and `frontend-api-contract.md` define the authoritative wire contract.

### Live backend on another computer

Mock mode remains enabled unless `NEXT_PUBLIC_USE_MOCK_DATA=false`. To use the Python backend from this frontend, set `NEXT_PUBLIC_API_BASE_URL` to its reachable origin (for example `http://192.168.1.20:8000`) and configure the backend's allowed CORS origin to the frontend origin, typically `http://localhost:3000`. Use the same backend hostname consistently so the HttpOnly `SameSite=Lax` session cookie is sent. Restart the frontend after changing `.env.local`.

```powershell
pnpm install
pnpm dev
```

For production, run `pnpm build` and `pnpm start`. The backend must be running separately and reachable from the browser. The frontend build does not verify backend connectivity or end-to-end behavior.
