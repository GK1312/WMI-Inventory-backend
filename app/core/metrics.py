# Prometheus metric definitions. These are module-level singletons -
# imported once and incremented/observed from middleware and startup.py;
# scraped via the /metrics route registered in app/main.py.
from __future__ import (
    annotations,  # kept for consistency with the rest of app/core; no forward-referenced hints actually needed here
)

from prometheus_client import (  # the three Prometheus metric types used below
    Counter,
    Gauge,
    Histogram,
)

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",  # metric name as it appears in /metrics and in Prometheus/Grafana
    "Total HTTP requests",  # help text shown alongside the metric name
    [
        "method",
        "path",
        "status_code",
    ],  # label dimensions - incremented once per request by app/middleware/metrics.py
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",  # standard Prometheus histogram naming convention (unit suffix "_seconds")
    "HTTP request duration in seconds",
    [
        "method",
        "path",
    ],  # deliberately no status_code label here - keeps histogram bucket cardinality bounded
)

EXTERNAL_SERVICE_UP = Gauge(
    "external_service_up",  # a gauge (not a counter) because it reflects current up/down state, not a running total
    "1 if the dependency answered its health probe, else 0",
    [
        "service"
    ],  # one time series per dependency name ("postgres_primary", "postgres_replica", "redis", "vault"); set in app/core/startup.py
)

# Queue depth, worker utilisation, dead-letter size etc. belong to the
# workers module (backend.txt Module 5/6) and are added when that module
# is scaffolded - they don't exist yet because the workers don't either.
