---
doc_id: api/streaming-sse
title: Server-Sent Events (SSE) Streaming
version: v2
allowed_roles: [public]
url: /docs/api/streaming-sse
---

# Server-Sent Events (SSE) Streaming

Long-running generation and log-tailing endpoints stream incremental events over `text/event-stream` (Server-Sent Events) to minimize time-to-first-token (TTFT).

## Event Format

Each SSE frame carries `event:` and `data:` lines terminated by a blank line (`\n\n`).

```text
event: token
data: {"delta": "Hello", "index": 0}

event: sources
data: {"chunk_ids": ["auth/rbac#0", "auth/api-keys#1"]}

event: done
data: {"request_id": "req_91af2", "usage": {"input_tokens": 312, "output_tokens": 84}}
```

## Keepalive Heartbeats and Reconnection

The server emits `: keepalive\n\n` comments every 15 seconds to prevent idle proxy disconnects. Clients should pass `Last-Event-ID` on reconnect to resume missed frames within a 60-second replay buffer.
