# User sign-in with OIDC

Work supports two explicit modes. The default `key` mode preserves the local demo:
the browser supplies a Core application key. Optional `oidc` mode authenticates a
person through a standards-based identity provider. AWS deployments can use Cognito;
the Work application contains no Cognito SDK or AWS-specific login implementation.

```mermaid
flowchart LR
  Browser -->|Sign in| Work
  Work <-->|OIDC code and PKCE| IdP[Identity provider]
  Work -->|Opaque session| DB[Work PostgreSQL database]
  Work -->|Department application key| Core[EAAF Core Gateway]
```

The provider handles passwords. Work validates signed ID tokens, issuer, audience,
nonce, expiration, and a one-use browser-bound login state. It then sets a Secure,
HttpOnly, SameSite=Lax cookie containing an opaque session identifier. Only its hash
is retained in PostgreSQL. Provider access, ID and refresh tokens are not retained.
Shared database sessions allow multiple Work replicas and survive a Work restart.

## Configuration

Set these server environment variables before starting Work:

| Variable | Purpose |
| --- | --- |
| `EAAF_AUTH_MODE=oidc` | Enable user authentication; the default is `key` |
| `EAAF_OIDC_ISSUER` | Exact HTTPS issuer from the provider's discovery document |
| `EAAF_OIDC_CLIENT_ID` | Registered public authorization-code client |
| `EAAF_WORK_PUBLIC_URL` | Exact public HTTPS origin, without a path |
| `EAAF_WORK_DATABASE_URL` | Work-owned PostgreSQL connection URL, stored as a secret |
| `EAAF_OIDC_GROUPS_CLAIM` | Group claim name; `groups` by default, `cognito:groups` for Cognito |
| `EAAF_OIDC_LOGOUT_URL` | Optional reviewed provider sign-out URL |
| `EAAF_GLOBAL_API_KEY`, `EAAF_HR_API_KEY`, `EAAF_IT_API_KEY`, `EAAF_MARKETING_API_KEY` | Stable server-side Core application keys |

Register only `PUBLIC_ORIGIN/auth/callback` as the callback and
`PUBLIC_ORIGIN/auth/signed-out` as the logout destination. Use authorization code
with PKCE S256. An optional `EAAF_OIDC_CLIENT_SECRET` supports a confidential client,
but is unnecessary for the Cognito demo. Do not put credentials in Helm values or Git.

The Helm chart's optional `auth` section references an existing runtime Secret and
public database CA Secret. It disables access logging to avoid recording callback
codes. Keep the equivalent query-string redaction on upstream proxies and load
balancers. Local HTTP `127.0.0.1:8001` remains intended for `key` mode; OIDC requires HTTPS.

## Department access

Every authenticated user can open Global. `work-hr`, `work-it` and `work-marketing`
grant the corresponding department. `work-admin` grants all four spaces. These are
application groups, not AWS IAM roles. `EAAF_WORK_DEPARTMENT_GROUPS` can override the
three department mappings as a JSON object; `EAAF_WORK_ADMIN_GROUP` overrides the
administrator group name.

Work enforces department access on pages, model options and generation before
document retrieval. It chooses the corresponding server application key and ignores
a browser-supplied bearer credential in OIDC mode. Core continues to govern that
application identity; this increment does not add individual user attribution to
Core's usage ledger.

State-changing requests require both the same Work origin and the session's CSRF
token. Sign-out deletes the server session. Sessions last at most one hour and never
beyond the ID token's expiration. Disabling a user or changing groups at the provider
does not immediately revoke an existing Work session; the new rights take effect
on the next login. Immediate administrator-driven revocation is a future increment.

## Current scope

This increment provides identity, department authorization and shared sessions.
Conversation history still lives in browser memory. Persistent conversations,
document upload, document-level permissions and conversation sharing are separate
increments. The Work database must be backed up with the deployment's RDS recovery
procedure; it must not share Core's database login.

CI tests signed OIDC responses, invalid claims, replay, browser binding, CSRF,
department isolation, session rotation and sign-out. An isolated PostgreSQL service
tests storage across multiple Work instances. AWS hosted sign-in must additionally
be verified in a real browser after configuration and invitation.
