---
doc_id: sdk/typescript-sdk
title: TypeScript SDK and Next.js Integration
version: v2
allowed_roles: [public]
url: /docs/sdk/typescript-sdk
---

# TypeScript SDK and Next.js Integration

`@nimbuscloud/sdk` ships zero-dependency ESM and CJS bundles compatible with Node.js 20+, Next.js App Router Server Components, and Edge runtimes.

## Usage in Next.js Route Handlers

Keep `NIMBUS_API_KEY` strictly on the server; never expose `nb_live_` keys via `NEXT_PUBLIC_` variables.

```ts
import { NimbusClient } from '@nimbuscloud/sdk';

const nimbus = new NimbusClient({
  apiKey: process.env.NIMBUS_API_KEY!,
  region: 'us-east-1',
});

export async function GET() {
  const res = await nimbus.projects.list({ limit: 20 });
  return Response.json(res);
}
```

## Automatic Idempotency

All `create` and `trigger` methods automatically attach a UUID v4 `Idempotency-Key` header unless overridden in `requestOptions`.
