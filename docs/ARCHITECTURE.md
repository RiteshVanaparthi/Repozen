# Repozen — Architecture

## 1. System Overview

Repozen is implemented as a modular monolith with isolated background workers:

```text
Browser (React + TypeScript + Vite + Tailwind + TanStack Query)
   |
   | HTTPS / JSON (HTTP-only session cookie + X-CSRF-Token)
   v
FastAPI API (apps/api -> backend/repozen/main.py)
   |-- Auth, Workspaces, RBAC, Audit, Notifications
   |-- Explorer, Findings, Reports, AI, GitHub Webhooks
   |
   +----> PostgreSQL (SQLite in local dev/test)
   |
   +----> Redis Queue (inline thread pool in dev/test)
             |
             v
          Repozen Worker (backend/repozen/worker.py)
             |-- Safe archive extraction & GitHub tarball fetch
             |-- Tree-sitter indexing & dependency parsing
             |-- OSV client + cache, Gitleaks, Semgrep
             |-- Normalisation, fingerprinting & priority scoring
```

## 2. Directory Structure

- `apps/web/`: React + TypeScript + Vite SPA frontend, Vitest component tests, Playwright E2E tests.
- `backend/repozen/`:
  - `api/`: Versioned REST endpoints under `/api/v1`.
  - `auth` / `services/auth.py`: Argon2id hashing, revocable sessions, reset tokens, invitations.
  - `ingestion/`: Archive validation (`extract_zip`, `extract_tar_gz`, `copy_local_tree`).
  - `indexing/`: Language/framework detection, Tree-sitter symbol/import extraction, manifest/lockfile parsers, snapshot pipeline.
  - `scanners/`: OSV client + CVSS scoring, Gitleaks + builtin secret rules, Semgrep + builtin SAST rules, normalizer & priority scoring.
  - `services/`: Access control (`require_workspace`, `require_repository`), AI RAG + privacy layer, exports (CSV/JSON/SARIF/HTML/PDF), notifications, audit logging.
  - `integrations/`: Least-privilege GitHub API client & webhook signature verification.
  - `jobs/`: Job queue abstraction (`inline` vs `rq`), cancellation & progress tracking.
- `backend/alembic/`: Database schema migrations.
- `infra/`: Production Dockerfiles (non-root), Nginx config, backup/restore scripts.
- `docs/`: Product spec, architecture, threat model, security, deployment, user guide, and ADRs.

## 3. Data Model Summary

Key entities (UUID primary keys, explicit foreign keys and indexes, workspace-scoped):
- `User`, `Workspace`, `WorkspaceMember`, `Invitation`, `AuthSession`, `PasswordResetToken`
- `Repository`, `RepositorySnapshot`, `FileRecord`, `CodeChunk`, `CodeSymbol`, `CodeImport`
- `Dependency`, `DependencyEdge`, `AdvisoryCache`
- `Scan`, `ScannerRun`, `Finding`, `FindingOccurrence`, `FindingStateHistory`, `FindingComment`, `Suppression`
- `AIProviderConfig`, `AIRequestAudit`, `Integration`, `WebhookEvent`, `Notification`, `AuditLog`, `Job`

## 4. API & Job Model

- All routes live under `/api/v1` with consistent error envelopes: `{"error": {"code": ..., "message": ..., "details": ...}}`.
- Operational probes: `/healthz` (liveness), `/readyz` (DB + Redis readiness), `/metrics` (runtime telemetry).
- Long-running indexing and scanning enqueue `Job` rows (`queued -> running -> succeeded | failed | cancelled`) with progress percentages, cancellation flags, and sanitized error messages.
