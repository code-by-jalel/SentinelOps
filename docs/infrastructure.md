# Infrastructure (Member 1)

The demo company ("a company whose application breaks"), the monitoring around it, and the adapters that turn
alerts and logs into SentinelOps **events** (`shared/schemas/event.schema.json`, `POST /api/v1/events`).

## 1. Start / stop

Docker Compose **2.x** (`docker compose version`). Everything of this module is in the `observability` profile, so the
normal `docker compose up` of the other modules is unchanged.

```bash
cp .env.example .env                                      # once
docker compose --profile observability up -d --build      # SentinelOps + demo company + monitoring
docker compose --profile observability ps                 # wait until everything is "healthy"
docker compose --profile observability down               # stop (add -v to wipe all data)
```

| URL | What |
|---|---|
| http://localhost:3001 | Grafana (anonymous viewer; `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` to edit); dashboard "AI SRE - Infrastructure overview" is the home page |
| http://localhost:9090 / :9093 | Prometheus (`/alerts`, `/targets`) / Alertmanager |
| http://localhost:8101 / :8102 | user-service / payment-service (`/health`, `/metrics`) |
| http://localhost:8201 / :8202 | alert-adapter / log-adapter (`/health`) |
| localhost:5433 | the demo company's database `demo-db` (user/password/db: `demo`) |

Ports of this module are published on `127.0.0.1` only (the demo services have unauthenticated `/admin/*` endpoints on purpose).
Container names are fixed, so two copies of the stack cannot run on one machine.

## 2. How events are produced

```
user-service ─► payment-service ─► demo-db
   │ JSON logs       │ JSON logs
   ▼                 ▼
Fluent Bit ─► log-adapter ─────────────► POST /api/v1/events   (DATABASE_TIMEOUT, DATABASE_CONNECTION_ERROR, UPSTREAM_REQUEST_FAILURE)
   └─► infrastructure/audit-logs/audit.log   (auth.* and net.* lines for the security module)
/metrics ─► Prometheus ─► Alertmanager ─► alert-adapter ─► POST /api/v1/events   (CPU_SPIKE, LATENCY_SPIKE, ...)
scripts/deploy.sh ───────────────────────► POST /api/v1/events   (DEPLOYMENT_COMPLETED)
```

Every event is validated against the real `shared/schemas/event.schema.json` (mounted into the adapters) before it is sent;
an event that cannot be made valid is logged and dropped. `409` from the backend (duplicate `event_id`) counts as delivered:
the same alert always gets the same `event_id`. The adapters keep retrying and never crash if the backend is down.

| Producer | `event_type` | `source` | `attributes` |
|---|---|---|---|
| alert HighCPU (> 80 % for 20 s) | `CPU_SPIKE` | monitoring | `cpu_usage` |
| alert HighMemory (> 85 % of 256 MiB) | `MEMORY_HIGH` | monitoring | `memory_usage` |
| alert HighLatency (p95 > 2 s for 10 s) | `LATENCY_SPIKE` | monitoring | `p95_latency_ms` |
| alert HighErrorRate (5xx > 5 % for 10 s) | `HTTP_ERROR_RATE` | monitoring | `error_rate_percent` |
| alert ContainerDown (10 s) | `SERVICE_DOWN` | monitoring | `container` |
| alerts ContainerRestarted / RestartLoop | `CONTAINER_RESTART` | monitoring | `container`, `restart_count` |
| alert DbConnectionsHigh (> 80 % of 30) | `DB_CONNECTIONS_HIGH` | monitoring | `active_connections`, `max_connections` |
| ≥ 5 "Database timeout" lines in 30 s | `DATABASE_TIMEOUT` | application | `timeout_count`, `window_seconds`, `sample_logs` |
| ≥ 3 "Database connection failed" in 30 s | `DATABASE_CONNECTION_ERROR` | application | `pattern`, `count`, `window_seconds` |
| ≥ 5 "payment-service request failed" (user-service) | `UPSTREAM_REQUEST_FAILURE` | application | `pattern`, `count`, `window_seconds` |
| `scripts/deploy.sh` | `DEPLOYMENT_COMPLETED` | deployment | `version`, `previous_version` |

The names in the first column of event types are the ones `ai-engine/app/correlation.py` knows. `DB_CONNECTIONS_HIGH`,
`CONTAINER_RESTART` and `UPSTREAM_REQUEST_FAILURE` are not in the AI rules yet: the AI shows them as unclassified evidence.
Services are `user-service`, `payment-service`, `demo-db`.

Log rules wait 5 s after the threshold is reached (so the count is representative) and then stay quiet for 60 s per
service. Tunable: `LOG_WINDOW_SECONDS`, `DB_TIMEOUT_THRESHOLD`, `DB_CONNECTION_THRESHOLD`, `UPSTREAM_THRESHOLD`, `LOG_EMIT_DELAY`, `LOG_COOLDOWN`.
`30` (max connections) and `268435456` (memory limit) are written into `alert_rules.yml`: change them together with the compose file.

## 3. Things the rest of the team must know

1. **Incidents.** The backend only attaches `HIGH`/`CRITICAL` events to an incident, and groups them **per service**.
   So the demo deployment is sent as `HIGH` (`DEPLOY_SEVERITY`), otherwise the AI would never see it. This is a workaround:
   a real deployment is `INFO`. Suggestion for the backend owner: attach lower-severity events of the same service to the open incident.
2. **One incident per service.** The cascade creates an incident for `payment-service` and another for `user-service` (its latency symptom).
   The report for the demo is the `payment-service` one.
