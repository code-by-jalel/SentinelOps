# Backend

Member 4 owns this FastAPI integration hub. It validates canonical events, stores events and incident reports, groups high/critical events per active service, and coordinates explicit AI analysis. PostgreSQL is used by Docker Compose; local development defaults to SQLite.

## Database migrations

Alembic is the authoritative schema manager. The application process does not create or upgrade tables. The Docker image runs `alembic upgrade head` before starting Uvicorn, so a fresh `docker compose up` works; set `RUN_MIGRATIONS=0` on the backend service to skip it (for example for the baseline procedure below). If you run the backend outside Docker, apply migrations yourself before starting it. Never use `stamp` on an existing database until its schema has been checked against the migration.

### Local SQLite (PowerShell)

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
$env:PYTHONPATH = 'backend'
$env:DATABASE_URL = 'sqlite:///./sentinelops-dev.db'
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini current
uvicorn app.main:app --reload --app-dir backend
```

The example uses a new SQLite file and is safe for a fresh database. The SQLite path is relative to the current working directory. If you intend to use an existing unversioned database such as `sentinelops.db`, follow the baseline procedure below instead of running `upgrade head` directly.

### Docker Compose PostgreSQL

From the repository root, with Docker Compose available:

```powershell
docker compose up -d --wait database
docker compose run --build --rm --no-deps backend alembic upgrade head
docker compose up --build
```

These commands assume a fresh PostgreSQL database. Compose provides `DATABASE_URL` to the migration command using the `database` service name. PostgreSQL data remains in the named `postgres-data` volume. For an existing volume already stamped at revision `20261210_0001`, run only `alembic upgrade head`. For an unversioned volume, follow the manual baseline procedure below; do not run `upgrade head` directly against existing unversioned tables.

### Existing unversioned databases

Do not run `upgrade head` directly against an unversioned database that already has the `events` and `incidents` tables: the initial migration creates those tables. Make a backup first, then verify that its columns, indexes, and foreign keys match revision `20261210_0001_initial_schema.py`.

For an existing SQLite file, inspect its tables, columns, indexes, and foreign keys and compare them with `20261210_0001_initial_schema.py` before stamping. Do not use `alembic check` at this point: the current model includes Phase 3 additions that are expected to differ from the Phase 2 schema.

```powershell
$env:PYTHONPATH = 'backend'
$env:DATABASE_URL = 'sqlite:///./sentinelops.db'
```

For an existing PostgreSQL volume, inspect the schema using `psql` (for example `docker compose exec database psql -U sentinelops -d sentinelops -c "\d+ incidents"` and `docker compose exec database psql -U sentinelops -d sentinelops -c "\d+ events"`) and compare it with the initial migration. Do not use `alembic check` before stamping the Phase 2 baseline.

```powershell
docker compose up -d --wait database
```

For an existing unversioned database verified against the Phase 2 initial migration, record that baseline explicitly, then apply the lifecycle migration. These commands only update Alembic's version table during `stamp`; `upgrade` adds lifecycle fields/history and does not remove event or incident records. For SQLite:

```powershell
alembic -c backend/alembic.ini stamp 20261210_0001
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini current
```

For PostgreSQL:

```powershell
docker compose run --rm --no-deps backend alembic stamp 20261210_0001
docker compose run --rm --no-deps backend alembic upgrade head
docker compose run --rm --no-deps backend alembic current
```

`stamp` records the migration revision without running DDL. If the schema differs from revision `20261210_0001`, do not stamp; reconcile it with a reviewed migration or a database-specific recovery plan first. Existing databases are never auto-stamped by application startup.

### Creating and reviewing a migration

After changing a SQLAlchemy model:

```powershell
$env:PYTHONPATH = 'backend'
alembic -c backend/alembic.ini revision --autogenerate -m "describe schema change"
```

Review the generated file under `backend/alembic/versions/` carefully; autogenerate is a draft and may not detect every change. Commit the reviewed migration with the model change. Apply it with `alembic -c backend/alembic.ini upgrade head`.

### Inspecting and rolling back

```powershell
alembic -c backend/alembic.ini current
alembic -c backend/alembic.ini history
```

Before rollback, back up the database and inspect the migration's `downgrade()` function. Roll back one revision with:

```powershell
alembic -c backend/alembic.ini downgrade -1
```

The lifecycle migration refuses to downgrade while any incident is outside `ACTIVE` or transition history exists beyond the initial entry. On a safe downgrade it removes lifecycle history/timestamps and restores lowercase `active`; event and incident rows, reports, and event associations remain. After lifecycle transitions, keep this revision applied unless a separately reviewed recovery plan preserves the history. Review and back up the database first.

## Incident lifecycle

Statuses are `ACTIVE`, `ACKNOWLEDGED`, `RESOLVED`, and `REOPENED`. API responses use uppercase values; status request inputs accept either case and are normalized. `started_at` remains the incident creation time. `updated_at`, `acknowledged_at`, `resolved_at`, and `reopened_at` track subsequent changes. The `incident_history` table records each initial status and transition with previous/new status, UTC time, reason, and actor. Actor `api` marks a status request; actor `system` marks ingestion-driven creation or reopening. No authenticated user is implied.

Allowed transitions are `ACTIVE → ACKNOWLEDGED`, `ACTIVE → RESOLVED`, `ACKNOWLEDGED → RESOLVED`, `RESOLVED → REOPENED`, `REOPENED → ACKNOWLEDGED`, and `REOPENED → RESOLVED`. Other transitions return `409`. When a HIGH/CRITICAL event arrives, it is associated with an ACTIVE, ACKNOWLEDGED, or REOPENED incident for that service. If none is open, the most recently resolved incident is reopened and reused; a new incident is created only if that service has no resolved incident. A partial unique index enforces one open incident per service. Lower-severity events shortly before an incident (such as a deployment) are attached as context so the AI engine can see them; the window is `INCIDENT_CONTEXT_LOOKBACK_MINUTES` (default 30, `0` disables). See `docs/integration-contracts.md`. Migration 0002 checks for existing duplicates and stops before schema changes if it finds them.

`PATCH /api/v1/incidents/{incident_id}/status` takes `{"status":"ACKNOWLEDGED","reason":"Investigation started"}`. `POST /api/v1/incidents/{incident_id}/resolve` and `/reopen` take `{"reason":"..."}`. All return the updated incident with its events, report, timestamps, and ordered `status_history`. Unknown incidents return 404, invalid transitions 409, and invalid bodies/statuses 422.

`GET /api/v1/incidents` supports `status`, `service`, `severity`, `limit` (1–500, default 100), and `offset` (default 0). `count` reflects all filtered matches before pagination; severity is derived from associated events.

## AI analysis

The backend alone calls `POST ${AI_ENGINE_URL}/api/v1/analyze`. Compose defaults to `http://ai-engine:8001`, resolved on the `sentinelops` network. For local processes outside Compose, set `$env:AI_ENGINE_URL = 'http://localhost:8001'`; the AI Engine has no PostgreSQL access. `AI_ENGINE_TIMEOUT_SECONDS` defaults to `5`, and `AI_ENGINE_MAX_RESPONSE_BYTES` defaults to `1048576`. The backend uses one asynchronous HTTP client per application process and closes it at shutdown. Timeouts return 504; connection/HTTP failures and invalid or oversized responses return a generic 502 error envelope. Requests are not retried.

