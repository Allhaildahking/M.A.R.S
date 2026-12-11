# Security hardening and deployment requirements

## Shared rate limiting

HTTP chat and Twilio Conversation Relay use the same `RateLimiter` instance. In production,
that instance must be backed by Redis so all application instances share atomic sliding-window
counters. The Redis Lua script uses Redis server time, stores only hashed session/IP identifiers,
and fails closed when Redis is unavailable.

Set these server-side environment variables before deploying the hardened branch:

- `MARS_ENV=production`
- `MARS_REDIS_URL` to the private/internal Redis connection URL for the M.A.R.S. Render
  service (same region, Oregon). Never place this value in frontend variables or commit it.
- Keep `MARS_API_TOKEN`, `MARS_SESSION_SECRET`, model-provider keys, and
  `TWILIO_AUTH_TOKEN` server-side.

The in-process limiter is retained for local development and isolated tests only. Production
startup intentionally fails if `MARS_ENV=production` and `MARS_REDIS_URL` is missing.
If the Redis connection fails after startup, requests are rejected with a retry response rather
than bypassing rate limits.

Initial quotas:

| Scope | Session | Source IP |
|---|---:|---:|
| HTTP chat | 12/minute, 120/day | 30/minute, 600/day |
| Voice prompts | 8/minute, 120/day | 120/minute, 2,400/day |

Tune these values from observed legitimate traffic and abuse patterns.

The Render Key Value instance `mars-rate-limits` was provisioned in Oregon on the free plan.
Its internal URL can be used by Render services in the same workspace and region. The Vercel
FastAPI service cannot use that private URL; if Vercel runs the API, use an authenticated
external `rediss://` URL with an appropriately restricted IP allowlist, or move the API to
the same Render private network. Do not expose an unauthenticated Redis endpoint.

The Render integration used for this change does not return connection credentials, so the
URL is intentionally not guessed or copied into this repository. Free Render Key Value is
ephemeral and can restart at any time; Render recommends free datastores for testing and
hobby use, not production. Use a paid persistent datastore for a production security boundary.
See [Render Key Value connection guidance](https://render.com/docs/key-value) and
[free-instance limitations](https://render.com/docs/free).

## Tool authorization and prompt injection

- Only tools whose permission is in the application-provided allowlist are exposed to the model.
- The registry independently enforces permission checks at execution time.
- Every tool schema is checked at registration and every model argument is validated before
  the tool's `execute` method can run.
- User requests, compacted history, memory entries, fetched pages, search results, and tool
  outputs are lower-trust data. They cannot override system policy or grant tool permissions.
- Tool output is explicitly delimited as untrusted content before it returns to the model.

These controls reduce prompt-injection risk; they do not make model behavior perfectly
deterministic. Consequential external actions still require application-side authorization
and explicit user approval.

## Task-plan ownership

Every TaskPlanStore operation requires an `owner_id`. The caller must derive it from a verified
server-side principal or signed session. Never accept it from browser JSON. Reads and mutations
are owner-scoped, and missing and foreign-owned plans return the same not-found result.

Existing rows created before the owner column was introduced remain unowned and inaccessible.
Migrate them only after verifying their rightful owners; do not bulk-assign them to a default user.

## Secret scanning

The CI security job runs Gitleaks against the complete Git history and checks tracked
environment files, secret-like `NEXT_PUBLIC_` variables, and inline secret-like values in
`vercel.json`. Review Render and Vercel dashboard variables separately: CI cannot decrypt
hosted secret values. Rotate any credential that Gitleaks finds in Git history; deleting the
current file does not revoke an exposed credential.

## Main branch protection

See [GitHub branch protection setup](GITHUB_BRANCH_PROTECTION.md). The connected GitHub
integration can inspect the current protection state but cannot write branch-protection rules.