3. **Analysis is on demand** (`POST /api/v1/incidents/{id}/analyze`); `scripts/demo/run_demo.sh` calls it and times it.
4. **No recovery event exists.** `rollback.sh` resolves open incidents via `POST /incidents/{id}/resolve`. A resolved incident is
   *reopened* by the next `HIGH` event of that service, with its old events: for a clean demo, start from `docker compose ... down -v`.
5. **No heartbeat endpoint exists** in the backend, so none is sent.

### Audit lines for the security module (Member 2)

One JSON object per line on stdout; Fluent Bit copies every record whose `event` starts with `auth.` or `net.` to
`infrastructure/audit-logs/audit.log` (mount it read-only: `./infrastructure/audit-logs:/audit:ro`).

```json
{"ts":"2026-12-12T14:01:04.512Z","level":"WARNING","service":"user-service","msg":"login failed","event":"auth.login_failed","user":"bob","source_ip":"192.0.2.10","reason":"bad_password"}
{"ts":"...","level":"INFO","service":"user-service","msg":"login ok","event":"auth.login_success","user":"alice","source_ip":"192.0.2.11","role":"user"}
{"ts":"...","level":"WARNING","service":"user-service","msg":"role changed","event":"auth.role_changed","user":"bob","old_role":"user","new_role":"admin","changed_by":"mallory","source_ip":"127.0.0.1"}
{"ts":"...","level":"WARNING","service":"user-service","msg":"user created","event":"auth.user_created","user":"eve","role":"admin","created_by":"bob","source_ip":"127.0.0.1"}
{"ts":"...","level":"WARNING","service":"payment-service","msg":"outbound connection","event":"net.connection","direction":"outbound","destination_ip":"203.0.113.50","destination_port":443,"simulated":true}
```

`source_ip` is the `X-Forwarded-For` header if valid (demo feature so scripts can pretend to be other clients), else the TCP peer.
`scripts/generate_traffic.py` uses alice `192.0.2.11`, bob `.12`, carol `.13` and **never** fails a login, so normal traffic must give zero security events.
Trigger lines by hand: `POST :8101/login`, `POST :8101/admin/role {username,new_role,changed_by}`,
`POST :8101/admin/users {username,password,role,created_by}`, `POST :8102/admin/outbound {destination_ip,destination_port}`.
Demo users: alice / bob / carol / admin, password `<name>-pass`.

## 4. Failures

Run from the repo root in **Git Bash or WSL** on Windows (needs bash, curl, python3; Docker for crash/db scripts). All are safe to run twice.

| Script | Effect | Event(s), typical delay |
|---|---|---|
| `scripts/failures/cpu_burn.sh [pct]` | payment-service burns CPU | `CPU_SPIKE` ~30 s |
| `scripts/failures/slow_payment.sh [ms]` | payments take longer | `LATENCY_SPIKE` on payment- and user-service ~35 s (needs traffic) |
| `scripts/failures/db_timeouts.sh [rate]` | share of payments hit a DB timeout, then retry | `DATABASE_TIMEOUT` ~15 s (needs traffic) |
| `scripts/failures/db_connections.sh [n]` | holds n of 30 DB connections | `DB_CONNECTIONS_HIGH` |
| `scripts/failures/stop_db.sh` | stops demo-db | `SERVICE_DOWN` demo-db, `DATABASE_CONNECTION_ERROR`, `HTTP_ERROR_RATE` |
| `scripts/failures/crash_container.sh <name> [--stay-down]` | kill (Docker restarts it) or stop | `SERVICE_DOWN`, then `CONTAINER_RESTART` |
| `scripts/failures/restart_loop.sh <name> [n] [pause]` | repeated kills | `CONTAINER_RESTART` (HIGH when ≥ 3 in 2 min) |
| `scripts/failures/reset_faults.sh` | undo everything, start stopped containers | |
| `scripts/deploy.sh <service> <version> [--severity S]` | announce a deployment, set version, Grafana marker | `DEPLOYMENT_COMPLETED` |

Traffic: `scripts/traffic.sh start|stop|status`. Without requests there is no latency, error or timeout. Faults live in memory of
payment-service (a restart clears them).

## 5. Replay fallback

```bash
python scripts/replay_events.py scripts/replays/faulty_deployment.json [--speed 4] [--dry-run]
python scripts/record_events.py --since 10m --out scripts/replays/my_run.json   # records GET /api/v1/events
```
Replays keep the gaps between events, rebase timestamps to now and use fresh `event_id`s. `database_down.json` is a second scenario.

## 6. Tests

```bash
pip install -r infrastructure/alert-adapter/requirements.txt pytest httpx pyyaml
pytest -c infrastructure/pytest.ini infrastructure scripts
```
They validate every produced event against the real `shared/schemas/event.schema.json`; one test fails if a rule in
`alert_rules.yml` drifts from what the alert-adapter can turn into a valid event.

## 7. Troubleshooting

* **No events on a second run:** an alert from the previous run was still firing, so Alertmanager did not notify again. Use `scripts/demo/reset_demo.sh` (it waits until nothing fires).
* **`bad interpreter` in a script:** Windows line endings; `.gitattributes` forces LF, re-clone with `git config core.autocrlf false`.
* **cAdvisor empty on Docker Desktop:** only the optional "Container CPU" panel and demo-db *restart* detection use it.
* **Fluent Bit sends nothing:** it reads `/var/lib/docker/containers`; check `docker compose logs fluent-bit`.
