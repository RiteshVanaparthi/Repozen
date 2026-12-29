# Repozen — User Guide

## 1. Getting Started
1. Visit `/register` to create your account and initial personal workspace.
2. Open **Repositories -> Add repository** to upload a `.zip` archive or connect a GitHub repository (`owner/name`).
3. Wait for asynchronous indexing to reach `ready`. Inspect any skipped files or warnings in the **Overview** tab.

## 2. Exploring Code & Dependencies
- **Code Explorer:** Browse the directory tree, search code text across indexed chunks, search AST symbols by name, and view files with line numbers and imports.
- **Dependencies:** Filter direct vs. transitive packages, inspect introduction chains (when lockfiles provide them), and distinguish **Outdated** packages from **Vulnerable** packages backed by OSV advisories.

## 3. Security Scanning & Finding Triage
1. Click **Run scan** on any `ready` repository to execute Dependency (OSV), Secret (Gitleaks / built-in fallback), and SAST (Semgrep / built-in fallback) checks.
2. Open the **Findings Inbox** to filter by severity, status, category, or search text, and perform bulk updates.
3. Click any finding to view:
   - Source severity vs. Repozen's explainable priority breakdown.
   - Masked secret snippets (raw credentials are never displayed or logged).
   - Status transitions (`open`, `in_review`, `accepted_risk`, `false_positive`, `fixed`, `reopened`), assignee, comments, time-bounded suppressions (with a workspace-member owner, reason, and expiry), and full state history. Request a remediation verification to rerun the finding's scanner; only a successful run with no matching occurrence verifies the finding as fixed.
4. Use **Scans & Compare** on a repository to diff two scans (`new`, `reopened`, `resolved`, `unchanged`).

## 4. Reports & Privacy-First AI
- **Reports:** Export CSV, JSON, SARIF 2.1.0, HTML, or PDF reports with scan provenance (commit SHA, scan time, tool versions, skipped items, limitations).
- **AI Assistant:** Disabled by default. Configure local Ollama or opt-in external OpenAI-compatible AI in **Settings -> AI & Privacy**. Use **Preview outbound payload only** to inspect redacted requests before sending.

## 5. Account Recovery & Invitations
- Request a password reset from **Reset password**. When SMTP is configured, Repozen sends a single-use link that expires after one hour; the API response does not include the token.
- Workspace administrators invite members from **Settings -> Members**. With SMTP configured, invitations are queued for delivery and expire after seven days. Delivery retries automatically; revoking or accepting an invitation discards an unsent message.
- Set finding severity and opt-in email delivery from **Settings -> Notifications**. Email notifications follow the selected severity and retry automatically when the mail relay is temporarily unavailable.
- Development environments without SMTP can expose the reset or invitation link for testing. Production requires a configured TLS-protected SMTP relay.
