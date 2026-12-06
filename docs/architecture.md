# Architecture

SentinelOps starts as a small REST-based system with one trusted coordination point: the backend. Monitoring, security, application, and deployment producers submit the same versioned event envelope. The backend validates events against `shared/schemas/event.schema.json`, stores the original JSON in PostgreSQL, deduplicates by `event_id`, and opens an active per-service incident for HIGH or CRITICAL events. This grouping rule is intentionally simple and replaceable.

Only the backend reads or writes the database. On explicit analysis request, it collects the incident's events and time window, calls the AI Engine at `AI_ENGINE_URL`, validates and stores its report, and returns that report. The AI engine is provider-independent today: a deterministic placeholder creates evidence-linked hypotheses and advisory actions without requiring credentials. The frontend reads backend REST endpoints only.

All containers join the `sentinelops` bridge network. Containers call services by Compose service name (`database`, `backend`, `ai-engine`). The user's browser calls the published backend at `http://localhost:8000/api/v1`, configured by `VITE_API_BASE_URL`. PostgreSQL is internal only. Prometheus and Grafana start with the `observability` profile; Fluent Bit and the monitored demo service are documented integration points, not running services yet.

```mermaid
flowchart LR
  M[Monitoring module] -->|POST event JSON| B[FastAPI backend]
  S[Security module] -->|POST event JSON| B
  B -->|validate, group, store| D[(PostgreSQL)]
  B -->|POST analysis request| A[AI Engine]
  A -->|structured hypotheses| B
  F[React dashboard] <-->|REST JSON| B
  P[Prometheus] -. scrape .-> B
  G[Grafana] -. query .-> P
```

```mermaid
sequenceDiagram
  participant M as Monitoring/Security
  participant B as Backend
  participant D as PostgreSQL
  participant A as AI Engine
  participant F as Frontend
  M->>B: POST /api/v1/events (canonical event)
  B->>B: Validate schema and check event_id
  B->>D: Store event; associate active incident
  B-->>M: 202 accepted + incident_id
  F->>B: GET /api/v1/incidents
  B-->>F: Incident list
  F->>B: POST /api/v1/incidents/{id}/analyze
  B->>D: Load incident events
  B->>A: POST /api/v1/analyze
  A-->>B: Evidence-linked analysis report
  B->>D: Store report
  B-->>F: Analysis report
```

## Ownership

| Member | Module and directory | Next implementation work |
|---|---|---|
| 1 | Infrastructure, `infrastructure/` | Demo app, metrics, log parsing, dashboards, failure simulation, event sender |
| 2 | Security, `security/` | Detectors for failed logins, privilege changes, and unexpected connections |
| 3 | AI investigation, `ai-engine/` | Correlation/ranking strategy and provider adapters while preserving evidence links |
| 4 | Backend/dashboard/integration, `backend/`, `frontend/` | Migrations, auth, richer incident lifecycle, dashboard workflows, integration review |
