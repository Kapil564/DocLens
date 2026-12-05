---
doc_id: devops/terraform-provider
title: Terraform Provider for NimbusCloud
version: v2
allowed_roles: [public]
url: /docs/devops/terraform-provider
---

# Terraform Provider for NimbusCloud

Manage projects, RBAC bindings, webhooks, and regional edge routes declaratively using the official `nimbuscloud/nimbus` Terraform provider (`>= 1.8.0`).

## Provider Configuration

```hcl
terraform {
  required_providers {
    nimbus = {
      source  = "nimbuscloud/nimbus"
      version = "~> 1.8"
    }
  }
}

provider "nimbus" {
  region = "us-east-1"
}
```

Set `NIMBUS_API_KEY` with an `org_admin` or `nb_svc_` OIDC token in your CI runner. Use `terraform plan -lock=true` to detect state drift before applying production changes.
