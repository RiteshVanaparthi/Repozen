# Repozen — Project Progress

**Repository:** `https://github.com/RiteshVanaparthi/Repozen`  
**Status:** Active development on branch `codex/supply-chain-gates` (previously synced with `origin/main` at `93f263e`, where CI runs [`52577988917`](https://github.com/RiteshVanaparthi/Repozen/actions/runs/52577988917) and [`52577982372`](https://github.com/RiteshVanaparthi/Repozen/actions/runs/52577982372) passed all 4 jobs). Follow-up hardening, UI redesign, copy cleanup, and bug fixes are verified locally and tracked on `codex/supply-chain-gates`. Historical 2026-12-10 audit notes remain preserved in [AUDIT_AND_PROGRESS.md](AUDIT_AND_PROGRESS.md).

## Phase Summary

| Phase | Scope | Status | Notes |
|---|---|---|---|
| **Phase 0 & 1** | Architecture docs, threat model, ADRs, `.env.example`, backend bugfixes, ruff/mypy clean, Alembic initial migration + test | **Completed** | `e88a9df` — 8 tests passing |
| **Phase 2 & 3** | Auth/RBAC hardening, `/jobs` & `/metrics` endpoints, cross-workspace isolation tests, malicious archive & SSRF tests | **Completed** | `1c4d298` — 32 tests passing; fixed `require_repository` 403/404 |
| **Phase 4 & 5** | Incremental indexing foundation, `DependencyEdge` population, parser/OSV/scanner adapter & redaction tests | **Completed** | `8e08250` — 40 tests passing; fixed v2/v3 lockfile BFS chains & warnings |
| **Phase 6, 7 & 8** | `/findings/{id}/history`, scan comparison, trends, report provenance, AI `/propose-fix` + `/summarise-scan` + preview + uncertainty guard, GitHub PR webhooks & opt-in summaries | **Completed** | `466d267` — 43 tests passing; fixed `fpdf2` `multi_cell` `x`-margin bug |
| **Phase 9** | Complete React + TypeScript + Vite + Tailwind + TanStack Query frontend (`apps/web/`) + Vitest component tests | **Completed** | `363903f` — 4 Vitest tests + Vite production build passing |
| **Phase 10** | Production Dockerfiles, `docker-compose.yml`, backup/restore scripts, GitHub Actions CI, Playwright & backend E2E tests, deployment/user/API docs | **Completed** | `28a1660` — 47 backend tests (72.37%), 4 frontend tests, `docker compose config` valid |
| **Final Polish & Smoke** | W3C `traceparent` / `X-Trace-ID` correlation, Dependency Introduction Graph UI panel, live Uvicorn HTTP smoke check | **Completed** | 48 backend tests (72.41% coverage), 4 frontend tests, live HTTP checks passing |
| **Security & Deployment Hardening** | Cross-workspace GitHub webhook routing, GitHub API SSRF controls, migration startup ordering, CSP headers, frontend module cleanup and bundle splitting | **Completed** | `a80286b` — 52 backend tests (72.43% coverage), 4 frontend tests, live HTTP smoke passing |
| **Production Readiness Follow-up** | GitHub redirect validation, strict production settings, loopback-only Compose ports, private backups, request ID bounds, CI secret-scan cleanup and pinned Actions | **Completed** | `1dbe684` — 65 backend tests (72.70% coverage), 4 frontend tests; run `48359269334` passed all jobs and image builds |
| **Production Readiness Audit (2026-12-10)** | Independent branch/remote check, documentation review, baseline test runs, feature inventory and prioritized findings | **Completed** | Starting SHA `4fc1e93`; remote matched; latest baseline CI `48359977322` passed. Details and evidence: [AUDIT_AND_PROGRESS.md](AUDIT_AND_PROGRESS.md) |
| **Production Readiness Continuation** | Close security/supply-chain, AI privacy, operations/recovery and product gaps from the audit | **In progress** | Browser critical journey is now verified; remaining work is tracked in [AUDIT_AND_PROGRESS.md](AUDIT_AND_PROGRESS.md). |

| **Audit Remediation & Hardening (2026-12-29)** | SSRF hardening for AI/Ollama URLs + allowlist, internal-only Ollama Compose network & digest pins, immutable PR webhook contexts + fork PR support + dedupe keys, public webhook URL from `REPOZEN_PUBLIC_WEB_URL`, dual IP+account rate limiting & Redis recovery, streaming archive/webhook ingestion limits, hybrid AI RAG (PG FTS OR-query `||`) + commit-pinned citations + output sanitization/adversarial eval, reachability analysis, first-class PR workflow, security policies & remediation verification, Yarn/pnpm lockfile parsers, hash-locked Semgrep, alert rules, release workflow, expanded frontend & backend tests | **Completed (pushed)** | `93f263e` — both `main` (`52577988917`) and `codex/supply-chain-gates` (`52577982372`) passed all 4 CI jobs. |
| **Follow-up Hardening & Isolation Fixes** | Isolated `/opt/semgrep-venv` in worker image + `pip check` + CI worker smoke test; mandatory `REPOZEN_OLLAMA_ALLOWED_HOSTS` in production; separated PR snapshots (`context`, `pr_number`, Alembic `e1c8f4a2b7d9`, independent retention, UI badge); PR scan/index failure isolation from default branch state; webhook `IntegrityError` & malformed PR number handling; `propose_fix` output sanitization; UTC `due_date`, multi-suppression revoke & repo-scoped MTTF fixes; quantitative AI retrieval benchmark (`recall@3=1.0`, `MRR>=0.9`) | **Completed** | Verified locally with Ruff, mypy, 154 backend tests (76.39% coverage), and regression coverage. |
| **UI Redesign & Frontend Polish** | Layered translucent surface system, dark/light palettes, `SecurityVisuals.tsx`, floating rounded `AppShell` rail & topbar, `CommandPalette`, refined `repozen-mark.svg`, redesigned pages, remediation verification status/polling fix (`pending`/`not_detected`), mutation error handling, workspace/finding state resets, accessible dependency graph nodes, and neutral humanized copy | **Completed** | See [UI_REDESIGN.md](UI_REDESIGN.md). `typecheck`, `typecheck:e2e`, `lint` (0 warnings), `15/15` Vitest tests, and `build` pass. |

## Verification Summary (2026-12-30)
- `ruff check backend`: passed (0 errors)
- `mypy backend/repozen`: passed (0 errors across 64 source files)
- `pytest backend/tests --cov=repozen --cov-fail-under=70`: **154 passed** (**76.39% coverage**, 1 upstream Starlette/httpx deprecation warning)
- `apps/web`: `npm run typecheck` (0 errors), `npm run typecheck:e2e` (0 errors), `npm run lint` (0 errors, 0 warnings), `npm test` (**15 passed**), `npm run build` (clean split-vendor bundle)
- `docker compose config -q`: exit 0 (base images pinned by digest; `ollama` unexposed on `ollama_internal`; `REPOZEN_DATA_DIR=/tmp/repozen-data` on read-only `migrate`; `REPOZEN_OLLAMA_ALLOWED_HOSTS` wired)
- Remote CI (`93f263e`): [`52577988917`](https://github.com/RiteshVanaparthi/Repozen/actions/runs/52577988917) (`main`) and [`52577982372`](https://github.com/RiteshVanaparthi/Repozen/actions/runs/52577982372) (`codex/supply-chain-gates`) both passed all 4 jobs (`frontend`, `backend`, `security-and-containers`, `e2e`). Fresh CI runs trigger on push.
- `docs/operations/alerts.yml`: added Prometheus/monitoring alert definitions matching `/metrics` fields
- `.github/workflows/release.yml` & `docs/releases/v0.1.0.md`: versioned release workflow with source archive, image builds, CycloneDX SBOMs, and release notes

## Completed Work
- **Phase 0 & 1:** Fixed all `ruff`, `mypy`, and runtime bugs (`Finding.path` crash in `api/findings.py` and `services/ai.py`, unfiltered `total` in `api/repositories.py`, hardcoded `fixed_findings=0` in `scanners/pipeline.py`). Generated `backend/alembic/versions/30f776f4c5e7_initial_schema.py` + `test_migrations.py`. Created core docs & ADRs.
- **Phase 2 & 3:** Added `api/jobs.py` (`/jobs/{id}`, `/jobs/{id}/cancel`, `/workspaces/{id}/jobs`), `/metrics` endpoint, `ProfileUpdate` schema, workspace repository disk cleanup on deletion, fixed `require_repository` 403 vs 404 distinction, and added `test_rbac_isolation.py` + `test_ingestion_security.py`.
- **Phase 4 & 5:** Added incremental indexing (`_check_incremental_hit` + `force=true` full-rescan fallback), `DependencyEdge` persistence and `/repositories/{id}/dependencies/graph` endpoint, fixed `package-lock.json` v2/v3 root BFS chain bug & unsupported lockfile warning filtering, and added `test_indexing_and_parsers.py` + `test_scanners_and_redaction.py`.
- **Phase 6, 7 & 8:** Added `GET /findings/{id}/history`, `GET /repositories/{id}/scans/compare`, `GET /workspaces/{id}/trends`, full scan provenance & coverage limitations in JSON/SARIF/HTML/PDF exports (and fixed `fpdf2` `multi_cell` margin bug), AI `/ai/propose-fix` with unified diff validation & rollback guidance, `/ai/summarise-scan`, `preview_only` redacted outbound payload inspection, insufficient-evidence guard, GitHub `pull_request` webhook handling + opt-in PR summary comments, and `test_reports_ai_github.py`.
- **Phase 9:** Built complete React 19 + TypeScript + Vite + Tailwind v4 + TanStack Query + Recharts frontend in `apps/web/` covering all 14 required screens and states, plus Vitest + Testing Library component tests.
- **Phase 10:** Built non-root production Dockerfiles (`infra/docker/api.Dockerfile`, `worker.Dockerfile` with `gitleaks` & `semgrep`, `web.Dockerfile`), `infra/nginx/nginx.conf`, `docker-compose.yml` (PostgreSQL 16, Redis 7, API, worker, web, optional `ollama` profile), `infra/scripts/backup.sh` & `restore.sh`, `tests/fixtures/sample-repo/`, `backend/tests/test_e2e_critical_journey.py`, `backend/tests/test_workspaces_notifications_demo.py`, `apps/web/e2e/critical-journey.spec.ts`, `.github/workflows/ci.yml`, `docs/DEPLOYMENT.md`, `docs/USER_GUIDE.md`, `docs/TROUBLESHOOTING.md`, `docs/API.md`, and `README.md`.
- **Final Polish:** Added W3C `traceparent` / `X-Trace-ID` correlation in `middleware.py` and `logging_setup.py`, rendered the Dependency Introduction Graph edge explorer in `RepositoryDetailPage.tsx`, and added `test_trace_context_and_health_metrics_headers`.
- **Security & Deployment Hardening:** Fixed GitHub webhook repository routing so duplicate repository names across workspaces are validated against the matching workspace webhook secret. Added private/local-network validation for configurable GitHub API URLs, a dedicated Compose migration service with API/worker startup dependencies, CSP and browser security headers for the nginx delivery layer, isolated frontend auth/utility exports to remove Fast Refresh lint warnings, and split vendor bundles to remove production chunk-size warnings. Added SSRF and cross-workspace webhook regression coverage.
- **Production Readiness Follow-up:** GitHub archive redirects are now validated before the redirected request, bounded to five hops, restricted to HTTPS GitHub hosts, and stripped of credentials; production GitHub API URLs require HTTPS. Production startup now rejects short/reused encryption keys, weak PostgreSQL URL passwords, HTTP/private web origins, and CORS lists that omit the public URL. Compose publishes API/web ports on loopback, hides `/metrics` from the public web proxy, and runs migrations once through the migration service. Backup scripts use restrictive file permissions and Compose container credentials. Request/trace IDs are bounded and security headers remain on rejected requests. CI actions are pinned to immutable SHAs, scanner-shaped test values are built at runtime, and CI now builds the worker image as well.

## Pending Tasks
- Keep the deterministic Playwright journey green in CI as ongoing backend, frontend, and workflow changes land.
- Extend object-level RBAC coverage and continue adversarial export review. CSV formula injection, HTML escaping, and SARIF path/line serialization now have regression coverage.
- Document deployment-specific RPO/RTO targets and verify worker drain behavior under load. (Encrypted durable email outbox and retrying notification preferences are now implemented via Alembic `c9a6b2d1e4f0`.)
- Evaluate durable dead-letter retention and remaining webhook failure paths.
- Continue scanner provenance/degraded-mode and dependency-ecosystem coverage review, then prioritize the highest-risk parser/indexer limits.

## Known Issues & Limitations
- External scanner binaries (`gitleaks`, `semgrep`) are optional in bare-metal local dev; when absent outside `worker.Dockerfile`, Repozen transparently falls back to built-in rulesets and records a `degraded` warning.
- Lockfile support covers `package-lock.json` (v1/v2/v3), Yarn Classic/Berry, pnpm v6/v9, Poetry `poetry.lock`, `package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile`, `Pipfile.lock`, `setup.cfg`, `pom.xml`, `build.gradle(.kts)`, `go.mod`, and `Cargo.toml`. Ambiguous or unsupported lockfile entries are surfaced as explicit coverage warnings rather than guessed.
- Email delivery (SMTP/provider) is not configured out of the box; non-production environments can expose invitation/reset links for testing.
- `Starlette TestClient` emits a deprecation warning with the installed `httpx` package; all current backend tests pass.

## Test Results
- **Production Readiness Follow-up (2026-12-09):**
  - `ruff check backend`: 0 errors
  - `mypy backend/repozen`: 0 errors across 58 source files
  - `pytest backend/tests --cov=repozen --cov-fail-under=70`: **65 passed**, **72.70% coverage**
  - `apps/web`: `npm run typecheck` (0 errors), `npm run lint` (0 errors), `npm test` (**4 passed**), `npm run build` (clean split-vendor Vite bundle)
  - `docker compose config -q`: exit 0
  - Bash syntax checks for backup/restore scripts: pass
  - Static scan of tracked files for token-shaped GitHub/AWS credentials: 0 matches
  - Docker image builds and live container checks: not run locally; no active Docker daemon is available.
  - Remote GitHub Actions for `1dbe684`: run `48359269334` passed backend (including PostgreSQL migrations/tests), frontend, Gitleaks, Compose validation, and API/worker/web image builds.

- **Production Readiness Audit baseline (2026-12-10, `4fc1e93`):**
  - `ruff check backend`, `mypy backend/repozen`, 65 backend tests with 72.70% coverage, frontend typecheck/lint/4 Vitest tests/build, and `docker compose config -q` passed.
  - Playwright is absent from the frontend dependency tree; the existing browser spec conditionally skips ZIP upload and CI does not execute it.
  - The local Docker daemon is unavailable, so container startup and restore drill remain unverified locally. See [AUDIT_AND_PROGRESS.md](AUDIT_AND_PROGRESS.md) for finding register, exact baseline details, and limitations.

- **CSV export security regression (2026-12-11, branch candidate):**
  - Fixed spreadsheet formula injection bypasses where leading NULs were removed after prefix inspection and leading Unicode whitespace/BOMs could disguise formula markers.
  - Added CSV tests for `=`, `+`, `-`, `@`, whitespace/linebreak prefixes, BOMs, NULs, and ordinary text.
  - Commit `2201173` is pushed to `codex/supply-chain-gates`. The locked Python 3.12 toolchain passed Ruff, mypy (58 files), and **70 backend tests at 73.23% coverage**; GitHub verification is pending, and the change is not promoted to `main`.

- **Connection-string secret redaction (2026-12-11, branch candidate):**
  - Generalized URL userinfo masking from HTTP(S) to any URI scheme, covering PostgreSQL driver URLs and Redis password-only URLs in both log text and URL fields.
  - Added regression assertions for PostgreSQL, Redis, HTTP credentials and URLs without credentials. Ruff passes and a focused runtime smoke check confirms no tested credential survives redaction.
  - Commit `c90c9a0` is pushed to `codex/supply-chain-gates`. Full backend suite and mypy could not run with the workstation's current environment: the checked-in `.venv` points to a removed Python 3.12 Windows Store runtime; reusing its packages under Python 3.13 fails in compiled `pydantic_core`/mypy modules. GitHub check lookup is currently unavailable due GitHub DNS/API access; CI verification is pending, so do not promote to `main` yet.

- **GitHub webhook retry recovery (2026-12-11, branch candidate):**
  - Delivery IDs are no longer silently truncated to fit the database column. Oversized IDs are rejected, and reusing an ID with a different payload or event header returns a conflict.
  - A same-payload retry can resume a delivery persisted as `received` if the previous request crashed before finishing. Already handled deliveries remain deduplicated.
  - Queue deduplication now reports whether it reused a queued/running job; only newly created jobs are dispatched, avoiding duplicate worker deliveries when a webhook retry resumes an active job.
  - PR summaries now use a token-keyed HMAC marker and update an existing Repozen comment, retry transport/transient HTTP failures up to three attempts, and expose posted/skipped/failed status in the indexing job result.
  - Failed `index_repository` and `run_scan` jobs can be retried by developers from the dashboard. A retry creates a new auditable job; failed scans receive a fresh queued Scan record, and repository/workspace scope is checked before dispatch.
  - Added regressions for interrupted delivery recovery, completed replay, changed event header, oversized delivery ID, comment update after an ambiguous create timeout, transient HTTP retries, and summary failure visibility. Ruff, Python syntax compilation, and focused runtime checks pass. The focused pytest could not start because the local virtualenv references the removed Python 3.12 runtime; remote CI verification remains pending.
  - RQ startup now reconciles queued database jobs into Redis and a 60-second sweep requeues stale jobs after workhorse crashes. Deterministic RQ IDs avoid duplicate dispatch; terminal RQ entries can be cleaned before redispatch. Added recovery-loop and queued-job reconciliation regressions. Repository Ruff, syntax compilation, and diff checks pass; pytest remains unavailable with this workstation's Python environment.

- **Poetry dependency lock parsing (2026-12-11, branch candidate; CI verified):**
  - Added `poetry.lock` resolution alongside sibling PEP 621 and Poetry manifests, including direct runtime/dev groups, package lock groups, Python-version metadata, transitive dependency paths, and conservative version selection. Conflicting or ambiguous roots/edges remain warnings instead of guessed links.
  - Added a multi-version real-format fixture and regressions for constraints, scope, chains, markers and malformed lock fallback. Ruff, `py_compile`, `git diff --check`, and a focused runtime parser smoke pass.
  - The focused pytest command cannot launch because `.venv` still targets the removed Python 3.12 Windows Store executable. GitHub check lookup has also been unavailable due DNS; full behavioral CI is pending.

- **HTML and SARIF export hardening (2026-12-11, branch candidate):**
  - Added adversarial regressions confirming HTML escapes injected finding/provenance markup. SARIF artifact paths now use URI encoding; malformed, non-positive, oversized, and reversed line ranges are omitted safely.
  - Repository Ruff, syntax compilation, diff checks, and focused HTML/SARIF runtime smoke pass. The backend pytest launcher cannot start because the virtualenv targets the removed Python 3.12 runtime; remote CI status is unavailable due GitHub API DNS failure.

- **Transactional SMTP delivery (2026-12-11, branch candidate):**
  - Added STARTTLS and implicit TLS SMTP delivery with certificate validation, bounded connection timeouts, optional auth, header-injection checks, and sanitized provider failures. Production config requires a mail host/sender and encrypted transport. Compose passes credentials to API only.
  - Password reset keeps a generic response and schedules email after the response; token-bearing reset/invitation links are never returned when SMTP is configured. Failed invitation delivery revokes the undelivered invitation and records an audit event. Invitation settings show sent/failed/not-configured status. Reset/invite pages remove token queries from browser history.
  - Added SMTP, config, password reset, invitation, failure-revocation and URL behavior coverage. Repository Ruff, Python compilation, Compose validation, frontend typecheck/lint/4 tests/build, and focused SMTP runtime smoke pass. Backend pytest cannot start because the local virtualenv points to the removed Python 3.12 runtime; remote CI status is unknown due GitHub API DNS failure. Notification email preferences and durable mail retries remain open.

- **Browser E2E and frontend dependency hardening (verified milestone):**
  - Added a required Playwright flow for fixture upload/index, explorer, scan, triage, redacted AI payload preview, SARIF download, and repository/finding tenant isolation. Added Compose-backed CI startup/readiness/cleanup and short-retention diagnostics.
  - Added frontend `npm audit --audit-level=moderate`; upgraded vulnerable Vitest 3.2.7 to 4.1.12. `npm audit` now reports **0 vulnerabilities**.
  - Frontend typecheck, E2E typecheck, lint, 4 Vitest tests, production build, Playwright test discovery, workflow YAML parse, and `docker compose config -q` pass.
  - Remote run [48586903134](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48586903134) passed frontend, backend (65 tests), Gitleaks, Compose validation and all production image builds. The E2E job stopped before Playwright: Pydantic Settings JSON-decoded the Compose CSV origins value before its validator.
  - Fixed the settings boundary with `NoDecode`, retained CSV support, added JSON-array support and configuration regression tests. Added a hostile README prompt-injection fixture and provider-preview assertions for all AI routes. The RQ worker now disposes inherited SQLAlchemy pools after fork; the regression test verifies pool replacement, parent connection safety and a fresh child connection.
  - Final run [48597887756](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48597887756) passed all four jobs. Backend Ruff, mypy and PostgreSQL migrations passed; **68 backend tests passed at 73.07% coverage**. Frontend typecheck/lint/Vitest/build, Gitleaks, Compose config, all three image builds and the full Playwright critical journey passed (**1 browser test passed**). The local machine still lacks usable Python and Docker runtimes, so backend and browser verification ran on GitHub Actions.

- **Supply-chain gates (including locked backend installs, verified):**
  - Added `.dockerignore` exclusions for Git/workstation metadata, environment files, local credentials, dependencies, caches, test output, and runtime data.
  - Pinned the worker's Semgrep CLI to `1.189.0`; upgraded Gitleaks to `8.30.1` and verify the downloaded amd64/arm64 archive against the release SHA-256 before extraction.
  - Added a pinned `pip-audit` backend check, a first-party Semgrep gate using Repozen's bundled local rules, Trivy image scans for fixable HIGH/CRITICAL OS and library vulnerabilities, and 14-day CycloneDX SBOM artifacts for all three images.
  - The first candidate CI audit found seven advisories in `cryptography 46.0.7`; raised the project minimum to `50.0.0`. The complete rerun [48606809844](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48606809844) passed all four jobs, including backend audit/tests/migrations, frontend audit/tests/build, Gitleaks, Semgrep, all three image scans, SBOM artifact upload and browser E2E.
  - Added `backend/uv.lock` plus hashed production and development requirements exports. CI now performs locked `uv sync` and runs backend checks from that environment; `pip-audit` audits the hashed development export. API and worker images install runtime dependencies with `--require-hashes` before installing Repozen without resolving dependencies again.
  - Initial run [48610818557](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48610818557) passed locked install, audit, Ruff and mypy but failed at Alembic because migration/test commands redundantly specified a nested `--project backend` while already running in that directory. Removed the option from those two commands.
  - Full rerun [48611577651](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48611577651) passed backend (locked install, audit, Ruff, mypy, PostgreSQL migration and tests), frontend, security/container (Gitleaks, Semgrep, all image scans and SBOM uploads) and Compose-backed Playwright E2E. Local `docker compose config -q`, workflow YAML parsing, requirements hash-structure checks and `git diff --check` also pass. Local `uv sync` could not run because this workstation lacks a usable Python runtime and registry DNS access.

- **Full container vulnerability visibility (CI verified):**
  - Added non-blocking Trivy JSON reports for HIGH/CRITICAL OS and library findings, including unfixed findings, across API, worker, and web images. Reports are retained as 14-day GitHub Actions artifacts; existing fixable HIGH/CRITICAL gates remain blocking.
  - The full run [48765740332](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48765740332) passed all four jobs: backend Ruff, mypy, PostgreSQL migrations, **92 tests at 74.23% coverage**; frontend audit/typecheck/lint/tests/build; Gitleaks, Semgrep, three image gates, three full vulnerability reports and artifact upload; Playwright critical journey; and the CI-only backup/restore drill (**1 repository and data digest restored in 5 seconds**). Local YAML/report assertions, `docker compose config -q`, Ruff, Python compilation, and `git diff --check` passed. Backend tests ran in CI because the workstation lacks a usable Python 3.12 runtime and local Docker daemon.
  - Follow-up fixes from the initial CI runs are `96c00f9`, `1894a4b` (Poetry parser mypy variable collisions) and `b46aed5` (omit unset invitation response fields). The final verified run used `b46aed5`; the image reporting change is `a798861`. All are pushed to `codex/supply-chain-gates`; not promoted to `main`.

- **Previous baseline smoke checks:** live Uvicorn `GET /healthz` (`200`, `X-Trace-ID` verified), `GET /readyz` (`200`, database ready), and `GET /metrics` (`200`) passed before this hardening update.

## GitHub Commits
- `b46aed5` — `fix(auth): omit unset invitation response fields` (pushed; included in full passing run `48765740332`)
- `1894a4b` — `fix(indexing): separate Poetry package and graph keys` (pushed; included in full passing run `48765740332`)
- `96c00f9` — `fix(indexing): satisfy Poetry parser typecheck` (pushed; included in full passing run `48765740332`)
- `a798861` — `ci(security): report unfixed image vulnerabilities` (pushed; full vulnerability report steps passed in run `48765740332`)
- `094215f` — `fix(auth): clarify invitation delivery retries` (pushed to `codex/supply-chain-gates`; backend Ruff/compile and frontend typecheck/lint/4 tests pass)
- `f4d6946` — `feat(auth): send reset and invitation email` (pushed to `codex/supply-chain-gates`; checks recorded above; backend pytest/CI pending)
- `153c5e2` — `fix(exports): validate hostile HTML and SARIF data` (pushed to `codex/supply-chain-gates`; Ruff/compile/focused runtime smoke pass; pytest/CI pending)
- `a2532f6` — `fix(jobs): recover orphaned RQ jobs` (pushed to `codex/supply-chain-gates`; repository Ruff/compile/diff pass; backend tests and CI pending)
- `76746a4` — `feat(indexing): parse Poetry lockfiles` (pushed to `codex/supply-chain-gates`; Ruff, syntax compilation, focused parser runtime smoke and diff checks pass; full pytest/mypy/CI pending)
- `233e9a0` — `feat(jobs): add audited failed-job retries` (pushed to `codex/supply-chain-gates`; backend Ruff/compile and frontend typecheck/lint/4 tests/build pass; backend API test and CI pending)
- `9fee00f` — `fix(github): retry PR summaries idempotently` (pushed to `codex/supply-chain-gates`; Ruff, syntax, and focused runtime checks pass; full backend CI pending)
- `8a7c353` — `fix(jobs): avoid redispatching deduplicated jobs` (pushed to `codex/supply-chain-gates`; Ruff/syntax checks pass; behavioral CI pending)
- `adfdb31` — `docs(progress): record webhook recovery candidate`
- `a371f60` — `fix(webhooks): recover interrupted signed deliveries` (pushed to `codex/supply-chain-gates`; Ruff/syntax checks pass; behavioral CI pending)
- `f5cf5d3` — `docs(progress): record database URL redaction candidate`
- `c90c9a0` — `fix(security): redact credentials from database URLs` (pushed to `codex/supply-chain-gates`; Ruff and focused smoke passed; full CI pending)
- `2201173` — `fix(security): block disguised CSV formulas` (pushed to `codex/supply-chain-gates`; local checks passed, remote verification pending)
- `a74e401` — `docs(progress): verify backend dependency lock gates` (fast-forwarded to `main`; records full run `48611577651`)
- `f746649` — `fix(ci): run backend checks from project directory` (fast-forwarded to `main`; full CI run `48611577651` passed)
- `5fb3994` — `build(deps): lock backend dependencies and image installs` (fast-forwarded to `main`; full CI run `48611577651` passed)
- `91e04bb` — `test(ops): verify backup and restore round trip` (pushed to `codex/supply-chain-gates`; first recovery CI run failed)
- `e000ea1` — `fix(ops): report recovery drill assertion failures` (public check annotation for run `48624548343` identified exit 126: backup/restore scripts lacked executable Git modes; mode fix pending CI verification)
- `542c4d5` — `fix(ops): mark recovery scripts executable` (cleared exit 126 in run `48626695836`; post-restore readiness timed out, so direct API/proxy diagnostics are added in the next run)
- `801810b` — `fix(deps): require patched cryptography release` (pushed to `main`; full run `48606809844` passed)
- `dd28df2` — `ci(security): audit dependencies and scan production images` (included in `801810b`; full run `48606809844` passed)
- `14ac518` — `fix(db): reset SQLAlchemy pool after worker fork` (pushed; run `48597887756` passed all jobs)
- `9b5e3a5` — `test(e2e): disambiguate repository creation action` (pushed; followed by full E2E verification)
- `d3928e8` — `test(e2e): use exact repository navigation label` (pushed; typecheck passed)
- `c1a4894` — `style(config): satisfy Ruff origin parser check` (pushed; subsequent backend suite passed)
- `a16ed16` — `fix(config,security): parse origins and test AI prompt isolation` (pushed; startup fix and regression tests)
- `08d9ecb` — `feat(ci,e2e): gate browser critical journey and audit dependencies` (pushed; E2E debugging in follow-ups)
- `f7fabbd` — `docs(audit): record production readiness baseline` (pushed)
- `4fc1e93` — `docs(progress): record security and deployment hardening verification` (audit baseline; remote matched at audit start)
- `1dbe684` — `feat(security,infra,ci): harden production deployment` (pushed; remote CI passed)
- `a80286b` — `feat(security,infra,web): harden GitHub webhook routing and startup`
- `28a1660` — `feat(infra,ci,docs,e2e): add Dockerfiles, Compose, CI workflow, backup scripts, E2E tests & production docs`
- `363903f` — `feat(web): build complete React + TypeScript + Vite frontend and Vitest component suite`
- `466d267` — `feat(findings,reports,ai,github): add scan compare, report provenance, AI diff/summary/preview, PR automation & tests`
- `8e08250` — `feat(indexing,scanners): add incremental indexing, dependency graph edges, lockfile BFS fix & scanner/parser tests`
- `1c4d298` — `feat(security): add jobs & metrics APIs, workspace disk cleanup, RBAC/isolation & archive/SSRF tests`
- `e88a9df` — `docs,fix(backend): add architecture/security docs, fix runtime & type bugs, add initial Alembic migration`
- `552e5e0` — `feat(backend): secure auth, indexing, scanning, findings and AI APIs`
- `39d4ee3` — `Initial commit`
