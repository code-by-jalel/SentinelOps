# Integration contracts (schema version 1.0)

The JSON Schemas under `shared/schemas/` are authoritative. Keep schema changes and this document in the same pull request; communicate changes before merging. JSON fields use `snake_case`, event IDs are unique, and all stored timestamps are UTC ISO 8601 ending in `Z`.

## Event

All producers send the same event envelope. Required: `event_id`, `schema_version` (`1.0`), `source` (`monitoring|security|application|deployment`), uppercase `event_type`, lowercase kebab `service`, `severity` (`INFO|LOW|MEDIUM|HIGH|CRITICAL`), UTC `timestamp`, and human-readable `message`. Optional `attributes` is an extensible JSON object; documented optional top-level metadata: `environment`, `host`, `trace_id`. Existing meanings cannot change silently. Example: [`cpu-spike.json`](../shared/examples/cpu-spike.json).

## Backend REST API

Base path: `/api/v1`; content type: `application/json`. Backend OpenAPI: `/docs`.

| Method/path | Input | Success | Errors |
|---|---|---|---|
| `POST /events` | One event object | `202` `{event_id,status:"accepted",incident_id}`; `incident_id` may be null | `422` `{detail:{error:{code,message}}}` invalid; `409` duplicate |
| `GET /events?limit=100` | Optional limit 1–500 | `200` `{items:[event],count}` | `422` invalid limit |
| `GET /incidents` | Optional `status`, `service`, `severity`, `limit`, `offset` | `200` `{items:[incident],count}`; count is filtered total before pagination | `422` invalid filter |
| `GET /incidents/{incident_id}` | None | `200` incident with events, report, lifecycle timestamps, and history | `404` not found |
| `PATCH /incidents/{incident_id}/status` | `{status,reason}` | `200` updated incident with events, report, and history | `404` not found; `409` invalid transition; `422` invalid request |
| `POST /incidents/{incident_id}/resolve` | `{reason}` | `200` resolved incident | `404`, `409`, `422` |
| `POST /incidents/{incident_id}/reopen` | `{reason}` | `200` reopened incident | `404`, `409`, `422` |
| `POST /incidents/{incident_id}/analyze` | None | `200` analysis report | `404`, `422` no events, `502` AI unavailable |
| `GET /health` | None | `200` `{status:"ok",service:"backend",database:"ok"}` when ready | `503` `{detail:{error:{code:"database_unavailable",message}}}` when the database cannot be reached |

Error envelope: `{"detail":{"error":{"code":"...","message":"..."}}}` for route, HTTP, and unexpected server errors; unexpected server details are logged server-side and not returned to clients. Schema/JSON parser errors use FastAPI's standard `detail` list. Producers should use a 5-second request timeout and bounded retries for transient network/5xx errors, retaining the same event ID on retry. A `409 duplicate_event` means the event was already accepted. Health is also the backend readiness check: `200` means the API is running and the database is reachable; `503` means the API process is running but the database is unavailable.

Example request:

```http
POST /api/v1/events
Content-Type: application/json
```

```json
{"event_id":"EVT-CPU-001","schema_version":"1.0","source":"monitoring","event_type":"CPU_SPIKE","service":"payment-service","severity":"HIGH","timestamp":"2026-12-06T10:00:00Z","message":"CPU usage reached 95%","attributes":{"cpu_usage":95}}
```

Accepted response: `{"event_id":"EVT-CPU-001","status":"accepted","incident_id":"INC-EVT-CPU-001"}`.

## Incident lifecycle

Incident status values are uppercase: `ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`, and `REOPENED`. Existing deployments returned lowercase `active`; this is an intentional response value change for the agreed lifecycle contract. API status inputs accept either case and are normalized to uppercase. Incident `started_at` remains the creation time for compatibility; `updated_at`, `acknowledged_at`, `resolved_at`, and `reopened_at` are UTC timestamps. A `null` lifecycle timestamp means that transition has not occurred in the current lifecycle.

Valid transitions:

| Current status | Allowed next statuses |
|---|---|
| `ACTIVE` | `ACKNOWLEDGED`, `RESOLVED` |
| `ACKNOWLEDGED` | `RESOLVED` |
| `RESOLVED` | `REOPENED` |
| `REOPENED` | `ACKNOWLEDGED`, `RESOLVED` |

