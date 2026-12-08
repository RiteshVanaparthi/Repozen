# ADR 0003: Privacy-First AI and Optional External Scanners

- **Status:** Accepted
- **Context:** Private repositories often contain proprietary logic and credentials; users may also run Repozen without external AI keys or optional scanner binaries (`gitleaks`, `semgrep`).
- **Decision:**
  1. Core indexing, search, dependency parsing, scanning, triage, and reporting work with zero AI configuration.
  2. External OpenAI-compatible AI providers are disabled by default, require explicit workspace-level enablement + disclosure acknowledgement + public HTTPS SSRF validation, and all outbound prompts pass through `redact_text`.
  3. External scanners (`gitleaks`, `semgrep`) run via `shell=False` with isolated temp environments and degrade transparently to documented built-in rulesets (recording `degraded`/`skipped` status and warnings) rather than failing silently or faking tool execution.
- **Consequences:** Predictable privacy guarantees and honest coverage reporting.
