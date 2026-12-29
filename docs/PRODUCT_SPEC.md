# Repozen — Product Specification

> **Working tagline:** Understand code. Find risk. Fix with confidence.
>
> **Category:** AI-assisted repository intelligence and application security platform
>
> **Note:** "Repozen" is a working project name; trademark and domain clearance should be performed prior to commercial release.

## 1. Product Purpose & Principles

Repozen helps engineers onboard to unfamiliar repositories, discover dependency, secret, and static-analysis risks, prioritize remediation with explainable scoring, and review grounded AI explanations.

### Core Principles
1. **Evidence before explanation:** Every finding and AI answer ties back to scanner output, file/line evidence, dependency records, or OSV advisories.
2. **No false certainty:** Scanner severity, confidence, and Repozen priority score are shown separately with transparent factor breakdowns.
3. **Privacy by default:** External AI is disabled by default and requires explicit workspace-level opt-in and disclosure acknowledgement. Secrets are masked in UI, logs, notifications, and exports.
4. **Human approval for changes:** AI may draft explanations or reviewable unified diffs, never auto-apply patches, create PRs, or suppress findings automatically.
5. **Useful without AI:** Repository onboarding, indexing, code/symbol search, dependency inventory, scanning, triage, and reporting operate deterministically without LLM credentials.
6. **Honest coverage:** Missing external tools (`gitleaks`, `semgrep`), skipped files, partial results, and unsupported lockfiles are explicitly surfaced as warnings/degraded states.

## 2. User Roles & Tenancy

Every tenant-owned entity is scoped to a `Workspace`:
- **Owner:** Full control over workspace lifecycle, members, repositories, integrations, policy, retention, and AI settings.
- **Admin:** Manages members, repositories, integrations, and workspace settings.
- **Developer:** Onboards permitted repositories, triggers/cancels scans, triages findings, adds comments/suppressions, and uses code intelligence.
- **Viewer:** Read-only access to repositories, explorer, findings, scans, reports, and AI Q&A.

## 3. Core Capabilities

- **Authentication & Workspaces:** Argon2id password hashing, revocable HTTP-only session cookies, CSRF double-submit + Origin allowlist protection, password reset flow, single-use expiring invitations, rate limiting, and audit logs.
- **Repository Onboarding:** ZIP archive upload, GitHub repository connection (via workspace PAT / GitHub App token), and development-only local path ingestion.
- **Codebase Intelligence:** Safe extraction, `.gitignore`/`.repozenignore` filtering, Tree-sitter AST symbol & import extraction (with regex fallback), chunked text search, file tree, syntax-highlighted code viewer, and deterministic architecture summaries.
- **Security Intelligence:**
  - *Dependencies:* Manifest/lockfile parsing (npm `package-lock.json` v1/v2/v3, Yarn Classic/Berry, pnpm v6/v9, PyPI/Poetry, Maven/Gradle, Go, Cargo), OSV vulnerability lookups with bounded TTL cache, separate outdated version checks, dependency path attribution.
  - *Secrets:* Gitleaks adapter with masked-value fallback detector; never verifies or leaks raw credentials.
  - *Static Analysis:* Semgrep adapter with pinned local ruleset (`semgrep.yml`) and portable regex fallback.
- **Findings Workflow:** Unified inbox, stable SHA-256 fingerprints, cross-scan occurrence tracking, automatic fix/reopen lifecycle, bulk triage, comments, time-bounded suppressions, explainable priority scoring, scan comparison, and CSV/JSON/SARIF 2.1.0/HTML/PDF exports with provenance.
- **AI Assistance:** Local Ollama or explicit opt-in OpenAI-compatible provider, retrieval-augmented citations, outbound redaction & payload preview, prompt-injection framing, and reviewable diff drafts.
- **GitHub Automation:** Signed webhook ingestion (`X-Hub-Signature-256`) with delivery-ID deduplication, push/PR-triggered scans, and opt-in PR summary comments.
