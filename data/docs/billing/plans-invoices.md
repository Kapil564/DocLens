---
doc_id: billing/plans-invoices
title: Billing, Spend Caps, and Invoices
version: v2
allowed_roles: [public]
url: /docs/billing/plans-invoices
---

# Billing, Spend Caps, and Invoices

NimbusCloud bills monthly on the 1st of each calendar month in USD based on active seats, indexed vector storage (GB-month), and metered API calls.

## Hard Spend Caps and Alerts

Organization `admin` users can configure **soft budget alerts** (at 50%, 80%, 100%) and an optional **hard spend cap**. When a hard spend cap is reached, non-essential metered ingestion requests fail with HTTP `402` (`ERR_QUOTA_402`) while read-only authentication checks continue working.

## Downloading PDF Invoices and Tax IDs

Add your VAT, GST, or EIN tax identifier under **Billing > Company Details** before the billing cycle closes. Past PDF invoices and itemized CSV usage exports are retained for 7 years and accessible to `admin` and `billing_viewer` roles.

## Payment Failures and Grace Period

If a card charge fails, NimbusCloud sends email notifications to all `admin` contacts and enters a **7-day grace period** with automatic retries on days 1, 3, and 5 before suspending write endpoints.
