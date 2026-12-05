---
doc_id: security/compliance-encryption
title: Security, Encryption, and Compliance
version: v2
allowed_roles: [public]
url: /docs/security/compliance-encryption
---

# Security, Encryption, and Compliance

NimbusCloud maintains **SOC 2 Type II** and **ISO 27001** compliance with end-to-end encryption in transit and at rest.

## Encryption Standards

- **In transit**: TLS 1.3 required (`TLS 1.2` minimum for legacy webhook targets) with HSTS preloading.
- **At rest**: AES-256-GCM envelope encryption managed via AWS KMS; Enterprise customers may configure **Customer-Managed Keys (CMK)** so keys never leave their AWS account.

## PII Redaction in Logs

Platform access logs automatically mask `Authorization`, `X-Nimbus-Key`, email addresses, and credit card numbers before shipping to log storage. Enable strict payload scrubbing under **Settings > Compliance > Log Redaction**.

## Vulnerability Disclosure

Report suspected security vulnerabilities to `security@nimbuscloud.dev` using our PGP key published at `/.well-known/pgp-key.asc`.
