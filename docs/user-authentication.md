# User sign-in with OIDC

Work supports two explicit modes. The default `key` mode preserves the local demo:
the browser supplies a Core application key. Optional `oidc` mode authenticates a
person through a standards-based identity provider. AWS deployments can use Cognito;
the Work application contains no Cognito SDK or AWS-specific login implementation.

```mermaid
flowchart LR
  Browser -->|Sign in| Work
  Work <-->|OIDC code and PKCE| IdP[Identity provider]
  Work -->|Sessions and private conversations| DB[Work PostgreSQL database]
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

## Saved conversations

In OIDC mode, **Your conversations** lists the signed-in user's conversations for
the current department. Select one to restore its messages, model, retrieval mode
and source excerpts. **New chat** starts a separate conversation; changing model or
retrieval settings also starts a new conversation and retains the previous one.
Reloading or signing out does not delete saved history. A conversation link contains
only its identifier and never grants another user access.

Work stores successful user/assistant turns together in its own PostgreSQL database.
The server loads previous turns for follow-up generation instead of trusting browser
history. Ownership and department permissions are checked on every list, read and
append operation, including for administrators: an administrator does not receive
another user's private history. CSRF protection applies to creation and sends.

Each conversation fixes its model and retrieval configuration. Model access and
quotas remain enforced by Core for new calls; saved history can still be read when
a model is no longer available. Sources are retained with the reply, not fetched
again on reopening. Only conversation content and settings are stored, not provider
or application credentials. Treat saved source excerpts as document content.

The API uses a per-turn request identifier and revision. Repeating a completed turn
returns its saved answer without another model call. Concurrent or stale-tab sends
return 409 instead of overwriting history. An unfinished generation has a five-minute
recovery lease. If the browser times out, reopen the conversation to check whether
the reply was saved; an external provider call and a database commit are not one
distributed transaction. Failed generation is not saved as a partial turn.

Lists paginate 50 conversations at a time. A conversation is bounded to 100 turns,
200,000 characters of context and 16,000 characters per new user message; start a
new chat when full. Saved history is retained until an operator deliberately removes
it or restores a different database snapshot. This increment has no sharing,
deletion UI or automatic retention policy. The default local key-mode demo remains
in-memory because an application key does not identify a person.

## Current scope

Work provides identity, department authorization, shared sessions and private saved
conversations. Document upload, document-level permissions and conversation sharing
are separate increments. The Work database must be backed up with the deployment's RDS recovery
procedure; it must not share Core's database login.

CI tests signed OIDC responses, invalid claims, replay, browser binding, CSRF,
department isolation, session rotation and sign-out. An isolated PostgreSQL service
tests storage across multiple Work instances. AWS hosted sign-in must additionally
be verified in a real browser after configuration and invitation.
CI also verifies private history across users/departments, replayed sends, conflicting
tabs, generation failure, retained RAG sources and history after a new session.
