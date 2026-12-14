# SentinelOps

SentinelOps is an extensible AI-powered Site Reliability Engineering (SRE) platform foundation for a four-person university team. It collects infrastructure and security events, groups urgent events into incidents, asks an isolated investigation service for evidence-linked hypotheses, and presents the resulting operational picture in a web dashboard.

## Problem and objectives

Infrastructure failures and security signals often appear in separate tools. This project gives the team one consistent event format and a central backend to store, group, and investigate them. The initial objective is a runnable, understandable integration foundation, not a production monitoring suite.

The starter includes event ingestion and deduplication, simple per-service incident creation for HIGH/CRITICAL events, a deterministic AI analysis placeholder, PostgreSQL persistence, a React live dashboard, and optional Prometheus/Grafana scaffolding. It does not perform sophisticated detection or automatically execute remediation.

## Architecture and communication flow

```mermaid
flowchart LR
  M[Monitoring module] -->|event JSON| B[Backend]
  S[Security module] -->|event JSON| B
  B -->|validated events, incidents, reports| D[(PostgreSQL)]
  B -->|analysis request| A[AI Engine]
  A -->|structured report| B
  F[Frontend dashboard] <-->|REST JSON| B
  P[Prometheus] -. scrape .-> B
  G[Grafana] -. dashboard .-> P
```

1. Infrastructure/monitoring (Member 1) and security (Member 2) submit canonical events to `POST /api/v1/events`.
2. The backend validates against `shared/schemas/event.schema.json`, rejects duplicate IDs, persists events, and associates HIGH/CRITICAL events with active per-service incidents.
3. The frontend reads event and incident data from the backend only.
4. A user or integration requests analysis at `POST /api/v1/incidents/{incident_id}/analyze`. The backend gathers events and calls `http://ai-engine:8001/api/v1/analyze` inside Docker.
5. The AI engine returns a structured report with confidence-ranked hypotheses and evidence IDs. The backend stores it and serves it to the frontend.

```mermaid
sequenceDiagram
  participant Producer as Monitoring or Security
  participant Backend
  participant DB as PostgreSQL
  participant AI as AI Engine
  participant UI as Dashboard
  Producer->>Backend: POST canonical event
  Backend->>Backend: Validate and deduplicate
  Backend->>DB: Store event and associate incident
  Backend-->>Producer: 202 accepted + incident ID
  UI->>Backend: GET incidents
  Backend-->>UI: Incident list
  UI->>Backend: POST incident analysis
  Backend->>DB: Load relevant events
  Backend->>AI: POST analysis request
  AI-->>Backend: Structured hypotheses and recommendations
  Backend->>DB: Store report
  Backend-->>UI: Analysis response
```

## Team responsibilities

| Member | Ownership | What to develop next |
|---|---|---|
| 1 – Infrastructure and monitoring | `infrastructure/` | Demo service, Docker services, Prometheus instrumentation/scrapes, Grafana dashboards, Fluent Bit parsing, failure simulation, monitoring event sender |
| 2 – Security monitoring | `security/` | Detectors for repeated failed logins, suspicious privilege changes, and unexpected network connections; send canonical events |
| 3 – AI investigation | `ai-engine/` | Replace the deterministic placeholder with event correlation, cause ranking, explanations, evidence and recommendation logic; retain provider-independent interface |
| 4 – Backend, database, integration | `backend/` | Incident lifecycle, migrations and operational features, integrate and review all module contracts |
| 5 – Frontend | `frontend/` | Dashboard pages, lifecycle controls, mock mode and tests against real backend responses |

## Repository map

```text
backend/                 FastAPI hub, database models, routes, tests
ai-engine/               Isolated FastAPI investigation service and deterministic analyzer
frontend/                React + TypeScript + Vite dashboard
security/                Security event creation/sending package and tests
infrastructure/          Monitoring configuration, logging example, demo-app handoff
shared/schemas/          Authoritative event and AI request/response JSON Schemas
shared/examples/         Canonical monitoring, application, deployment, and security events
scripts/                 End-to-end sample event sender
docs/                    Architecture, contracts, and team workflow details
docker-compose.yml       Core services and optional observability profile
.env.example             Local environment variable template
```

## Technology choices