Start both services locally from the repository root in separate PowerShell terminals (with dependencies installed):

```powershell
$env:PYTHONPATH = 'ai-engine'
uvicorn app.main:app --port 8001
```

```powershell
$env:PYTHONPATH = 'backend'
$env:DATABASE_URL = 'sqlite:///./sentinelops-dev.db'
$env:AI_ENGINE_URL = 'http://localhost:8001'
uvicorn app.main:app --port 8000
```

Run `POST /api/v1/incidents/{incident_id}/analyze` through the backend after ingesting an event. The request uses canonical incident events and their UTC time window. The response follows `shared/schemas/analysis-response.schema.json`, including `evidence_event_ids`; evidence must belong to that incident. Recommendations remain advisory and are never executed. The current engine returns deterministic demo analysis and does not require external AI credentials or use an LLM.

Validated reports are persisted in `incident_analysis_reports`, ordered by creation time, and returned in incident detail as additive `analysis_reports`. Existing `report` fields continue to represent the latest report for compatibility. Migration `20261213_0003` seeds this history from existing `incidents.report` values; its downgrade refuses when an incident has multiple reports.

## Development and tests

Set the backend environment and run:

```powershell
$env:PYTHONPATH = 'backend'
pytest backend/tests
```

The API and migration tests use isolated temporary SQLite databases. The backend opens sessions with `with SessionLocal()` so sessions close after each service operation. Migrations can also target PostgreSQL through the same `DATABASE_URL` format used in Compose.
