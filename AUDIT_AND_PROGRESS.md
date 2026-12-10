# Repozen Audit & Production Progress

Audit started **2026-12-10** against the existing `main` branch.

## Baseline and repository state

- Starting commit: `4fc1e93fa41e5e356a46b59333d83b28a4729bd4` (`docs: record production hardening verification`).
- Remote: `https://github.com/RiteshVanaparthi/Repozen`; after `git fetch origin`, local `main` and `origin/main` resolved to the same SHA.
- Working tree at audit start: clean tracked files; one pre-existing untracked user directory `.kilo/`, preserved.
- Tags: none.
- Most recent workflow at the starting SHA: [run 48359977322](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48359977322), passed; production code workflow [run 48359269334](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48359269334), passed.
- The 10-page `Repozen_Audit_and_Production_Roadmap.pdf` snapshot identifies the same starting SHA. All pages were text-extracted and rendered for visual review. Its own scope note says it does not establish live branch identity or executed tests; those claims were independently checked here.

## Feature inventory

| Capability | Audit status | Evidence / next verification |
|---|---|---|
| Authentication, sessions, workspace RBAC | Implemented; broad negative tests exist | `backend/repozen/api/`, `services/access.py`, `backend/tests/test_auth.py`, `test_rbac_isolation.py`; build endpoint/resource matrix to find untested objects. |
| ZIP and GitHub ingestion | Implemented; archive and URL checks exist | `backend/repozen/ingestion/archive.py`, `integrations/github.py`, `test_ingestion_security.py`; add broader generated/adversarial corpus. |
| Indexing and code explorer | Implemented; scale behavior unverified | `backend/repozen/indexing/`, repository detail UI; no large-repository benchmark or resumable-index proof. |
| Dependency analysis | Partial | Backend resolution now has a generated `uv.lock` and hashed requirements exports in the working candidate; CI and Docker verification are pending. Yarn, pnpm and Poetry limitations remain documented. |
| Secrets/SAST/OSV | Partial/degraded by design | External Gitleaks/Semgrep plus builtin fallback; scanner provenance exists, but repo-wide coverage and fallback parity need review. |
| Findings and reports | Implemented; hostile-output coverage unverified | JSON/CSV/SARIF/HTML/PDF exports exist; expand hostile markup/CSV formula and SARIF schema validation. |
| AI privacy and citations | Partial; prompt-injection behavior unverified | `backend/repozen/services/ai.py` has redaction, evidence retrieval, preview, disclosure gates and an untrusted-content system prompt. No adversarial injection regression suite verifies provider-bound payload behavior across all AI paths. |
| GitHub webhooks/PR summaries | Partial | HMAC, delivery deduplication and cross-workspace routing exist; retries/dead-letter behavior and comment idempotency remain unverified. |
| Operations and recovery | Partial | Compose, migrations and backup/restore scripts exist; no successful end-to-end restore drill, documented RPO/RTO, or worker drain/retry proof. Docker daemon is unavailable on this workstation. |
| Email/password reset/invitation delivery | Absent as a production integration | `PROJECT_PROGRESS.md` and README describe development-only token/link exposure; no mail provider or delivery lifecycle. |
| Browser E2E | Implemented and verified | Full Compose-backed Playwright journey passed in [run 48597887756](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48597887756): register, upload/index, explorer, scan, triage, AI preview redaction, SARIF download and cross-workspace isolation. |
| CI supply-chain checks | Improved; lock follow-up pending | Backend/frontend audits, Repozen self-SAST, fixable HIGH/CRITICAL image gates and SBOM artifacts passed run 48606809844. A generated backend lock and hash-enforced install candidate now awaits CI verification; `apps/web/package-lock.json` locks the frontend. |

## Prioritized finding register

