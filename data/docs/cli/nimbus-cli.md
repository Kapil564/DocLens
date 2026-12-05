---
doc_id: cli/nimbus-cli
title: Nimbus CLI Reference
version: v2
allowed_roles: [public]
url: /docs/cli/nimbus-cli
---

# Nimbus CLI Reference

The `nimbus` CLI (`v2.4+`) manages deployments, environment promotions, secret sync, and local tunnel debugging.

## Installation and Upgrade

```bash
npm install -g @nimbuscloud/cli
nimbus --version
```

Authenticate interactively using `nimbus login` (opens OAuth2 PKCE browser flow) or headlessly in CI/CD by setting `NIMBUS_API_KEY`.

## Core Commands

### `nimbus deploy`
Packages the current workspace, validates `nimbus.yaml`, and creates an immutable deployment. Use `--env production` to target production and `--wait` to stream build logs until healthy.

### `nimbus logs --follow`
Streams live structured JSON logs from active containers. Filter by severity with `--level error` or trace ID with `--request-id <uuid>`.

### `nimbus doctor`
Runs local diagnostics checking TLS root store, DNS reachability to `api.nimbuscloud.dev`, clock drift, and active credential scopes.

### `nimbus webhooks replay`
Replays failed webhook deliveries from the Dead Letter Queue by event ID or time range (`--since 2h`).
