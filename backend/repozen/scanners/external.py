"""Safe wrappers for optional external scanner binaries.

Tools are invoked without a shell, with a sanitized environment and a hard
timeout. A missing tool is a normal, reportable state rather than an error.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from repozen.logging_setup import get_logger
from repozen.security import redact_text

logger = get_logger("repozen.scanners.external")

MAX_TOOL_OUTPUT_BYTES = 20_000_000


@dataclass
class ToolResult:
    available: bool
    ok: bool
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    version: str | None = None
    error: str | None = None
    timed_out: bool = False
    warnings: list[str] = field(default_factory=list)


def resolve_tool(path: str) -> str | None:
    if not path:
        return None
    if Path(path).is_absolute():
        candidate = Path(path)
        return str(candidate) if candidate.is_file() else None
    return shutil.which(path)


def tool_version(path: str) -> str | None:
    executable = resolve_tool(path)
    if not executable:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="repozen-tool-") as home:
            completed = subprocess.run(
                [executable, "--version"],
                capture_output=True,
                timeout=15,
                check=False,
                shell=False,
                env=_isolated_env(home),
            )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    output = (completed.stdout or completed.stderr or b"").decode("utf-8", "replace")
    first = output.strip().splitlines()[0] if output.strip() else ""
    return first[:120] or None


def _safe_env() -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "NO_COLOR": "1",
        "CI": "1",
        "SEMGREP_SEND_METRICS": "off",
    }
    # Keep the tool's own config/cache isolated from the operator's home.
    for name in ("TMPDIR", "TEMP", "TMP"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


def _isolated_env(home: str) -> dict[str, str]:
    env = _safe_env()
    env["HOME"] = home
    env["XDG_CONFIG_HOME"] = str(Path(home) / "config")
    env["XDG_CACHE_HOME"] = str(Path(home) / "cache")
    return env


def run_tool(
    executable_path: str,
    args: list[str],
    *,
    cwd: Path,
    timeout_seconds: int,
) -> ToolResult:
    executable = resolve_tool(executable_path)
    if not executable:
        return ToolResult(available=False, ok=False, error="Scanner executable not found")
    version = tool_version(executable_path)
    with tempfile.TemporaryDirectory(prefix="repozen-tool-") as home:
        env = _isolated_env(home)
        try:
            completed = subprocess.run(
                [executable, *args],
                cwd=str(cwd),
                capture_output=True,
                timeout=max(10, timeout_seconds),
                check=False,
                shell=False,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or b"").decode("utf-8", "replace")[:MAX_TOOL_OUTPUT_BYTES]
            return ToolResult(
                available=True,
                ok=False,
                stdout=stdout,
                timed_out=True,
                version=version,
                error=f"Scanner timed out after {timeout_seconds} seconds",
            )
        except OSError as exc:
            return ToolResult(
                available=True,
                ok=False,
                version=version,
                error=redact_text(str(exc), max_length=400),
            )
    stdout = (completed.stdout or b"")[:MAX_TOOL_OUTPUT_BYTES].decode("utf-8", "replace")
    stderr = (completed.stderr or b"")[:MAX_TOOL_OUTPUT_BYTES].decode("utf-8", "replace")
    result = ToolResult(
        available=True,
        ok=completed.returncode == 0,
        stdout=stdout,
        stderr=stderr,
        exit_code=completed.returncode,
        version=version,
    )
    if completed.returncode not in {0, 1}:
        result.error = redact_text(
            (stderr.strip() or f"Scanner exited with code {completed.returncode}")[:600],
            max_length=600,
        )
    return result


def parse_json_output(raw: str) -> Any | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Tools occasionally print log lines before the JSON document.
        start = min(
            (raw.find("{") if raw.find("{") >= 0 else len(raw)),
            (raw.find("[") if raw.find("[") >= 0 else len(raw)),
        )
        if start >= len(raw):
            return None
        try:
            return json.loads(raw[start:])
        except json.JSONDecodeError:
            return None
