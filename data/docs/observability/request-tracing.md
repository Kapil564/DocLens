---
doc_id: observability/request-tracing
title: Request Tracing and Prometheus Metrics
version: v2
allowed_roles: [public]
url: /docs/observability/request-tracing
---

# Request Tracing and Prometheus Metrics

Every API request generates a unique `X-Request-Id` UUID and emits OpenTelemetry-compatible spans plus Prometheus histograms.

## Correlating Errors with `request_id`

Include the `X-Request-Id` response header when debugging upstream `ERR_EDGE_504` timeouts or filing support tickets. Structured logs include `request_id`, `org_id`, `route`, `status_code`, and `duration_ms`.

## Prometheus Scrape Endpoint

Self-hosted Enterprise runners expose Prometheus metrics on `:9090/metrics`:

- `nimbus_http_requests_total{route,status}`
- `nimbus_http_request_duration_seconds_bucket`
- `nimbus_webhook_dlq_depth`
- `nimbus_rate_limit_rejections_total`
