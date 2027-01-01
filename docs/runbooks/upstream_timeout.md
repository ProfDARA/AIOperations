# Upstream request timeout / network dependency

## Symptoms
UpstreamTimeout, gateway timeout, connection timed out, high latency_ms, error_rate spike, upstream dependency unavailable.

## Read-only verification
- Inspect request latency, DNS resolution and upstream health checks.
- Compare ingress, load-balancer, endpoint and service routing events.
- Correlate onset with network policy or deployment changes; correlation is not causation.
- Seek authorization before changing firewall, retries, routing or timeout values.
