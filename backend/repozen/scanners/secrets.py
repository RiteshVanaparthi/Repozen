"""Secret detection using Gitleaks when present, with built-in rules as fallback.

Secret values are never stored. Snippets are masked before they leave the
scanner, and fingerprints use a one-way hash of the matched value.
"""

from __future__ import annotations

import hashlib
import math
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from repozen.config import get_settings
from repozen.logging_setup import get_logger
from repozen.scanners.base import RawFinding
from repozen.scanners.external import MAX_TOOL_OUTPUT_BYTES, parse_json_output, run_tool

logger = get_logger("repozen.scanners.secrets")

MAX_FILE_BYTES = 2_000_000
MAX_FILES = 10_000
MAX_FINDINGS = 2000
SNIPPET_LIMIT = 500

PLACEHOLDER_RE = re.compile(
    r"(?i)(example|sample|dummy|placeholder|changeme|change_me|your[_-]?|"
    r"replace[_-]?me|xxx+|\*\*\*|\.\.\.|process\.env|os\.environ|getenv|"
    r"<[^>]+>|\$\{[^}]+\}|none|null|true|false|test|fake|redacted)"
)


@dataclass
class SecretScanResult:
    findings: list[RawFinding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "succeeded"
    version: str | None = None
    tool: str = "builtin"
    files_scanned: int = 0


@dataclass(frozen=True)
class SecretRule:
    rule_id: str
    title: str
    pattern: re.Pattern[str]
    severity: str
    confidence: str
    description: str
    remediation: str
    group: int = 0
    requires_entropy: bool = False


SECRET_RULES: tuple[SecretRule, ...] = (
    SecretRule(
        "repozen-aws-access-key",
        "AWS access key ID exposed",
        re.compile(r"\b((?:AKIA|ASIA)[0-9A-Z]{16})\b"),
        "critical",
        "high",
        "An AWS access key identifier appears in repository content. Anyone with "
        "the matching secret can use the credentials until they are revoked.",
        "Revoke the key in AWS IAM, audit recent activity, and load credentials "
        "from a secret manager or workload identity instead.",
    ),
    SecretRule(
        "repozen-github-token",
        "GitHub token exposed",
        re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,255}|github_pat_[A-Za-z0-9_]{30,255})\b"),
        "critical",
        "high",
        "A GitHub access token is present in the repository and may grant access "
        "to source code or workflows.",
        "Revoke the token in GitHub settings and replace it with a short-lived, "
        "least-privilege credential stored securely.",
    ),
    SecretRule(
        "repozen-slack-token",
        "Slack token exposed",
        re.compile(r"\b(xox[baprs]-[0-9A-Za-z-]{10,200})\b"),
        "high",
        "high",
        "A Slack API token appears in repository content.",
        "Revoke the token in the Slack admin console and rotate the app secret.",
    ),
    SecretRule(
        "repozen-stripe-secret-key",
        "Stripe secret key exposed",
        re.compile(r"\b(sk_live_[0-9A-Za-z]{20,200})\b"),
        "critical",
        "high",
        "A Stripe live secret key appears in repository content and could allow "
        "payment operations.",
        "Roll the key in the Stripe dashboard and review recent charges and "
        "payout changes.",
    ),
    SecretRule(
        "repozen-google-api-key",
        "Google API key exposed",
        re.compile(r"\b(AIza[0-9A-Za-z_\-]{35})\b"),
        "high",
        "medium",
        "A Google API key appears in repository content. Impact depends on the "
        "key's restrictions and enabled APIs.",
        "Restrict or rotate the key in Google Cloud Console and remove it from "
        "source control.",
    ),
    SecretRule(
        "repozen-private-key",
        "Private key material committed",
        re.compile(
            r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
        ),
        "critical",
        "high",
        "A private key block is present in repository content.",
        "Treat the key as compromised: remove it, rotate the certificate or key "
        "pair, and store private material outside the repository.",
    ),
    SecretRule(
        "repozen-aws-secret-key",
        "AWS secret access key exposed",
        re.compile(
            r"(?i)aws_?secret_?access_?key\s*[:=]\s*['\"]([A-Za-z0-9/+=]{40})['\"]"
        ),
        "critical",
        "high",
        "An AWS secret access key assignment appears in repository content.",
        "Deactivate the access key in AWS IAM and audit for unauthorised use.",
        group=1,
    ),
    SecretRule(
        "repozen-generic-credential",
        "Potential hard-coded credential",
        re.compile(
            r"(?i)(?:api[_-]?key|apikey|secret|token|password|passwd|client[_-]?secret)"
            r"\s*[:=]\s*['\"]([A-Za-z0-9_\-./+=]{16,200})['\"]"
        ),
        "high",
        "low",
        "A credential-like value is assigned in source. This rule uses entropy "
        "and placeholder filtering, but may still produce false positives.",
        "Move the value to a secret manager or environment variable, then rotate "
        "it if it was ever valid.",
        group=1,
        requires_entropy=True,
    ),
)


