# Demo runbook (Member 1 is demo director)

Goal: break the demo company on purpose and let SentinelOps explain what happened. Target: from the deployment to the AI report in about 60 s.

## Before the audience arrives
1. `docker compose --profile observability up -d --build`; wait until `docker compose --profile observability ps` shows everything healthy.
2. For an empty platform: `docker compose --profile observability down -v` first, then up again.
3. `scripts/demo/reset_demo.sh` (resolves old incidents, waits until no alerts fire).
4. Open the dashboard (http://localhost:5173), Grafana (http://localhost:3001) and a terminal at the repo root.
5. Fallback ready: `scripts/replays/faulty_deployment.json`, backup video.

## Scenario 1: faulty deployment (main demo)
Say: "A company ships version 2.0 of its payment service. Watch what the platform sees."

| Step | Command | What the audience sees |
|---|---|---|
| 1 | `scripts/demo/faulty_deployment.sh` | Grafana: deployment marker, CPU and latency climb; the dashboard shows an incident for payment-service |
| 2 | wait ~40 s | timeline fills: deployment, database timeouts, latency (payment + user service), CPU |
| 3 | click "Analyze" (or `POST /api/v1/incidents/<id>/analyze`) | AI report: top hypothesis "a recent deployment may have introduced a regression", evidence, recommendations |
| 4 | `scripts/demo/rollback.sh` | v1.9 restored, metrics normal, incidents resolved |

Rehearsal with timings in one command: `scripts/demo/run_demo.sh [--rollback]` (exits non-zero if the analysis failed).

## Other scenarios
* Database down: `scripts/failures/stop_db.sh`; recover with `scripts/failures/reset_faults.sh`.
* Crash / restart loop: `scripts/failures/crash_container.sh payment-service`, `scripts/failures/restart_loop.sh payment-service`.
* Brute force: Member 2's script. Run scenario 1 first: the report must not mention security.

## Between runs
`scripts/demo/reset_demo.sh`, always (otherwise alerts that are still firing will not notify again).

## If something breaks on stage
1. `docker compose --profile observability restart <service>` or `scripts/demo/reset_demo.sh`.
2. Infra dead, platform alive: `python scripts/replay_events.py scripts/replays/faulty_deployment.json`.
3. LLM or Wi-Fi down: the deterministic engine still works; last resort: the backup video.

## Timings to record on rehearsal day
| Run | fault→all events | fault→report | OK? |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
