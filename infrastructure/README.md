# Infrastructure (Member 1)

The demo company that we break on purpose, and everything that watches it. Full guide: [`docs/infrastructure.md`](../docs/infrastructure.md). Demo script: [`docs/demo.md`](../docs/demo.md).

```
demo-app/       user-service, payment-service (FastAPI, Prometheus metrics, JSON logs, fault injection)
demo-db/        init.sql of the demo company's own PostgreSQL (not the SentinelOps database)
monitoring/     prometheus.yml, alert_rules.yml, Grafana provisioning + dashboard
alertmanager/   routes alerts to the alert-adapter
logging/        Fluent Bit config (container logs -> log-adapter and audit-logs/)
alert-adapter/  Alertmanager webhook -> event -> POST /api/v1/events
log-adapter/    log patterns (database timeouts, ...) -> event -> POST /api/v1/events
common/         shared code of the adapters and demo services
```

Start everything: `docker compose --profile observability up -d --build` (from the repo root).