- **Python 3.12, FastAPI, Pydantic:** typed APIs with generated OpenAPI docs and lightweight service code.
- **PostgreSQL and SQLAlchemy:** durable relational persistence; database access stays inside the backend.
- **React, TypeScript, Vite:** small typed browser dashboard with centralized API configuration.
- **Docker Compose:** repeatable local integration using service-name networking.
- **Prometheus and Grafana:** familiar metrics collection and visualization scaffolding.
- **Fluent Bit:** lightweight log shipping integration point (configuration example only).
- **JSON Schema:** language-independent agreement across independently developed modules.
- **Provider-independent AI boundary:** the current analyzer runs without paid credentials and can later be replaced behind the same contract.

## Prerequisites and setup

Install Docker Desktop with Compose, Git, and (for local module work) Python 3.12 and Node.js 22. Copy `.env.example` to `.env` for configuration. The included credentials are local placeholders; replace them before sharing or any non-local deployment. Never commit `.env` or real keys.

For a fresh PostgreSQL database, apply the database migration before starting the core stack from the repository root:

```bash
docker compose up -d --wait database
docker compose run --build --rm --no-deps backend alembic upgrade head
docker compose up --build
```

The backend does not create or migrate tables during startup. These commands assume a fresh database. For existing unversioned databases, follow the schema verification and explicit baseline instructions in [backend documentation](backend/README.md) before starting services.

