# Repozen — Threat Model

All repository archives, source files, manifest files, commit messages, and webhook payloads are treated as **untrusted attacker-controlled input**.

| Threat | Attack Vector | Mitigation in Repozen |
|---|---|---|
| **Path traversal & symlink escape** | Malicious ZIP/tar entries (`../../etc/passwd`, Windows drives, symlinks pointing outside root) | `safe_relative_path`, `_safe_destination` canonicalisation check, rejection of symlinks/hardlinks/special device files in `ingestion/archive.py`, `followlinks=False` everywhere |
| **Archive bombs / DoS** | Zip/gzip bombs, millions of entries, oversized files | Hard caps on entry count (`repo_max_files`), single file size (`archive_max_file_mb`), uncompressed total (`repo_max_total_uncompressed_mb`), compression ratio (`repo_max_compression_ratio`), extraction timeout, and workspace upload quotas |
| **Arbitrary code execution** | Malicious `postinstall` scripts, `setup.py`, Semgrep remote configs, shell injection | Never execute repository code/hooks/tests; GitHub fetched via tarball API (not git hooks); Semgrep uses pinned local `rules/semgrep.yml` with `shell=False` and sanitised environment |
| **Secret leakage** | Committed secrets printed to logs, UI, notifications, exports, or AI prompts | Central `redact_text` & `mask_secret` in logging formatter, exceptions, API responses, exports, and outbound AI payloads; Gitleaks `--redact`; secrets hashed for fingerprints |
| **SSRF** | User-supplied external AI base URLs or GitHub redirects pointing to `127.0.0.1`, RFC1918, `169.254.169.254` | `validate_base_url` requires HTTPS + DNS resolution to public IPs only for external AI; GitHub archive redirects are followed only after validating HTTPS, port, and the exact GitHub host suffix allowlist, with credentials stripped before the redirected request |
| **Prompt injection** | Instructions hidden in READMEs, comments, or source files | `SYSTEM_PROMPT` explicitly marks repository content as untrusted data; AI outputs are advisory only and never execute commands, modify files, or suppress findings |
| **External AI data exfiltration** | Sending private source code to third-party LLMs unintentionally | External AI is disabled by default; requires workspace setting `allow_external_ai`, provider `external_enabled`, and admin disclosure acknowledgement; outbound payloads are redacted |
| **Cross-tenant data access (IDOR)** | Accessing another workspace's repos, scans, findings, or settings | Every route calls `require_workspace` / `require_repository` with server-side role checks; negative cross-workspace tests enforced in CI |
| **CSRF & XSS** | Cross-site state-changing requests; malicious code/finding text rendered in browser | Double-submit CSRF cookie + `X-CSRF-Token` + Origin allowlist; React JSX escaping (no unsafe HTML injection); `Content-Security-Policy` and security headers; CSV formula injection neutralisation |
| **Webhook forgery & replay** | Unsigned or replayed GitHub webhook deliveries | HMAC-SHA256 constant-time verification (`X-Hub-Signature-256`) and unique `WebhookEvent.delivery_id` deduplication |
| **Brute force & credential theft** | Password guessing, token theft | Argon2id password hashing, SHA-256 hashed session tokens in `HttpOnly` cookies, per-email/IP rate limiting, session revocation on password change |
