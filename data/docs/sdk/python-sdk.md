---
doc_id: sdk/python-sdk
title: Python SDK Guide
version: v2
allowed_roles: [public]
url: /docs/sdk/python-sdk
---

# Python SDK Guide

The official `nimbus-sdk` (`>=2.0.0`, Python 3.10+) provides synchronous and `asyncio` clients built on `httpx` with typed Pydantic v2 models.

## Client Configuration and Timeouts

Configure explicit connection and read timeouts plus automatic retry limits for transient `429` and `502`/`504` responses.

```python
from nimbus import NimbusClient

client = NimbusClient(
    api_key="nb_live_...",
    base_url="https://us-east.api.nimbuscloud.dev",
    timeout=10.0,
    max_retries=3,
)

projects = client.projects.list(limit=50)
```

## Async Streaming

Use `AsyncNimbusClient` for FastAPI or async worker pipelines. Always close the client or use `async with AsyncNimbusClient(...) as client:` to avoid leaking HTTP connection pools.