Open the dashboard at [http://localhost:5173](http://localhost:5173), backend docs at [http://localhost:8000/docs](http://localhost:8000/docs), and AI engine docs at [http://localhost:8001/docs](http://localhost:8001/docs). Stop with `Ctrl+C` and `docker compose down` (named database data remains). Add `-v` only when you intentionally want to discard local database data.

Start optional observability services:

```bash
docker compose --profile observability up --build
```

Prometheus is [http://localhost:9090](http://localhost:9090), Grafana is [http://localhost:3001](http://localhost:3001). Local Grafana default credentials are `admin` / `local-only-change-me`; change them in `.env`. The backend does not yet expose Prometheus metrics, so its scrape target is preparatory and will show as unavailable until Member 1 adds instrumentation. Fluent Bit is a documented example and is not started by Compose yet.

## Configuration

Compose reads `.env` automatically. Key values are `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `AI_ENGINE_URL`, `VITE_API_BASE_URL`, `GRAFANA_ADMIN_USER`, and `GRAFANA_ADMIN_PASSWORD`. Inside the Docker network, backend uses `database:5432` and `http://ai-engine:8001`. The browser uses the published URL `http://localhost:8000/api/v1`, never a Docker-only hostname. PostgreSQL has no published host port.

For non-Docker runs, backend uses `DATABASE_URL` (defaults to local SQLite for quick development) and `AI_ENGINE_URL` (defaults to `http://ai-engine:8001`). Apply migrations to a fresh database with `alembic -c backend/alembic.ini upgrade head` before starting the backend. For an existing unversioned SQLite database, follow the baseline procedure in [backend documentation](backend/README.md). AI schema paths can be set with `ANALYSIS_REQUEST_SCHEMA`, `ANALYSIS_RESPONSE_SCHEMA`, and `EVENT_SCHEMA`. Frontend uses `VITE_API_BASE_URL`.

## Ports and service URLs

| Service | Host URL/port | Docker service address |
|---|---|---|
| Frontend | `http://localhost:5173` | `http://frontend:5173` |
| Backend | `http://localhost:8000` | `http://backend:8000` |
| AI engine | `http://localhost:8001` | `http://ai-engine:8001` |
| PostgreSQL | Not published | `database:5432` |
| Prometheus (profile) | `http://localhost:9090` | `http://prometheus:9090` |
| Grafana (profile) | `http://localhost:3001` | `http://grafana:3000` |

All Compose containers share the `sentinelops` network. Use Compose service DNS names rather than hardcoded IPs. Monitoring/security send to `http://backend:8000` when containerized. The host-side sender uses `http://localhost:8000`.

## Local module development

Backend:

```bash
python -m venv .venv
# Activate the virtual environment, then:
pip install -r backend/requirements.txt
$env:PYTHONPATH='backend'; uvicorn app.main:app --reload --app-dir backend
```

AI engine:

```bash
pip install -r ai-engine/requirements.txt
$env:PYTHONPATH='ai-engine'; uvicorn app.main:app --reload --app-dir ai-engine --port 8001
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Security module (from repository root):

```bash
pip install -r security/requirements.txt
$env:PYTHONPATH='security/src'; python -m security_monitor.sample_sender
```

The security sender expects a running backend. The infrastructure demo app, detector logic, and production dashboards remain member-owned work.

## Backend API quick reference

All backend public endpoints are under `/api/v1/`, exchange JSON, and are documented in Swagger at `/docs`.

| Method | Path | Purpose | Success |
|---|---|---|---|
| `POST` | `/api/v1/events` | Validate/store an event; duplicate IDs return conflict | `202` accepted |
| `GET` | `/api/v1/events?limit=100` | List latest events | `200` `{items,count}` |
| `GET` | `/api/v1/incidents` | List incidents | `200` `{items,count}` |
| `GET` | `/api/v1/incidents/{incident_id}` | Incident and associated events/report | `200` |
| `PATCH` | `/api/v1/incidents/{incident_id}/status` | Apply a valid lifecycle transition | `200`; `404`, `409`, `422` |
| `POST` | `/api/v1/incidents/{incident_id}/resolve` | Resolve an incident | `200`; `404`, `409`, `422` |
| `POST` | `/api/v1/incidents/{incident_id}/reopen` | Reopen a resolved incident | `200`; `404`, `409`, `422` |
| `POST` | `/api/v1/incidents/{incident_id}/analyze` | Call AI engine and store report | `200` report |
| `GET` | `/api/v1/health` | Backend and database readiness check | `200` ready; `503` database unavailable |

Incident status values are `ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`, and `REOPENED`. High/critical events reopen the most recently resolved incident for the service when no incident is open. Invalid events return `422`; duplicate `event_id` returns `409`; invalid incident transitions return `409`; unknown incident returns `404`; unreachable AI engine returns `502`. Health returns `200` only when the backend can reach its database, otherwise `503`. Request and response details and examples are in [integration contracts](docs/integration-contracts.md).

## Shared event format

The source of truth is [`event.schema.json`](shared/schemas/event.schema.json). Every event requires `event_id` (unique), `schema_version` (`1.0`), `source`, `event_type`, `service`, `severity`, `timestamp`, and `message`. `attributes` is an optional extensible object. Supported optional metadata fields are `environment`, `host`, and `trace_id`.

| Field | Convention |
|---|---|
| `source` | `monitoring`, `security`, `application`, or `deployment` |
| `event_type` | `UPPER_SNAKE_CASE`, e.g. `CPU_SPIKE` |
| `service` | lowercase kebab-case, e.g. `payment-service` |
| `severity` | `INFO`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` |
| `timestamp` | ISO 8601 UTC ending in `Z` |
| `attributes` | JSON object for event-specific facts; no secrets |

Monitoring and security use the exact same envelope. Examples live in `shared/examples/`. Do not change the meaning of a field or add undocumented top-level fields without group agreement and a schema/documentation update.

## AI request and response

The backend sends `POST ${AI_ENGINE_URL}/api/v1/analyze` with `incident_id`, affected `service`, canonical `events`, `time_window.start/end`, and optional `deployment_info`. The response contains a summary, `probable_causes` with numeric confidence and `evidence_event_ids` present in the request, advisory `recommendations` with a risk label, limitations, and UTC `generated_at`. Schemas: [`analysis-request.schema.json`](shared/schemas/analysis-request.schema.json) and [`analysis-response.schema.json`](shared/schemas/analysis-response.schema.json). The current deterministic response is a placeholder, not a confirmed diagnosis; recovery is never automatic. The backend validates and retains report history; the latest report remains available as `report` in incident detail, with all reports in `analysis_reports`. For local backend processes outside Compose, set `AI_ENGINE_URL=http://localhost:8001`; timeout and maximum response size are configurable with `AI_ENGINE_TIMEOUT_SECONDS` and `AI_ENGINE_MAX_RESPONSE_BYTES`.

## Coding, API, and time conventions

- Python 3.12, type hints, descriptive names, Pydantic validation, business logic outside routes; format with Black or Ruff and lint with Ruff.
- Python files/functions: `snake_case`; classes and React components: `PascalCase`; JSON fields: `snake_case`; event types: `UPPER_SNAKE_CASE`; Docker service IDs: lowercase kebab-case.
- All public backend APIs use `/api/v1/`, exchange JSON, use meaningful status codes, and follow shared schemas. Document every new endpoint.
- Use UTC ISO 8601 timestamps. Do not mix local time with UTC in event data.
- Keep modules independently testable and use environment-based configuration.

## Git and team rules

Use `main` as the stable branch. Member branches: `feature/infrastructure-monitoring`, `feature/security-monitoring`, `feature/ai-investigation`, `feature/backend-dashboard` (backend), and `feature/frontend`. Merge by reviewed pull request and use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`). Keep ownership boundaries; coordinate before changing another module. Never rename/remove agreed API fields or alter their meaning without group agreement. Contract changes require shared schema and docs in the same PR. See [team workflow](docs/team-workflow.md).

## Tests and quality checks

Run module tests from the repository root:

```bash
$env:PYTHONPATH='backend'; pytest backend/tests
$env:PYTHONPATH='ai-engine'; pytest ai-engine/tests
$env:PYTHONPATH='security/src'; pytest security/tests
cd frontend; npm run build
```

For an end-to-end smoke flow with the stack running, send the sample event once using `python scripts/send_sample_event.py`, inspect `GET /api/v1/events`, then copy its `incident_id` and call `POST /api/v1/incidents/{incident_id}/analyze`. A repeat submission intentionally returns `409` for idempotency. To simulate realistic incidents without a monitoring pipeline, run `python scripts/demo_scenarios.py faulty-deployment --analyze` (also `database-outage` and `brute-force`); it uses fresh event IDs on every run, and CI runs the same scenarios end to end. See the individual module READMEs and docs for details.

## Troubleshooting

- **Backend waits for database:** check `docker compose ps` and database health; use `docker compose logs database backend`.
- **Browser shows backend unavailable:** verify port 8000 and `VITE_API_BASE_URL`; browser clients must use `localhost`, and backend CORS allows the default Vite origin.
- **Analysis returns 502:** check AI service health/logs at port 8001 and `AI_ENGINE_URL` from backend's container environment.
- **Event returns 422:** validate required fields, enum values, kebab/snake case, and UTC `Z` timestamp against `shared/schemas/event.schema.json`.
- **Event returns 409:** that `event_id` was already accepted; generate a new ID for a new event, preserve the old ID for a retry.
- **Prometheus target is down:** backend metrics instrumentation is not implemented yet; this is an expected scaffold status.
- **Port is occupied:** change the host-side port mapping in Compose and matching browser configuration.

## Security and secret management

Never commit `.env`, keys, real credentials, customer data, or sensitive authentication details in logs or examples. Local default credentials are for isolated development and must be changed before shared/non-local deployments. Use safe synthetic examples. Restrict network access and add authentication, authorization, TLS, migrations, and secret management before any deployment beyond a local demo. AI suggestions are advisory and must not trigger destructive operations.

## Current implementation status and integration checklist

**Implemented foundation:** FastAPI health/event/incidents/analyze and lifecycle endpoints; schema validation and duplicate rejection; PostgreSQL persistence with SQLite local fallback and Alembic migrations; incident status transitions, history, filtering, and per-service grouping; AI health/analyze with deterministic validated output; API-connected dashboard; sample security sender; Compose services, health checks, volumes, and optional metrics stack; shared schemas and example events.

**Placeholders remaining:** demo app and actual monitoring instrumentation; Fluent Bit transformation into canonical event shape; Grafana dashboards; real security detectors; sophisticated event correlation and root-cause model; authentication/authorization and production hardening. The Prometheus backend target awaits instrumentation.

Before integrating each module:

- [ ] Read and follow the shared event/analysis contracts.
- [ ] Keep service URLs configurable and use Compose service names inside containers.
- [ ] Include module setup/config/input/output/check instructions and sample data.
- [ ] Run the module's checks and send sample data through the backend.
- [ ] Update shared schema and contract docs together for any agreed contract change.
- [ ] Open a reviewed pull request, address feedback, and verify the combined Compose flow.

More detail: [architecture](docs/architecture.md), [integration contracts](docs/integration-contracts.md), [team workflow](docs/team-workflow.md), [infrastructure](infrastructure/README.md), [security](security/README.md).