def shannon_entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for char in value:
        counts[char] = counts.get(char, 0) + 1
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def _mask(value: str) -> str:
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:4]}{'*' * min(12, len(value) - 4)}"


def _read_text(path: Path, root: Path) -> str | None:
    try:
        resolved = path.resolve()
        if not resolved.is_relative_to(root.resolve()):
            return None
        if resolved.is_symlink() or not resolved.is_file():
            return None
        if resolved.stat().st_size > MAX_FILE_BYTES:
            return None
        raw = resolved.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:4096]:
        return None
    return raw.decode("utf-8", errors="replace")


def _masked_line(lines: list[str], line_number: int, secret: str) -> str:
    if not 1 <= line_number <= len(lines):
        return ""
    line = lines[line_number - 1]
    if secret:
        line = line.replace(secret, _mask(secret), 1)
    return line.strip()[:SNIPPET_LIMIT]


def _finding_for_secret(
    *,
    path: str,
    line_number: int,
    rule_id: str,
    title: str,
    severity: str,
    confidence: str,
    description: str,
    remediation: str,
    secret: str,
    snippet: str,
) -> RawFinding:
    return RawFinding(
        category="secret",
        scanner="builtin-secrets",
        rule_id=rule_id,
        title=title,
        severity=severity,
        confidence=confidence,
        description=description,
        remediation=remediation,
        path=path,
        start_line=line_number,
        end_line=line_number,
        snippet=snippet,
        fingerprint_key=hashlib.sha256(secret.encode("utf-8", "replace")).hexdigest()[:24],
        metadata={"detector": "builtin", "secret_type": rule_id.removeprefix("repozen-")},
    )


def _builtin_scan(root: Path, paths: list[tuple[str, int]]) -> SecretScanResult:
    result = SecretScanResult(tool="builtin", status="degraded")
    checked = 0
    for relative, _size in paths:
        if checked >= MAX_FILES or len(result.findings) >= MAX_FINDINGS:
            result.warnings.append("Secret scan truncated at the configured file limit")
            break
        file_path = root / relative
        text = _read_text(file_path, root)
        if text is None:
            continue
        checked += 1
        lines = text.splitlines()
        for rule in SECRET_RULES:
            for match in rule.pattern.finditer(text):
                if len(result.findings) >= MAX_FINDINGS:
                    break
                secret = (
                    match.group(rule.group)
                    if rule.group <= (match.lastindex or 0)
                    else match.group(0)
                )
                if not secret or len(secret) < 8:
                    continue
                if rule.requires_entropy and (
                    PLACEHOLDER_RE.search(secret) or shannon_entropy(secret) < 3.3
                ):
                    continue
                line_number = text.count("\n", 0, match.start()) + 1
                snippet = _masked_line(lines, line_number, secret)
                result.findings.append(
                    _finding_for_secret(
                        path=relative,
                        line_number=line_number,
                        rule_id=rule.rule_id,
                        title=rule.title,
                        severity=rule.severity,
                        confidence=rule.confidence,
                        description=rule.description,
                        remediation=rule.remediation,
                        secret=secret,
                        snippet=snippet,
                    )
                )
    result.files_scanned = checked
    return result


