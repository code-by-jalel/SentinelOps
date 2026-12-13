# Frontend

## Purpose and pages

The React dashboard displays incidents and events from the SentinelOps API, or from local mocks.

| Page | Shows |
|---|---|
| Overview | Open-incident, service, event-severity, and security-event summaries with recent activity |
| Incidents | Incidents with server-side status, service, and severity filters and pagination |
| Incident details | Incident events, lifecycle actions and history, timestamps, and AI reports |
| Security | Events whose source is `security` |
| Services | Services observed in events and health derived from their open incidents |
| Recommendations | Advisory recommendations from available incident analysis reports |

## Ownership

The frontend is owned by the frontend member (Member 5).

## Requirements and stack

- Node.js `22.15.0` (the exact version in the frontend Docker base image).
- npm.
- React 19, TypeScript 5.8, Vite 6.4.6, and Vitest 5.

## Run the frontend

### A. Mock mode (no backend)

Set `VITE_USE_MOCKS=true` in the frontend environment to use fixtures without a backend. Alternatively, add a `mock` query parameter to the browser URL; any value enables mocks. The `MOCK DATA` badge indicates mock mode.

| Query / scenario | Behavior |
|---|---|
| No `mock` parameter | Uses the real backend unless `VITE_USE_MOCKS=true` |
| `?mock` or `?mock=1` | Fixture data with the default mock response delay (300–800 ms) |
| `?mock=empty` | Empty event and incident lists |
| `?mock=down` | Mock backend requests fail as unavailable |
| `?mock=slow` | Mock responses are delayed 3–5 seconds |
| `?mock=flaky` | List calls can fail randomly (25% chance) |
| `?mock=live` | Adds mock events every 20 seconds and creates an incident every third event |

### B. Dev server against the real backend (daily development)

From the repository root, start only the database and AI engine, apply the database migrations, then start the backend:

```powershell
docker compose up -d --wait database ai-engine
docker compose run --build --rm --no-deps backend alembic upgrade head
docker compose up -d --build backend
```

Migrations are **not** applied automatically when the backend starts. These commands assume a fresh database; follow [backend migration guidance](../backend/README.md) for existing or unversioned databases.

Stop the Docker frontend container so host port 5173 is free, then start Vite:

```powershell
docker compose stop frontend
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

### C. Everything in Docker

Apply migrations first (as above), then run the stack from the repository root:

```powershell
docker compose up --build
```

The frontend service uses repository-root build context and runs the Vite dev server on port 5173.

## Do I need to rebuild?

| Change | Action |
|---|---|
| Frontend source while using the host dev server | No; Vite hot reloads |
| `package.json` | Run `npm install` and restart the dev server |
| `.env` or a `VITE_` variable | Restart the dev server |
| Frontend source while using the Docker frontend container | Rebuild with `docker compose up -d --build frontend`; source is copied into the image and is not bind-mounted |
| Backend or AI engine source | Rebuild that service |

## Configuration

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Browser-visible backend API base URL |
| `VITE_USE_MOCKS` | `false` (only the string `true` enables it) | Use frontend mock data |

The browser must use `http://localhost:8000/api/v1`; do not set a Docker-only hostname such as `http://backend:8000`.

## Backend contract used by the UI

The API base path is `/api/v1`.

### Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Backend/database readiness |
| GET | `/events?limit=100` | Latest events |
| GET | `/incidents` | Filtered and paginated incident summaries |
| GET | `/incidents/{incident_id}` | Incident details, events, history, latest report, and report history |
| PATCH | `/incidents/{incident_id}/status` | Apply an allowed status transition |
| POST | `/incidents/{incident_id}/resolve` | Resolve an incident |
| POST | `/incidents/{incident_id}/reopen` | Reopen a resolved incident |
| POST | `/incidents/{incident_id}/analyze` | Request AI analysis through the backend |

### Incident list

`GET /incidents` accepts these optional query parameters:

