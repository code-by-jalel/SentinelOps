# SentinelOps AI investigation engine

Member 3 owns this independent FastAPI service. This implementation replaces the original first-severe-event placeholder with two investigation modes. The default local mode provides explainable deterministic correlation and ranked hypotheses without credentials. The opt-in Gemini mode uses Gemini as the structured incident analyst while local code anonymizes inputs, validates evidence and output, and provides a deterministic fallback.

## Run and test

From the repository root, using the existing Compose configuration:

```sh
docker compose up --build ai-engine
```

Or use Python 3.12 (the existing Docker image uses 3.12):

```sh
python -m pip install -r ai-engine/requirements.txt
python -m uvicorn app.main:app --app-dir ai-engine --host 127.0.0.1 --port 8001
```

API documentation: http://localhost:8001/docs. Health: `/health`. Prometheus metrics: `/metrics`. The existing `POST /api/v1/analyze` contract is unchanged; the backend continues to call `http://ai-engine:8001/api/v1/analyze` and can persist the returned report without any integration changes.

Linux/macOS tests and benchmark:

```sh
PYTHONPATH=ai-engine python -m pytest -q ai-engine/tests
PYTHONPATH=ai-engine python ai-engine/benchmarks/benchmark.py
```

Windows PowerShell:

```powershell
$env:PYTHONPATH = 'ai-engine'
python -m pytest -q ai-engine/tests
python ai-engine/benchmarks/benchmark.py
```

Optional statement coverage: install `pytest-cov` in the development environment, then append `--cov=app --cov-report=term-missing` to the pytest command. Tests use mocked Gemini HTTP calls; a valid API key and a supported model are required for a live smoke test.

## Architecture

```mermaid
flowchart TD
    A[Existing backend sends incident and canonical events] --> B[Validate shared schemas and semantic constraints]
    B --> C[Filter affected service and investigation window; deduplicate and sort]
    C --> D[Correlate recognized event types and chronological patterns]
    D --> E[Build deterministic fallback report]
    E --> F{Gemini explicitly enabled and in-scope evidence available?}
    F -->|No| H[Validate local report and evidence IDs]
    F -->|Yes| G[Send anonymized event metadata; request structured investigation]
    G -->|Valid response| H2[Map aliases to evidence IDs and validate Gemini report]
    G -->|Failure or invalid response| H[Use deterministic fallback]
    H2 --> I
    H --> I[Return existing analysis response schema]
```

| Module | Responsibility |
| --- | --- |
| `app/main.py` | HTTP endpoints, semantic validation, bounded provider orchestration, response validation |
| `app/correlation.py` | Event filtering, chronological correlation, evidence selection, heuristic ranking |
| `app/analyzer.py` | Construct a report and safe advisory recommendations |
| `app/services/gemini_provider.py` | Privacy-first Gemini structured investigation, alias mapping, short deadline and output validation |
| `app/services/provider.py` | Provider-independent local and hosted analysis interfaces/factory |
| `app/metrics.py` | Process-local, thread-safe Prometheus counters and histogram |
| `app/schemas.py` | Existing Pydantic data models (unchanged) |
| `tests/` | Original API regression tests and new investigation/security/provider tests |
| `benchmarks/benchmark.py` | Offline scenario correctness and sequential latency benchmark |

Technologies: Python, FastAPI, Uvicorn, Pydantic, JSON Schema Draft 2020-12, HTTPX, pytest, Docker, Prometheus-compatible exposition format and optional Gemini API. Existing pinned requirements are unchanged. No scikit-learn, vector database, agent framework, or extra infrastructure is necessary for this iteration.

## How local fallback ranking works

The request already contains detected events, so this engine does not perform live monitoring or raw time-series anomaly detection. It validates the existing schemas, requires a timezone-aware ordered time window, caps the number of events at 2,000, rejects conflicting duplicate IDs and ignores identical duplicates. Only events in the requested service and inclusive time window are considered. Explicitly different environments are not combined in the same correlation. Unknown environments provide weaker contextual assurance; this implementation does not discover dependencies across services.

The rules recognize CPU, memory/OOM, database, availability/HTTP/latency, failed login burst, privilege change and unexpected network activity. Unknown severe events produce a low-ranked, nonspecific investigation candidate. Informational-only or empty evidence yields no probable causes. A deployment must strictly precede a high/critical operational symptom within 30 minutes. A single associated symptom provides weak support; at least two different operational categories provide stronger support. Security alerts are not attributed to deployments by these rules. A database event followed by CPU or availability degradation can corroborate a database hypothesis; retry behavior is not assumed to be observed.

For a candidate with selected evidence E:

```
score = min(0.95, base + max(severity_weight(E))
                   + min(0.10, 0.025 * (len(E) - 1)) + correlation_bonus)
```

Scores are rounded to three decimals, sorted descending, and reported in the existing `confidence` field. Base weights are 0.36 for database, memory, authentication, privilege and network; 0.26 for CPU/availability; 0.08 for unknown alerts. Deployment base is 0.18 for a single category or 0.40 for multiple categories, with bonuses 0.02/0.14 respectively. Database downstream corroboration adds 0.06. Severity weights: INFO 0, LOW 0.05, MEDIUM 0.12, HIGH 0.20, CRITICAL 0.25. At most 12 evidence events per hypothesis and five hypotheses per report. These are deliberately transparent, initial heuristic scores **not calibrated probabilities**; repeated observations do not necessarily constitute independent evidence. Tune weights and time windows against independently labeled real incidents before production.

