# ADR 0002: Revocable Session Cookies with Double-Submit CSRF

- **Status:** Accepted
- **Context:** Browser clients need strong protection against XSS token theft and CSRF without complex token-refresh races.
- **Decision:** Store opaque session tokens as SHA-256 digests in `auth_sessions`, delivered via `HttpOnly`, `SameSite=Lax` cookies (`Secure` in production). Enforce a double-submit `X-CSRF-Token` header paired with an `Origin` allow-list in `RequestContextMiddleware` for all unsafe HTTP methods.
- **Consequences:** Immediate server-side session revocation (logout, password change, per-session revoke) works cleanly without JWT blacklists.
