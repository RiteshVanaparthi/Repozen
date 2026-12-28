# Repozen

**Understand your code. Find risk. Fix with confidence.**

Repozen is an AI-assisted repository intelligence and application security platform built as a modular monolith (FastAPI + PostgreSQL + Redis/RQ + React/TypeScript/Vite).

> **Naming note:** *Repozen* is a working project name. Perform trademark and domain clearance before commercial publication.

---

## Key Capabilities

- **Safe Repository Onboarding:** Upload `.zip` archives or connect GitHub repositories (fetched via tarball API — never executes repository lifecycle scripts, build steps, or Git hooks). Path traversal, symlinks, special files, and zip bombs are rejected during ingestion.
- **Codebase Intelligence:** Asynchronous indexing with Tree-sitter AST symbol & import extraction (plus regex fallback), full-text code search, directory tree, syntax/line-numbered file viewer, and deterministic architecture summaries.
- **Dependency Intelligence:** Parses `package-lock.json` (v1/v2/v3), `package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile`, `Pipfile.lock`, `setup.cfg`, `pom.xml`, `build.gradle(.kts)`, `go.mod`, and `Cargo.toml`, queries OSV advisories with bounded TTL caching, builds `DependencyEdge` introduction paths, and separates outdated packages from vulnerabilities.
- **Secret & Static Analysis Scanning:** Integrates **Gitleaks** and **Semgrep** (using pinned local rules) with transparent fallback to built-in rulesets when binaries are unavailable. Secret values are masked in UI, logs, notifications, and exports.
- **Unified Findings Workflow & Reports:** Stable SHA-256 fingerprints, auto-fixed & reopen-on-return lifecycle, explainable priority scoring, bulk triage, comments, time-bounded suppressions, scan comparison, and CSV/JSON/SARIF 2.1.0/HTML/PDF exports with full scan provenance.
- **Privacy-First AI Assistance:** Optional AI layer (local Ollama or opt-in HTTPS OpenAI-compatible). External AI is off by default, requires explicit workspace opt-in + disclosure acknowledgement, redacts outbound payloads, supports payload preview (`preview_only`), guards against insufficient evidence, and validates proposed unified diffs without ever auto-applying changes.
- **GitHub Automation:** HMAC-SHA256 webhook verification, delivery-ID deduplication, push & PR-triggered scans, and opt-in redacted PR summary comments.

---

## Quick Start (Local Development)

### 1. Backend
```bash
cd backend
python -m venv ../.venv
# Windows: ..\.venv\Scripts\Activate.ps1 | macOS/Linux: source ../.venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn repozen.main:app --reload --port 8000
```

### 2. Frontend
```bash
cd apps/web
npm install
npm run dev
```
Open `http://localhost:5173`.

### 3. Docker Compose (Full Stack)
```bash
cp .env.example .env
docker compose up -d --build
```
Open the web UI at `http://localhost:8080`. The API is available at `http://localhost:8000`.

## Screenshots

Captured from the running app. The dashboard and repository views show the actual empty workspace.

<table>
  <tr>
    <th>Sign in</th>
    <th>Workspace dashboard</th>
  </tr>
  <tr>
    <td><img src="docs/screenshots/login.png" alt="Repozen sign-in screen" width="480"></td>
    <td><img src="docs/screenshots/dashboard.png" alt="Repozen workspace dashboard" width="480"></td>
  </tr>
  <tr>
    <th>Repositories</th>
    <th>Add repository</th>
  </tr>
  <tr>
    <td><img src="docs/screenshots/repositories.png" alt="Repozen repository list" width="480"></td>
    <td><img src="docs/screenshots/add-repository.png" alt="Repozen add repository dialog" width="480"></td>
  </tr>
</table>

---

## Running Tests & Quality Checks

### Backend
```bash
ruff check backend
mypy backend/repozen
cd backend && pytest
```

### Frontend
```bash
cd apps/web
npm run typecheck
npm run lint
npm test
npm run build
```

---

## Documentation
- [Product Specification](docs/PRODUCT_SPEC.md)
- [Architecture](docs/ARCHITECTURE.md) and [ADRs](docs/adr/)
- [Threat Model](docs/THREAT_MODEL.md) & [Security Controls](docs/SECURITY.md)
- [API Reference](docs/API.md)
- [Deployment, Backup & Retention](docs/DEPLOYMENT.md)
- [User Guide](docs/USER_GUIDE.md) & [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Test Plan](docs/TEST_PLAN.md) & [Project Progress](PROJECT_PROGRESS.md)

## Known Limitations
- Unsupported Yarn and pnpm lockfiles (`yarn.lock`, `pnpm-lock.yaml`) emit explicit coverage warnings. Poetry lockfiles are parsed for resolved versions, dependency chains, groups, and platform constraints; ambiguous version selections are surfaced as warnings.
- When `gitleaks` or `semgrep` binaries are not on `PATH` (outside `worker.Dockerfile`), scans run in `degraded` mode using built-in rulesets and report tool availability explicitly.
- SMTP delivery supports password reset, workspace invitation, and opted-in finding notification emails over STARTTLS or implicit TLS. Messages are encrypted in the durable database outbox and retried with bounded backoff; production requires a sender and relay. Development can expose reset/invitation links when mail is not configured.
