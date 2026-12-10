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
| `GET /incidents` | None | `200` `{items:[incident],count}` | — |
| `GET /incidents/{incident_id}` | None | `200` incident with events and report | `404` not found |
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

## AI analysis

Backend-only destination: `POST ${AI_ENGINE_URL}/api/v1/analyze` (Compose default `http://ai-engine:8001/api/v1/analyze`). Request required fields: `incident_id`, `service`, `events` (canonical events), and `time_window` (`start`, `end`); `deployment_info` is optional. Response has `incident_id`, `summary`, `probable_causes` (cause, 0–1 confidence, event IDs drawn only from request), `recommendations` (action, reason, risk), `limitations`, and UTC `generated_at`. These are hypotheses and advisory steps, never verified facts or auto-executed actions. See the paired schemas and OpenAPI at AI engine `/docs`; its health URL is `/health`.
