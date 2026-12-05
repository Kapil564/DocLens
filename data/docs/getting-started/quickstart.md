---
doc_id: getting-started/quickstart
title: Quickstart Guide
version: v2
allowed_roles: [public]
url: /docs/getting-started/quickstart
---

# Quickstart Guide

Welcome to the NimbusCloud Platform API. This guide walks you through creating a workspace, generating an API key, and executing your first authenticated request in under five minutes.

## Prerequisites

Before starting, ensure you have the following installed:
- Node.js 20+ or Python 3.12+
- A verified NimbusCloud developer account
- `nimbus-cli` version `2.4.0` or newer

## Create Your First API Key

Navigate to **Settings > Developer > API Keys** in the NimbusCloud console and click **Generate Key**. Keys created for production environments start with the prefix `nb_live_` while sandbox keys start with `nb_test_`.

Store the key in your environment as `NIMBUS_API_KEY`. Never commit API keys to source control.

```bash
export NIMBUS_API_KEY="nb_test_9f8a7b6c5d4e3f2a"
curl -s https://api.nimbuscloud.dev/v2/projects \
  -H "Authorization: Bearer $NIMBUS_API_KEY"
```

## SDK Installation

Install the official Python or TypeScript SDK to get automatic retries, idempotency headers, and typed responses.

| Language | Package Name | Minimum Runtime | Install Command |
|---|---|---|---|
| Python | `nimbus-sdk` | Python 3.10+ | `pip install nimbus-sdk` |
| TypeScript | `@nimbuscloud/sdk` | Node.js 20+ | `npm install @nimbuscloud/sdk` |
| Go | `github.com/nimbuscloud/nimbus-go` | Go 1.22+ | `go get github.com/nimbuscloud/nimbus-go` |

## Verify Connectivity

Run `nimbus doctor` from your terminal to validate TLS certificates, DNS resolution, and token expiry against the nearest regional edge gateway.