Example: `DEPLOYMENT_COMPLETED` (INFO) followed by `DATABASE_TIMEOUT` (CRITICAL) and `CPU_SPIKE` (HIGH) gives deployment score 0.84; a database hypothesis with later CPU corroboration scores 0.695. If CPU preceded the database error, the database candidate would not receive that downstream bonus. The deployment is a hypothesis, not proof. Recommendations ask an operator to verify evidence; no rollback or shell command is executed.

## Optional Gemini integration

Default: `AI_PROVIDER=local`. To opt in, set `GEMINI_API_KEY` and `GEMINI_MODEL` to a valid key and model ID available to your account; never commit keys. Then use the module-only overlay from the repository root:

```sh
docker compose -f docker-compose.yml -f ai-engine/compose.gemini.yml up --build ai-engine
```

To run the entire existing stack with Gemini, remove the final `ai-engine` argument. For native Python, set `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, `GEMINI_MODEL` and optionally `GEMINI_TIMEOUT_SECONDS` in your shell before starting Uvicorn. The Gemini deadline defaults to 8 seconds; the Gemini overlay raises the backend call limit to 10 seconds through `AI_ENGINE_TIMEOUT_SECONDS` (the backend default without the overlay is 5 seconds, which is too short for Gemini). These values leave bounded integration margin around the observed live response while remaining configurable. Model selection is intentionally configurable, not hardcoded. The provider uses HTTPS, HTTPX, the `generateContent` API and a structured JSON response.

Gemini receives only canonical event type, source, severity, relative time offset, and anonymous evidence/environment aliases. It does not receive raw messages, attributes, real event IDs, service names, hostnames, IPs, trace IDs, deployment metadata or exact timestamps. The API key is sent only in the authentication header. Gemini generates the summary, probable causes, ranking scores and advisory recommendations. Local code maps returned aliases to real evidence IDs and rejects unknown or duplicate aliases, malformed JSON, invalid scores, invalid risk values, oversized results and schema violations.

An LLM can still hallucinate, so Gemini reports are explicitly marked unverified and recommendations are never executed. If credentials, configuration, HTTP requests, rate limits, deadlines, incomplete output, invented evidence or validation fail, the validated deterministic report is returned instead. No external call is made for an investigation with no in-scope events. No live provider execution was possible in the offline test environment.

## Metrics and evaluation

`GET /metrics` exposes:

- `sentinelops_ai_requests_total{status="success|invalid|error"}`: completed analysis attempts, including validation failures.
- `sentinelops_ai_provider_total{outcome="local|gemini|fallback|skipped"}`: analysis provider outcomes after valid input.
- `sentinelops_ai_analysis_duration_seconds`: histogram of API analysis latency (seconds), including validation and optional model time.
- `sentinelops_ai_events_total`: event count from successfully validated requests, including duplicates before filtering.

PromQL examples (when the infrastructure owner adds this endpoint as a scrape target):

```promql
histogram_quantile(0.95, sum by (le) (rate(sentinelops_ai_analysis_duration_seconds_bucket[5m])))
sum(rate(sentinelops_ai_requests_total{status="success"}[5m]))
sum(rate(sentinelops_ai_provider_total{outcome="fallback"}[5m]))
```

Metrics reset on process restart and are per process. No high-cardinality identifiers or credentials are used as labels. The project's Prometheus configuration is deliberately not changed.

Benchmark measures p50, p95, mean and maximum latency for 25 sequential runs per size; three API warmups precede each size. It compares the core investigation function with the in-process FastAPI HTTP test client, including schema checks, serialization and middleware. It also evaluates top-1 matching of 14 hand-labeled synthetic scenarios and whether all referenced evidence IDs are valid. This is a regression benchmark, not generalization accuracy, production throughput, concurrent-load testing, or end-to-end network latency. Use independently labeled incident histories for top-k accuracy, false positive rate, MRR, and calibrated confidence evaluation later.

## Limitations and integration boundaries

- The existing backend gathers incident-associated events and sets the window from those events. If an informational deployment or an upstream database event never reaches the incident request, this engine cannot discover it. Work with the backend/monitoring owners to supply appropriate context; no other modules were changed here.
- `deployment_info` is not trusted as evidence without a corresponding canonical event; the shared request and response schema remain unchanged.
- No live metrics collector, raw log parser, historical time-series ML, cross-service dependency graph, RAG, autonomous remediation or agent tool loop is implemented. Local mode uses expert-system-style rules and scoring; optional Gemini mode uses a pretrained generative model to produce the structured investigation.
- The API is still the project's development service, not an authenticated internet-facing endpoint. Before production, agree and enforce a request-byte limit (the shared schema currently permits unbounded event `attributes`), then apply access controls, privacy review, external-provider budget limits and load tests.
- The benchmark and tests can run offline. Docker deployment, the exact pinned dependency environment and live Gemini must also be checked in the target environment before release.