| Parameter | Meaning |
|---|---|
| `status` | Incident status |
| `service` | Exact service name |
| `severity` | Severity filter derived from associated events |
| `limit` | 1–500; default 100 |
| `offset` | Number of matching incidents to skip; default 0 |

The response is `{items, count}`. `count` is the filtered total before pagination. Each list item contains `incident_id`, `service`, `status`, `started_at`, `updated_at`, `acknowledged_at`, `resolved_at`, `reopened_at`, and `report` (nullable latest report), as represented by the frontend `Incident` type and `src/mocks/real/list.json`. **Severity and event count are not list-item fields** in that type or sample; severity is a server-side filter.

### Lifecycle

Statuses are uppercase. Every requested lifecycle transition requires a non-empty reason. History actors are `api` for requested changes and `system` for automatic creation/reopening. The first status-history entry is the creation entry and has `previous_status: null`.

| Current status | Allowed next statuses |
|---|---|
| `ACTIVE` | `ACKNOWLEDGED`, `RESOLVED` |
| `ACKNOWLEDGED` | `RESOLVED` |
| `RESOLVED` | `REOPENED` |
| `REOPENED` | `ACKNOWLEDGED`, `RESOLVED` |

When a HIGH or CRITICAL event arrives and the service has no open incident, the backend automatically reopens the most recently resolved incident for that service when one exists.

### Errors and CORS

Route errors use `{detail:{error:{code,message}}}`. FastAPI validation errors may instead return `detail` as a list. The frontend maps `409 invalid_status_transition`, `duplicate_event`, `502`, `504`, and `503 database_unavailable` to UI messages.

CORS allows `GET`, `POST`, and `PATCH`, with the `Content-Type` header only. The frontend must not send custom headers.

### AI analysis

The frontend calls only the backend analysis endpoint; the backend alone calls the AI engine. The backend AI timeout is 5 seconds and analysis requests are not retried. A timeout returns 504. Reports contain `incident_id`, `summary`, `probable_causes` (`cause`, `confidence`, `evidence_event_ids`), `recommendations` (`action`, `reason`, `risk`), `limitations`, and `generated_at`.

## Testing and response fixtures

Run from this directory:

```powershell
npm run build
npm test
```

`src/mocks/real/*.json` contains JSON response examples consumed by frontend tests. To refresh them, capture the corresponding response from a running backend (for example, `GET /api/v1/incidents` and `GET /api/v1/incidents/{incident_id}`) and save the response as JSON; do not hand-write captures. The current detail examples have not been verified against a live backend.

## Troubleshooting

- **A page is blank:** open the browser console to inspect the render error. The routed error boundary also displays a fallback and a link back to Incidents.
- **Port 5173 is already in use:** stop the Docker frontend container with `docker compose stop frontend`.
- **`relation "incidents" does not exist`:** apply Alembic migrations; backend startup does not apply them automatically.
- **The sample event script returns `409 duplicate_event` on a repeated run:** use a new `event_id` for a new event.
- **`?mock=1` appears to do nothing:** confirm Vite is running from `frontend/`, or stop/rebuild an old frontend container.
- **`npm ci` reports missing lockfile entries:** run `npm install` to synchronize `package-lock.json`, then retry `npm ci`.

## Known limitations and requests for other owners

- The incident list does not currently return `severity` or `event_count`; the `severity` query is a filter, not an item field.
- There is no services or metrics endpoint in the frontend API surface. The Services page derives observed services from events and health from open incidents.
- The files `src/mocks/real/detail-no-report.json` and `detail-with-report.json` are contract-shaped test examples, not verified live backend captures. Capture real responses before treating them as integration evidence.
- The Docker image build was not verified in this environment because the Docker Desktop Linux engine was unavailable.

**Request for the backend owner:** consider adding `severity` and/or `event_count` to incident list items if the UI should display those values without fetching details. No backend change is required for the current frontend filters.
