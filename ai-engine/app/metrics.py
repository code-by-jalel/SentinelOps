"""Small process-local Prometheus exporter; no extra dependency or sensitive labels."""
from collections import Counter
from threading import Lock

BUCKETS = (.005, .01, .025, .05, .1, .25, .5, 1, 2, 3, 5)


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.requests = Counter()
        self.providers = Counter()
        self.buckets = Counter()
        self.total = 0.0
        self.count = 0
        self.events = 0

    def observe(self, status: str, elapsed: float, events: int = 0):
        with self.lock:
            self.requests[status] += 1
            self.count += 1
            self.total += elapsed
            self.events += events
            for bound in BUCKETS:
                if elapsed <= bound:
                    self.buckets[bound] += 1

    def provider(self, outcome: str):
        with self.lock:
            self.providers[outcome] += 1

    def render(self) -> str:
        with self.lock:
            lines = ["# TYPE sentinelops_ai_requests_total counter"]
            lines += [f'sentinelops_ai_requests_total{{status="{k}"}} {self.requests[k]}' for k in ("success", "invalid", "error")]
            lines += ["# TYPE sentinelops_ai_provider_total counter"]
            lines += [f'sentinelops_ai_provider_total{{outcome="{k}"}} {self.providers[k]}' for k in ("local", "gemini", "fallback", "skipped")]
            lines += ["# TYPE sentinelops_ai_analysis_duration_seconds histogram"]
            lines += [f'sentinelops_ai_analysis_duration_seconds_bucket{{le="{b:g}"}} {self.buckets[b]}' for b in BUCKETS]
            lines += [f'sentinelops_ai_analysis_duration_seconds_bucket{{le="+Inf"}} {self.count}', f"sentinelops_ai_analysis_duration_seconds_count {self.count}", f"sentinelops_ai_analysis_duration_seconds_sum {self.total:.9f}", "# TYPE sentinelops_ai_events_total counter", f"sentinelops_ai_events_total {self.events}"]
            return "\n".join(lines) + "\n"


metrics = Metrics()
