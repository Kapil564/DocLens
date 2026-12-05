---
doc_id: networking/custom-domains-mtls
title: Custom Domains and Mutual TLS (mTLS)
version: v2
allowed_roles: [public]
url: /docs/networking/custom-domains-mtls
---

# Custom Domains and Mutual TLS (mTLS)

Production workspaces can bind branded API hostnames (such as `api.acme.example`) and enforce **Mutual TLS (mTLS)** client certificates at the regional edge gateway.

## DNS Verification

Create a `CNAME` record pointing your custom domain to `edge.nimbuscloud.dev` and add the `_nimbus-verify` `TXT` challenge token. TLS certificates are provisioned automatically via ACME within 90 seconds.

## Enforcing mTLS Client Certificates

Upload your organization's root CA bundle (`PEM` format) under **Settings > Networking > mTLS**. Requests lacking a valid client certificate signed by that CA are rejected at the TLS handshake layer before reaching application containers.