def _gitleaks_scan(root: Path) -> SecretScanResult | None:
    settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="repozen-gitleaks-") as temp:
        report_path = Path(temp) / "report.json"
        args = [
            "detect",
            "--no-git",
            "--source",
            ".",
            "--report-format",
            "json",
            "--report-path",
            str(report_path),
            "--exit-code",
            "0",
            "--redact",
            "--no-banner",
        ]
        tool = run_tool(
            settings.gitleaks_path,
            args,
            cwd=root,
            timeout_seconds=min(settings.scanner_timeout_seconds, 300),
        )
        if not tool.available:
            return None
        result = SecretScanResult(tool="gitleaks", version=tool.version, status="succeeded")
        if not report_path.exists():
            if tool.error:
                result.status = "failed"
                result.warnings.append(tool.error)
            else:
                result.status = "degraded"
                result.warnings.append("Gitleaks did not produce a report")
            return result
        try:
            raw = report_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            result.status = "failed"
            result.warnings.append(f"Could not read Gitleaks report: {exc}")
            return result
        data = parse_json_output(raw[:MAX_TOOL_OUTPUT_BYTES])
        if data is None:
            result.status = "degraded"
            result.warnings.append("Gitleaks report was not valid JSON")
            return result
        leaks = data if isinstance(data, list) else data.get("findings") or data.get("leaks") or []
        for leak in leaks[:MAX_FINDINGS]:
            if not isinstance(leak, dict):
                continue
            path = str(leak.get("File") or leak.get("file") or "").replace("\\", "/")
            secret = str(leak.get("Secret") or leak.get("secret") or "")
            line_number = int(leak.get("StartLine") or leak.get("startLine") or 0)
            rule_id = str(leak.get("RuleID") or leak.get("ruleId") or "gitleaks")
            description = str(leak.get("Description") or "A secret was detected")
            snippet = str(leak.get("Match") or leak.get("Line") or "")
            if secret and snippet:
                snippet = snippet.replace(secret, _mask(secret))
            result.findings.append(
                RawFinding(
                    category="secret",
                    scanner="gitleaks",
                    rule_id=f"gitleaks:{rule_id}"[:200],
                    title=description[:500] or "Secret detected",
                    severity="critical",
                    confidence="high",
                    description=(
                        f"Gitleaks detected a {rule_id} credential. The value has been "
                        "redacted from this report."
                    ),
                    remediation=(
                        "Treat the credential as compromised, revoke or rotate it, and "
                        "remove it from git history before re-enabling the repository."
                    ),
                    path=path[:900] or None,
                    start_line=line_number or None,
                    end_line=int(leak.get("EndLine") or line_number or 0) or None,
                    snippet=snippet[:SNIPPET_LIMIT],
                    fingerprint_key=hashlib.sha256(
                        (secret or f"{path}:{line_number}:{rule_id}").encode("utf-8", "replace")
                    ).hexdigest()[:24],
                    metadata={"detector": "gitleaks", "secret_type": rule_id[:100]},
                )
            )
        return result


def scan_secrets(root: Path, paths: list[tuple[str, int]]) -> SecretScanResult:
    settings = get_settings()
    if settings.gitleaks_path:
        external = _gitleaks_scan(root)
        if external is not None:
            if external.status == "succeeded":
                return external
            fallback = _builtin_scan(root, paths)
            fallback.warnings = [*external.warnings, *fallback.warnings]
            fallback.warnings.append(
                "Gitleaks unavailable or failed; built-in secret rules were used"
            )
            fallback.status = "degraded"
            return fallback
    if not settings.builtin_scanners:
        return SecretScanResult(
            status="skipped",
            warnings=["Gitleaks is not installed and built-in scanners are disabled"],
        )
    result = _builtin_scan(root, paths)
    if not settings.gitleaks_path:
        result.warnings.append("Gitleaks is not configured; built-in secret rules were used")
    else:
        result.warnings.append("Gitleaks is not installed; built-in secret rules were used")
    return result
