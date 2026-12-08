"""Static analysis using a pinned Semgrep ruleset, with a portable fallback.

Semgrep runs against a bundled ruleset, not a remote registry, so scanning is
deterministic and never fetches attacker-controlled configuration. The parser
does not execute repository code.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from repozen.config import get_settings
from repozen.scanners.base import RawFinding
from repozen.scanners.external import parse_json_output, run_tool

MAX_FILE_BYTES = 1_000_000
MAX_FILES = 8000
MAX_FINDINGS = 3000
SEMGREP_RULES = Path(__file__).parent / "rules" / "semgrep.yml"


@dataclass
class SastScanResult:
    findings: list[RawFinding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "succeeded"
    version: str | None = None
    tool: str = "builtin"
    files_scanned: int = 0


@dataclass(frozen=True)
class SastRule:
    rule_id: str
    title: str
    pattern: re.Pattern[str]
    severity: str
    confidence: str
    description: str
    remediation: str
    languages: tuple[str, ...]


SAST_RULES: tuple[SastRule, ...] = (
    SastRule(
        "repozen-py-eval",
        "Dynamic code evaluation with eval()",
        re.compile(r"(?<![\w.])eval\s*\("),
        "high",
        "medium",
        "Calling eval() on dynamic input can execute arbitrary Python code.",
        "Replace eval with an explicit parser or a fixed mapping of allowed operations.",
        ("Python",),
    ),
    SastRule(
        "repozen-py-exec",
        "Dynamic code execution with exec()",
        re.compile(r"(?<![\w.])exec\s*\("),
        "high",
        "medium",
        "exec() executes arbitrary Python statements and is dangerous with untrusted input.",
        "Remove dynamic code execution or run it in a strictly isolated sandbox.",
        ("Python",),
    ),
    SastRule(
        "repozen-py-shell-true",
        "Subprocess invoked with shell=True",
        re.compile(r"subprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True", re.DOTALL),
        "high",
        "high",
        "A shell expands metacharacters in the command string, enabling command injection.",
        "Pass an argument list and keep shell=False; validate any user-supplied arguments.",
        ("Python",),
    ),
    SastRule(
        "repozen-py-yaml-load",
        "Unsafe YAML load",
        re.compile(r"(?<!safe_)\byaml\.load\s*\("),
        "high",
        "medium",
        "yaml.load without SafeLoader can construct arbitrary objects from untrusted data.",
        "Use yaml.safe_load or pass Loader=yaml.SafeLoader.",
        ("Python",),
    ),
    SastRule(
        "repozen-py-pickle",
        "Unpickling untrusted data",
        re.compile(r"\bpickle\.loads?\s*\("),
        "high",
        "medium",
        "Unpickling data can execute arbitrary code during object construction.",
        "Use a data-only serialisation format such as JSON and validate the schema.",
        ("Python",),
    ),
    SastRule(
        "repozen-tls-verify-disabled",
        "TLS certificate verification disabled",
        re.compile(r"\b(?:requests|httpx)\.[A-Za-z_]+\([^)]*verify\s*=\s*False", re.DOTALL),
        "high",
        "high",
        "Disabling certificate verification allows man-in-the-middle attacks.",
        "Remove verify=False and fix the trust store instead.",
        ("Python",),
    ),
    SastRule(
        "repozen-js-eval",
        "Dynamic code evaluation with eval()",
        re.compile(r"(?<![\w.])eval\s*\("),
        "high",
        "medium",
        "eval() executes arbitrary JavaScript in the current context.",
        "Parse data explicitly or use JSON.parse for JSON input.",
        ("JavaScript", "TypeScript"),
    ),
    SastRule(
        "repozen-js-function-constructor",
        "Dynamic function construction",
        re.compile(r"\bnew\s+Function\s*\("),
        "high",
        "medium",
        "The Function constructor compiles strings into executable JavaScript.",
        "Replace dynamic function construction with ordinary functions and validated data.",
        ("JavaScript", "TypeScript"),
    ),
    SastRule(
        "repozen-js-innerhtml",
        "Unsanitised innerHTML assignment",
        re.compile(r"\.innerHTML\s*=\s*(?!['\"`]\s*['\"`])"),
        "medium",
        "low",
        "Assigning dynamic content to innerHTML can introduce cross-site scripting.",
        "Use textContent, or sanitise with a maintained library such as DOMPurify.",
        ("JavaScript", "TypeScript"),
    ),
    SastRule(
        "repozen-js-child-process",
        "Shell command executed via child_process",
        re.compile(r"child_process\s*\.\s*(?:exec|execSync)\s*\("),
        "high",
        "medium",
        "exec runs a shell command and can be vulnerable to command injection.",
        "Use execFile or spawn with a fixed argument list.",
        ("JavaScript", "TypeScript"),
    ),
    SastRule(
        "repozen-java-runtime-exec",
        "Runtime.exec command execution",
        re.compile(r"Runtime\.getRuntime\(\)\.exec\s*\("),
        "high",
        "medium",
        "Runtime.exec can expose command injection when arguments include user input.",
        "Use ProcessBuilder with a validated argument list.",
        ("Java",),
    ),
    SastRule(
        "repozen-go-exec-command",
        "Shell invocation in Go",
        re.compile(r'exec\.Command\s*\(\s*"(?:sh|bash|cmd|powershell)"'),
        "high",
        "medium",
        "Invoking a shell from Go can enable command injection.",
        "Invoke the target binary directly and pass arguments separately.",
        ("Go",),
    ),
)


def _safe_read(path: Path, root: Path) -> str | None:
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


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _builtin_scan(
    root: Path, paths: list[tuple[str, int, str]]
) -> SastScanResult:
    result = SastScanResult(tool="builtin", status="degraded")
    checked = 0
    for relative, _size, language in paths:
        if checked >= MAX_FILES or len(result.findings) >= MAX_FINDINGS:
            result.warnings.append("SAST scan truncated at the configured file limit")
            break
        text = _safe_read(root / relative, root)
        if text is None:
            continue
        checked += 1
        lines = text.splitlines()
        for rule in SAST_RULES:
            if language not in rule.languages:
                continue
            for match in rule.pattern.finditer(text):
                if len(result.findings) >= MAX_FINDINGS:
                    break
                line_number = _line_number(text, match.start())
                end_line = _line_number(text, match.end())
                snippet = "\n".join(lines[line_number - 1 : min(end_line, line_number + 3)])[:1200]
                result.findings.append(
                    RawFinding(
                        category="sast",
                        scanner="builtin-sast",
                        rule_id=rule.rule_id,
                        title=rule.title,
                        severity=rule.severity,
                        confidence=rule.confidence,
                        description=rule.description,
                        remediation=rule.remediation,
                        path=relative,
                        start_line=line_number,
                        end_line=max(line_number, end_line),
                        snippet=snippet,
                        fingerprint_key=re.sub(r"\s+", " ", match.group(0))[:200],
                        metadata={"detector": "builtin", "language": language},
                    )
                )
    result.files_scanned = checked
    return result


def _semgrep_scan(root: Path) -> SastScanResult | None:
    settings = get_settings()
    if not SEMGREP_RULES.exists():
        return None
    tool = run_tool(
        settings.semgrep_path,
        [
            "scan",
            "--json",
            "--quiet",
            "--metrics",
            "off",
            "--config",
            str(SEMGREP_RULES),
            "--timeout",
            "60",
            "--max-target-bytes",
            "2000000",
            "--jobs",
            "2",
            ".",
        ],
        cwd=root,
        timeout_seconds=min(settings.scanner_timeout_seconds, 600),
    )
    if not tool.available:
        return None
    result = SastScanResult(tool="semgrep", version=tool.version, status="succeeded")
    data = parse_json_output(tool.stdout)
    if data is None:
        result.status = "failed" if tool.error else "degraded"
        result.warnings.append(tool.error or "Semgrep returned unparseable output")
        return result
    severity_map = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}
    for item in (data.get("results") or [])[:MAX_FINDINGS]:
        if not isinstance(item, dict):
            continue
        extra = item.get("extra") or {}
        metadata = extra.get("metadata") or {}
        raw_severity = str(extra.get("severity") or "WARNING").upper()
        severity = str(metadata.get("repozen_severity") or severity_map.get(raw_severity, "medium"))
        if severity not in {"critical", "high", "medium", "low", "info"}:
            severity = severity_map.get(raw_severity, "medium")
        confidence = str(metadata.get("repozen_confidence") or "medium")
        if confidence not in {"high", "medium", "low"}:
            confidence = "medium"
        path = str(item.get("path") or "")
        if path.startswith(str(root)):
            with contextlib.suppress(ValueError):
                path = str(Path(path).resolve().relative_to(root.resolve()))
        path = path.replace("\\", "/").removeprefix("./")
        start = item.get("start") or {}
        end = item.get("end") or {}
        start_line = int(start.get("line") or 0) or None
        end_line = int(end.get("line") or 0) or start_line
        rule_id = str(item.get("check_id") or "semgrep")[:200]
        message = str(extra.get("message") or "Static analysis rule matched")
        snippet = str(extra.get("lines") or "").strip()[:1200] or None
        result.findings.append(
            RawFinding(
                category="sast",
                scanner="semgrep",
                rule_id=rule_id,
                title=message.splitlines()[0][:500],
                severity=severity,
                confidence=confidence,
                description=message[:4000],
                remediation=str(
                    metadata.get("remediation")
                    or "Review the matched code and apply the rule guidance."
                )[:2000],
                path=path[:900] or None,
                start_line=start_line,
                end_line=end_line,
                snippet=snippet,
                fingerprint_key=hashlib.sha256(
                    f"{rule_id}:{path}:{message}".encode("utf-8", "replace")
                ).hexdigest()[:24],
                metadata={
                    "detector": "semgrep",
                    "language": str(extra.get("language") or ""),
                    "cwe": metadata.get("cwe"),
                },
            )
        )
    if tool.exit_code not in {0, 1} and not result.findings:
        result.status = "failed"
        result.warnings.append(tool.error or f"Semgrep exited with code {tool.exit_code}")
    return result


def scan_sast(
    root: Path, paths: list[tuple[str, int, str]]
) -> SastScanResult:
    settings = get_settings()
    if settings.semgrep_path:
        external = _semgrep_scan(root)
        if external is not None:
            if external.status == "succeeded":
                return external
            fallback = _builtin_scan(root, paths)
            fallback.warnings = [*external.warnings, *fallback.warnings]
            fallback.warnings.append("Semgrep unavailable or failed; built-in SAST rules were used")
            fallback.status = "degraded"
            return fallback
    if not settings.builtin_scanners:
        return SastScanResult(
            status="skipped",
            warnings=["Semgrep is not installed and built-in scanners are disabled"],
        )
    result = _builtin_scan(root, paths)
    if settings.semgrep_path:
        result.warnings.append("Semgrep is not installed; built-in SAST rules were used")
    else:
        result.warnings.append("Semgrep is not configured; built-in SAST rules were used")
    return result
