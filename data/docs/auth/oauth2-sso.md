---
doc_id: auth/oauth2-sso
title: OAuth2 and Enterprise SSO
version: v2
allowed_roles: [public]
url: /docs/auth/oauth2-sso
---

# OAuth2 and Enterprise SSO

NimbusCloud implements **OAuth 2.0 Authorization Code Flow with PKCE** (`S256`) and SAML 2.0 federation for Okta, Microsoft Entra ID, and Google Workspace.

## Authorization Code Flow with PKCE

Single-page applications and CLI tools must use PKCE rather than embedding a client secret.

```python
import hashlib, base64, os

code_verifier = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode()
digest = hashlib.sha256(code_verifier.encode()).digest()
code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
```

Send users to `https://auth.nimbuscloud.dev/oauth/authorize` with `response_type=code`, `code_challenge_method=S256`, and `scope=openid profile projects:read`.

## Token Lifetimes and Refresh Rotation

Access tokens are RS256-signed JWTs valid for **15 minutes** (900 seconds). Refresh tokens are opaque single-use strings valid for **30 days**; reusing an already-exchanged refresh token immediately revokes the entire token family to stop replay attacks.

## SAML Attribute Mapping

Map your identity provider groups to NimbusCloud roles using the `nimbus_groups` SAML assertion attribute. Unmapped users default to the `viewer` role unless strict SSO-only provisioning is enabled.
