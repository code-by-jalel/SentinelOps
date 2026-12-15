# Demo application

`user-service` (:8101) and `payment-service` (:8102): login, role administration, checkout and payments on top of `demo-db`.
Both expose `/health` and `/metrics`, log one JSON object per line and write audit lines (`auth.*`, `net.connection`).
`payment-service` has failure controls: `POST /admin/faults {latency_ms, db_timeout_rate, cpu_burn, hold_connections}`
(`GET` reads, `DELETE` resets). Use the scripts in `scripts/failures/` instead of calling them by hand.
The `/admin/*` endpoints are intentionally unauthenticated and only published on 127.0.0.1.