Any other transition returns `409 invalid_status_transition`. `PATCH /incidents/{incident_id}/status` applies one allowed transition. The `resolve` and `reopen` actions use the same transition rules. Reasons are required and retained in `status_history`; because authentication is not implemented, user-requested transitions use actor `api`. Event-created and automatically reopened transitions use actor `system`.

Example:

```http
PATCH /api/v1/incidents/INC-EVT-CPU-001/status
Content-Type: application/json
```

```json
{"status":"ACKNOWLEDGED","reason":"Investigation started"}
```

Example response excerpt:

```json
{"incident_id":"INC-EVT-CPU-001","service":"payment-service","status":"ACKNOWLEDGED","started_at":"2026-12-06T10:00:00Z","updated_at":"2026-12-06T10:05:00Z","acknowledged_at":"2026-12-06T10:05:00Z","resolved_at":null,"reopened_at":null,"report":null,"events":[],"status_history":[{"previous_status":"ACTIVE","new_status":"ACKNOWLEDGED","changed_at":"2026-12-06T10:05:00Z","reason":"Investigation started","actor":"api"}]}
```

`POST /api/v1/incidents/INC-EVT-CPU-001/resolve` accepts `{"reason":"Service performance returned to normal"}`. `POST /api/v1/incidents/INC-EVT-CPU-001/reopen` accepts `{"reason":"The same service issue has returned"}`. Both return the same incident detail structure. Resolving or reopening never removes linked events or reports. Reopened incidents can be analyzed again through the existing analysis endpoint.

`GET /incidents` accepts optional `status`, `service`, `severity`, `limit` (1–500, default 100), and `offset` (default 0). Severity is derived with an indexed `EXISTS` query over associated events. `count` is the number of incidents matching the filters before pagination.

## Incident grouping policy

HIGH and CRITICAL events for a service share its single open incident. `ACTIVE`, `ACKNOWLEDGED`, and `REOPENED` are considered open. If a HIGH or CRITICAL event arrives when no incident is open, the backend reopens the most recently resolved incident for that service and associates the event with it; only a service with no prior resolved incident receives a new incident. Event ingestion serializes SQLite writers and a partial unique index on both SQLite and PostgreSQL prevents concurrent creation of multiple open incidents for the same service. The migration checks for existing duplicate open incidents and aborts without deleting or merging records if any are found.

Context events: lower-severity events (for example `DEPLOYMENT_COMPLETED`, severity INFO) do not create incidents, but they are valuable evidence. When an incident is created or reopened, unlinked events of the same service whose timestamp is within `INCIDENT_CONTEXT_LOOKBACK_MINUTES` (default 30) before the triggering event, and not after it, are attached to the incident (at most 50, newest first). An event of the same service that arrives later, but whose timestamp lies within that window before the open incident's `started_at`, is attached too. Lower-severity events after the incident started stay unlinked. Attached events appear in the incident's `events` and are sent to the AI engine, which can then cite them as evidence. Setting the variable to `0` disables this behaviour.

## AI analysis

Backend-only destination: `POST ${AI_ENGINE_URL}/api/v1/analyze` (Compose default `http://ai-engine:8001/api/v1/analyze`). Request required fields: `incident_id`, `service`, `events` (canonical events), and `time_window` (`start`, `end`); `deployment_info` is optional. Response has `incident_id`, `summary`, `probable_causes` (`cause`, 0–1 `confidence`, and `evidence_event_ids` drawn only from the request), `recommendations` (`action`, `reason`, `risk`), `limitations`, and UTC `generated_at`. The shared schema's field is `evidence_event_ids`. These are hypotheses and advisory steps, never verified facts or auto-executed actions. See the paired schemas and OpenAPI at AI engine `/docs`; its health URL is `/health`.

The backend uses an application-scoped asynchronous HTTP client. `AI_ENGINE_TIMEOUT_SECONDS` defaults to 5 seconds and `AI_ENGINE_MAX_RESPONSE_BYTES` defaults to 1 MiB. Timeouts return 504; connection failures, non-success AI responses, malformed/invalid output, mismatched incident IDs, and unknown evidence IDs return 502 in the standard error envelope. Analysis requests are not retried. The current engine is a deterministic placeholder, not an LLM integration. Reports persist in `incident_analysis_reports`; incident detail retains the latest report under `report` and includes prior and current reports in `analysis_reports`. The Compose URL default is for container-to-container traffic; local backend processes should use `AI_ENGINE_URL=http://localhost:8001`.
