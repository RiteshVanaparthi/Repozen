# Repozen — API Reference Summary

All endpoints are versioned under `/api/v1`. Interactive OpenAPI docs are available at `/docs` in non-production environments.

## Authentication & Sessions
- `POST /api/v1/auth/register` — Create user, personal workspace, and session cookies.
- `POST /api/v1/auth/login` — Authenticate with email/password (rate-limited).
- `POST /api/v1/auth/logout` — Revoke current session and clear cookies.
- `GET /api/v1/auth/me` — Return current user, workspaces, and CSRF token.
- `GET /api/v1/auth/sessions`, `DELETE /api/v1/auth/sessions/{id}`, `POST /api/v1/auth/sessions/revoke-others`
- `POST /api/v1/auth/password-reset/request`, `POST /api/v1/auth/password-reset/confirm`, `POST /api/v1/auth/change-password`
- Password-reset requests always return the same generic acknowledgement. With SMTP configured, the one-hour link is queued in the encrypted durable outbox; tokens are exposed only in non-production environments without SMTP.

## Workspaces, Members & Audit
- `GET/POST /api/v1/workspaces`, `GET/PATCH/DELETE /api/v1/workspaces/{id}`
- `PATCH /api/v1/workspaces/{id}/settings`
- Workspace settings may include a `security_policy` with a severity threshold, blocked license identifiers, unknown-license handling, and required scanners. Completed scan responses expose policy status, violations, and per-scanner coverage in `scan.stats.security_policy`.
- `GET /api/v1/workspaces/{id}/members`, `PATCH/DELETE /api/v1/workspaces/{id}/members/{member_id}`
- `GET/POST /api/v1/workspaces/{id}/invitations`, `DELETE /api/v1/workspaces/{id}/invitations/{invitation_id}`
- Invitation creation reports `email_delivery` as `queued` or `not_configured`; the token-bearing URL is returned only in non-production environments when email is unavailable. Queued messages retry automatically and a revoked or accepted invitation's unsent email is discarded.
- `GET /api/v1/invitations/preview`, `POST /api/v1/invitations/accept`
- `GET /api/v1/workspaces/{id}/audit-logs`

## Repositories, Indexing & Explorer
- `GET /api/v1/workspaces/{id}/repositories`
- `POST /api/v1/workspaces/{id}/repositories/upload` (ZIP upload)
- `POST /api/v1/workspaces/{id}/repositories/github` (GitHub tarball)
- `POST /api/v1/workspaces/{id}/repositories/local` (dev mode only)
- `GET/PATCH/DELETE /api/v1/repositories/{id}`
- `POST /api/v1/repositories/{id}/index?force=false`
- `GET /api/v1/repositories/{id}/tree`, `/files`, `/file?path=...`, `/symbols`, `/search?q=...`, `/architecture`
- `GET /api/v1/repositories/{id}/dependencies`, `/dependencies/graph`

## Scans, Jobs & Metrics
- `POST/GET /api/v1/repositories/{id}/scans`, `GET /api/v1/repositories/{id}/scans/compare?base=...&head=...`
- `GET /api/v1/scans/{id}`, `POST /api/v1/scans/{id}/cancel`
- `GET /api/v1/workspaces/{id}/trends`, `GET /api/v1/workspaces/{id}/jobs`, `GET /api/v1/jobs/{id}`, `POST /api/v1/jobs/{id}/cancel`, `POST /api/v1/jobs/{id}/retry` (developer role; creates a new audited job from a failed retryable job)
- `GET /healthz`, `GET /readyz`, `GET /metrics`

## Findings, Exports & Reports
- `GET /api/v1/workspaces/{id}/findings`, `PATCH /api/v1/workspaces/{id}/findings/bulk`, `GET /api/v1/workspaces/{id}/findings/stats`
- `GET /api/v1/repositories/{id}/findings`
- `GET/PATCH /api/v1/findings/{id}`, `GET /api/v1/findings/{id}/history`, `GET/POST /api/v1/findings/{id}/comments`, `POST/DELETE /api/v1/findings/{id}/suppressions` (creation requires a workspace-member `owner_id`, reason, and future `expires_at`)
- `POST /api/v1/findings/{id}/remediation-verifications`, `GET /api/v1/findings/{id}/remediation-verifications` — queue the finding's scanner and review the auditable result. A finding is marked fixed by this flow only after a successful matching scanner run has no occurrence; failed or degraded reruns are inconclusive.
- `POST /api/v1/workspaces/{id}/exports` (`csv`, `json`, `sarif`), `POST /api/v1/workspaces/{id}/reports` (`json`, `csv`, `sarif`, `html`, `pdf`)

## AI, GitHub & Notifications
- `GET/PUT /api/v1/workspaces/{id}/ai/config`
- `POST /api/v1/workspaces/{id}/ai/answer` (alias `/ask`), `/explain-finding` (alias `/finding`), `/propose-fix`, `/summarise-scan`
- `GET/POST/PATCH/DELETE /api/v1/workspaces/{id}/integrations/github`, `GET .../repositories`, `POST /api/v1/webhooks/github`
- `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`
- `GET` and `PUT /api/v1/notifications/settings` — read/update personal severity and email preferences; responses include whether SMTP is configured.
