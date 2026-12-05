---
doc_id: webhooks/overview-signatures
title: Webhooks and Signature Verification
version: v2
allowed_roles: [public]
url: /docs/webhooks/overview-signatures
---

# Webhooks and Signature Verification

NimbusCloud delivers real-time event notifications over HTTPS `POST` requests with an HMAC-SHA256 cryptographic signature so your receiver can verify authenticity and prevent replay attacks.

## Verifying the `X-Nimbus-Signature` Header

The `X-Nimbus-Signature` header has the format `t=<unix_timestamp>,v1=<hex_hmac>`. Compute the HMAC-SHA256 over `f"{timestamp}.{raw_request_body}"` using your webhook signing secret (`whsec_...`) and compare using constant-time equality.

```python
import hmac, hashlib, time

def verify_webhook(raw_body: bytes, header: str, secret: str, tolerance_s: int = 300) -> bool:
    parts = dict(item.split("=", 1) for item in header.split(","))
    ts = int(parts["t"])
    if abs(time.time() - ts) > tolerance_s:
        return False
    signed_payload = f"{ts}.".encode() + raw_body
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])
```

## Delivery Retries and Dead Letter Queue

Webhook endpoints must respond with HTTP `2xx` within **5 seconds**. Non-2xx responses or timeouts (`ERR_WEBHOOK_502`) trigger retries at `1m`, `5m`, `30m`, `2h`, and `12h`. After 5 failed attempts, events move to the **Dead Letter Queue (DLQ)** for manual replay via `nimbus webhooks replay`.