| ID | Severity | Evidence | Impact | Remediation / regression evidence | Status |
|---|---|---|---|---|---|
| F-01 | High | Baseline evidence above; [run 48586903134](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48586903134) exposed the origins parsing startup failure; [runs 48592677018](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48592677018) and [48593890462](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48593890462) exposed locator ambiguities; [run 48595044943](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48595044943) exposed a worker fork/connection bug; [run 48597887756](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48597887756) passed all jobs. | The critical journey was neither a meaningful end-to-end check nor a CI gate; the optional ZIP path could silently reduce the test to a registration/health smoke. | Required ZIP/index/scan/explorer/triage/AI-preview/SARIF/isolation journey is implemented. CSV/JSON origins parsing, exact accessible names and fork-safe SQLAlchemy pool handling have regression coverage. | Complete; full browser journey and CI passed |
| F-02 | High | Baseline evidence above | Dependency drift and supply-chain gaps could admit vulnerable or unreproducible builds. | Backend/frontend audits, first-party Semgrep, fixable HIGH/CRITICAL Trivy checks, CycloneDX artifacts, pinned Semgrep CLI, Gitleaks archive hash verification and build-context exclusions passed [run 48606809844](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48606809844). A generated `uv.lock`, hashed requirements exports, locked CI sync and hash-enforced API/worker installs are in the current candidate; local Compose/diff checks pass, but remote verification is pending. Unfixable image-finding reporting remains. | Partial; lock candidate awaits remote CI |
| F-03 | Critical verification gap | `backend/repozen/services/ai.py:362-400`; AI behavior tests in `backend/tests/test_reports_ai_github.py` | A prompt instruction is present, but malicious repository instructions, secret extraction attempts and provider-bound data minimization are not systematically tested across answer/explain/fix/summary paths. | Added a malicious README prompt-injection fixture and provider-preview assertions across answer, explain, fix and summary. Broader authorization, PII, logging and advisory-only behavior remain to be verified. | Partial; regression test passes in remote backend suite; broader coverage remains open |
| F-04 | High | `infra/scripts/backup.sh`, `infra/scripts/restore.sh`; `docs/DEPLOYMENT.md` | Backup and restore are scripted but not proven together against a disposable deployment; recovery time/data integrity are unknown. | Execute a clean Compose restore drill in Docker-enabled CI/runner or staging; assert DB reads and repository file hashes after restore; document RPO/RTO. | Blocked on Docker-capable drill environment |
| F-05 | Medium | `docs/ARCHITECTURE.md:12` said `apps/api`; actual API is `backend/repozen/main.py`. `docs/TEST_PLAN.md:17-20` claimed dependency checks that CI does not run. | Operators and reviewers could follow inaccurate architecture and quality-gate descriptions. | Corrected architecture path and documented which security gates are current vs pending; verify these claims as CI gates are implemented. | Resolved for current-state accuracy; recheck with each CI change |
| F-06 | Medium | `backend/repozen/api/integrations.py` webhook handler and `backend/jobs/` | Delivery dedup exists, but transient GitHub failures, retry/backoff, dead letters and comment idempotency are not verified. | Add bounded retry/job failure visibility and tests only after job lifecycle behavior is mapped. | Open |
| F-07 | Medium | `backend/repozen/indexing/dependencies.py`; README known limitations | Unsupported lockfiles are warned about; dependency coverage remains incomplete for pnpm, Yarn, and Poetry. | Prioritize support with real lockfile fixtures, platform markers and transitive path tests after CI/reliability gates. | Open |
| F-08 | High | [E2E run 48595044943](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48595044943); `backend/repozen/db.py`; RQ worker process model | Forked RQ workhorses can inherit SQLAlchemy/psycopg pooled connections. A prepared-statement collision caused index/scan jobs to fail, leaving repositories stuck before the critical user journey could finish. | Reset the inherited engine pool in `os.register_at_fork(after_in_child=...)`; regression test that child pool replacement leaves parent connections intact and permits fresh child connections; verified in full Compose browser journey. | Resolved; [run 48597887756](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48597887756) passed |

## Baseline commands and results

Executed on the starting checkout (Windows, Python 3.12.14, Node project dependencies already present):

- `ruff check backend` — passed.
- `mypy backend/repozen` — passed, 58 source files.
- `pytest backend/tests --cov=repozen --cov-report=term --cov-fail-under=70` — **65 passed**, **72.70% coverage**.
- In `apps/web`: `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` — passed; 4 Vitest tests. Vitest prints a Recharts zero-dimension warning in jsdom.
- `docker compose config -q` — passed.
- `npm ls @playwright/test --depth=0` — failed with empty dependency tree; the existing Playwright config/spec cannot run from this checkout without adding the package.
- Docker image build/start and backup/restore drill — not run locally because no Docker daemon or WSL distro is available. CI built images at the two recorded successful runs, but that did not exercise deployment or restore.

## Phases

| Phase | Status | Evidence |
|---|---|---|
| 0 — Baseline audit and reproducibility | Complete | Starting SHA, fetched remote comparison, current CI status, PDF review, feature inventory, finding register and baseline checks recorded above. |
| 1 — Security and privacy verification | In progress | Adversarial AI prompt and preview assertions pass; resource-level RBAC matrix, additional PII/logging coverage, webhook reliability and hostile exports remain open. |
| 2 — CI, supply chain and release | In progress | Deterministic Playwright journey and Compose-backed CI gate pass. Frontend/backend audits, self-SAST, fixable HIGH/CRITICAL image gates and CycloneDX artifacts passed run 48606809844. Generated backend lock integration awaits remote CI; unfixable finding reporting remains. |
| 3 — Reliability and operations | Pending | Restore drill needs Docker-capable execution; queue retry/drain, quotas, alerts and RPO/RTO need verification. |
| 4 — Scanner and indexing quality | Pending | Provenance, degraded-mode UX, ecosystem coverage, parser resource limits and benchmarks need continued review. |
| 5 — Product workflows | Pending | Production email provider and remaining workflow completeness. |
| 6 — Advanced features | Deferred | Do not expand until core gates above pass. |

