from prometheus_client import Counter, Histogram, Gauge, CollectorRegistry

REGISTRY = CollectorRegistry(auto_describe=True)

http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
    registry=REGISTRY,
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "endpoint"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 1.0, 2.5],
    registry=REGISTRY,
)

transactions_submitted_total = Counter(
    "transactions_submitted_total",
    "Total transactions submitted",
    ["merchant_id", "status"],
    registry=REGISTRY,
)

scoring_latency_seconds = Histogram(
    "scoring_latency_seconds",
    "Scoring service call latency",
    buckets=[0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25],
    registry=REGISTRY,
)

scoring_fallback_total = Counter(
    "scoring_fallback_total",
    "Times circuit breaker triggered fallback",
    registry=REGISTRY,
)

kafka_publish_total = Counter(
    "kafka_publish_total",
    "Kafka messages published",
    ["topic", "status"],
    registry=REGISTRY,
)

active_websocket_connections = Gauge(
    "active_websocket_connections",
    "Current open WebSocket connections",
    registry=REGISTRY,
)
