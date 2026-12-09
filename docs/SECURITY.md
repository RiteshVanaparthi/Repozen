# Repozen — Security Controls & Responsible Disclosure

## Implemented Security Controls

1. **Authentication & Sessions:** Argon2id (`time_cost=3, memory_cost=65536, parallelism=2`), opaque 256-bit tokens stored as SHA-256 digests, `HttpOnly` + `SameSite=Lax` cookies (`Secure` enforced in production), idle & absolute session expiry, explicit session revocation.
2. **CSRF & Headers:** `RequestContextMiddleware` enforces `X-CSRF-Token` matching the CSRF cookie plus `Origin` allow-list on unsafe HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`), alongside `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`, HSTS (when `secure_cookies=true`), and strict CSP.
3. **Secrets at Rest:** Integration tokens, webhook secrets, and AI API keys are encrypted with Fernet (`REPOZEN_ENCRYPTION_KEY`, required in production).
4. **Worker & Scanner Isolation:** Production Docker workers run as non-root with no Docker socket, `shell=False`, sanitised tool environments (`HOME`/`XDG_*` isolated to temporary directories), and hard execution timeouts.
5. **Production Configuration Guards:** Startup fails fast in `REPOZEN_ENVIRONMENT=production` if app/encryption/database secrets are missing or too short, the encryption key reuses the signing key, cookies are insecure, PostgreSQL/RQ is not configured, demo seeding is enabled, the public URL or CORS origins are not public HTTPS origins, or the public URL is absent from the CORS allowlist.

## Responsible Disclosure

If you discover a security vulnerability in Repozen:
- Do **not** open a public GitHub issue with exploit details.
- Report the issue privately to the repository maintainers via GitHub Security Advisories (`https://github.com/RiteshVanaparthi/Repozen/security/advisories/new`).
- Include reproduction steps, affected version/commit, and impact assessment.
