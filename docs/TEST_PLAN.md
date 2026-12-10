# Repozen — Test Plan & Quality Gates

## 1. Backend Testing (`pytest`)
- **Auth & RBAC:** Registration, login, logout, password reset, session revocation, role hierarchy (`Owner > Admin > Developer > Viewer`), cross-workspace isolation across all resources.
- **Database Migrations:** Empty DB -> `alembic upgrade head` -> `downgrade base` -> `upgrade head`.
- **Safe Ingestion & SSRF:** Path traversal, Windows drive paths, symlink rejection in ZIP & tar.gz, compression ratio zip-bomb rejection, entry-count limits, encrypted archive rejection, local-path production block, SSRF URL validation.
- **Indexing & Dependency Parsing:** Tree-sitter & heuristic symbol/import extraction, manifest/lockfile parsing (`package-lock.json` v1/v2/v3, `package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile`, `Pipfile.lock`, `pom.xml`, `build.gradle`, `go.mod`, `Cargo.toml`, malformed inputs), dependency edges.
- **Scanners & Normalisation:** OSV batch query + cache TTL + CVSS scoring + outdated separation; Gitleaks & Semgrep mocked execution (success, missing binary, timeout, malformed JSON, non-zero exit); fingerprinting, deduplication, auto-fixed, reopen-on-return, priority scoring, secret redaction in logs/findings/exports.
- **Workflow, Exports, AI & Webhooks:** Triage, bulk update, suppressions & expiry, `/findings/{id}/history`, scan comparison, CSV/JSON/SARIF/HTML/PDF exports with provenance; AI external-off-by-default, disclosure requirement, outbound redaction, payload preview, insufficient-evidence handling, diff validation; GitHub webhook signature verification, replay protection, PR summary opt-in.

## 2. Frontend Testing (`Vitest` + `Testing Library`)
- Auth & workspace setup forms, navigation, table filters, masked secret rendering, permission-gated UI controls, loading/empty/error states, accessibility semantics.

## 3. End-to-End Testing (`Playwright`)
- Critical path: register -> create workspace -> upload sample ZIP -> wait for indexing -> explore files/symbols -> run scan -> triage finding -> ask cited AI question via mock provider -> export report -> verify cross-workspace isolation.

## 4. CI Quality Gates
- Backend: `ruff check`, `mypy`, `pytest` (with coverage & PostgreSQL/Redis integration checks).
- Frontend: `eslint`, `tsc --noEmit`, `vitest run`, `vite build`.
- Security: Secret scanning is currently enforced in CI; dependency audit, first-party SAST, container vulnerability checks, and SBOM publication are production-readiness follow-up gates. Container image builds are currently verified in CI.