## Change and verification log

- 2026-12-10: Baseline audit recorded. No product code changed in this milestone. Starting tree preserved, including `.kilo/`.
- 2026-12-10: Updated `PROJECT_PROGRESS.md` with the audit findings and pending gates, corrected the stale API path in `docs/ARCHITECTURE.md`, and made `docs/TEST_PLAN.md` accurately describe existing vs planned CI security checks.

- 2026-12-10: Added the required Playwright critical journey, E2E TypeScript check, Chromium/Compose CI job, readiness gate and short-retention diagnostics. Exposed scanner toggles through Compose so the CI UI flow does not depend on public OSV availability. Added a blocking frontend npm audit check.
- 2026-12-10: `npm audit` found 2 critical and 1 moderate Vitest advisories. Upgraded Vitest from 3.2.7 to patched 4.1.12; a new audit reports 0 vulnerabilities. Frontend typecheck, E2E typecheck, lint, 4 Vitest tests and production build pass. Playwright test discovery and workflow YAML parsing pass; the full Compose browser journey is delegated to CI because this workstation has no Docker daemon or usable Python interpreter.
- 2026-12-10: Remote run [48586903134](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48586903134) passed frontend, backend (65 tests), Gitleaks, Compose validation and all three image builds; E2E failed before Playwright. Its uploaded startup log showed Pydantic Settings attempting JSON decoding before the `allowed_origins` CSV validator. Added `NoDecode`, CSV/JSON parsing regression tests and an adversarial AI prompt-injection preview test; the next remote run must verify these changes and the browser journey.
- 2026-12-10: Follow-up run [48592177874](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48592177874) stopped at Ruff `SIM108` before backend tests, so dependent E2E was skipped. Replaced the equivalent branch with Ruff's conditional expression; verification requires a fresh run.
- 2026-12-10: Run [48592677018](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48592677018) passed frontend, Gitleaks, Compose validation, all image builds, backend Ruff/mypy/migrations and **67 backend tests at 73.03% coverage**. Compose API readiness succeeded. Playwright reached the first navigation and failed because its partial `Repositories` name also matched `Manage repositories`; the locator now requests an exact accessible name and needs a new full run.
- 2026-12-10: Run [48593890462](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48593890462) again passed backend, frontend, security/image jobs and Compose readiness. Playwright advanced to the repository page, where a regex matched two identical `Add repository` buttons. The test now uses an exact name and selects the page header button; another full run is required.
- 2026-12-10: Run [48595044943](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48595044943) passed Compose startup/readiness and reached scan execution. Playwright timed out because the worker's `UPDATE jobs` failed with psycopg `DuplicatePreparedStatement` (`_pg3_0`); artifact context showed a repository left `ready` but its scan failed during finding reconciliation. Added a SQLAlchemy `dispose(close=False)` at-fork callback and a pool/parent-connection regression test. Full remote verification is pending.
- 2026-12-10: Run [48597887756](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48597887756) passed all four jobs: frontend, backend, security/container and E2E. Backend Ruff and mypy passed; PostgreSQL migrations passed; **68 backend tests passed at 73.07% coverage**. Playwright reported **1 passed** and completed upload/index, explorer, scan, triage, AI payload redaction, SARIF and cross-workspace checks. The fork-safe pool reset resolved F-08; F-01 is complete.
- 2026-12-10: Added backend `pip-audit`, first-party Semgrep against the bundled local ruleset, Trivy HIGH/CRITICAL fixable image gates, CycloneDX SBOM workflow artifacts, `.dockerignore` protection, a pinned Semgrep version, and Gitleaks release hash verification. Local Python and Docker runtimes are unavailable, so CI must validate this implementation. A committed backend lock remains open.
- 2026-12-10: Candidate run [48605082012](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48605082012) exposed seven advisories in the resolved `cryptography 46.0.7`, previously admitted by `cryptography<47`. Raised the backend floor to `50.0.0`, which the audit reports as the fix for the most restrictive advisory; the rerun must verify this remediation and all image/SAST gates.
- 2026-12-10: Run [48606809844](https://github.com/RiteshVanaparthi/Repozen/actions/runs/48606809844) passed backend, frontend, security/container and E2E. Backend audit, Ruff, mypy, PostgreSQL migration and test suite passed; first-party Semgrep, Gitleaks, all three Trivy scans and CycloneDX SBOM upload passed; Playwright E2E passed. Fast-forwarded the verified commits to `main` at `801810bf391f4b94b3073365483dfbaed6a52c6c`.
- 2026-12-10: Generated `backend/uv.lock` and hashed production/development requirements exports; updated CI to sync/run against the lock and API/worker Dockerfiles to install hashed runtime dependencies. `docker compose config -q` and `git diff --check` pass. A fresh local `uv sync` could not complete because package registry DNS was unavailable and the workstation has no usable Python runtime. GitHub DNS is also currently unavailable, so no push or remote CI result is claimed yet.
