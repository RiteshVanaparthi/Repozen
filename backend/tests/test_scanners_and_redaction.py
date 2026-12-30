"""Scanner adapter, OSV caching, finding lifecycle, priority scoring and redaction tests."""

from __future__ import annotations

import io
import json
import logging
import zipfile
from pathlib import Path

from conftest import (
    csrf_headers,
    register,
    synthetic_aws_access_key,
    synthetic_github_token,
    workspace_id,
)
from fastapi.testclient import TestClient

from repozen.jobs.queue import wait_for_job
from repozen.logging_setup import JsonFormatter
from repozen.models import Dependency
from repozen.scanners.base import RawFinding, compute_priority
from repozen.scanners.cvss import cvss_v3_score, severity_from_score
from repozen.scanners.external import ToolResult
from repozen.scanners.osv import advisory_severity, resolve_vulnerabilities
from repozen.scanners.sast import scan_sast
from repozen.scanners.secrets import scan_secrets
from repozen.security import redact_text, redact_url

API = "/api/v1"


class _FakeOsvClient:
    def __init__(self) -> None:
        self.batch_calls = 0
        self.detail_calls = 0

    def query_batch(self, queries):
        self.batch_calls += 1
        return [{"vulns": [{"id": "GHSA-test-1234"}]} for _ in queries]

    def get_vuln(self, vuln_id: str):
        self.detail_calls += 1
        return {
            "id": vuln_id,
            "aliases": ["CVE-2024-99999"],
            "summary": "Prototype pollution",
            "details": "Test advisory details",
            "database_specific": {"severity": "HIGH"},
            "affected": [
                {
                    "package": {"ecosystem": "npm", "name": "lodash"},
                    "ranges": [
                        {
                            "type": "SEMVER",
                            "events": [{"introduced": "0"}, {"fixed": "4.17.21"}],
                        }
                    ],
                }
            ],
            "references": [{"type": "ADVISORY", "url": "https://osv.dev/vulnerability/GHSA-test-1234"}],
        }

    def close(self) -> None:
        return None


def test_cvss_vector_and_osv_cache(client: TestClient) -> None:
    score = cvss_v3_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")
    assert score == 9.8
    assert severity_from_score(score) == "critical"

    sev, conf = advisory_severity(
        {"severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}]}
    )
    assert sev == "critical" and conf == "high"

    from repozen.db import session_scope

    with session_scope() as db:
        dep = Dependency(
            repository_id="r1",
            snapshot_id="s1",
            ecosystem="npm",
            name="lodash",
            version="4.17.20",
            direct=True,
            scope="runtime",
            manifest_path="package.json",
        )
        fake = _FakeOsvClient()
        res1 = resolve_vulnerabilities(db, [dep], client=fake)  # type: ignore[arg-type]
        assert res1.complete is True
        assert fake.batch_calls == 1
        assert len(res1.vulns_by_package[("npm", "lodash", "4.17.20")]) == 1

        # Second call hits AdvisoryCache
        res2 = resolve_vulnerabilities(db, [dep], client=fake)  # type: ignore[arg-type]
        assert res2.cache_hits == 1
        assert fake.batch_calls == 1


def test_external_scanner_adapters_fallback_and_errors(tmp_path: Path, monkeypatch) -> None:
    sample = tmp_path / "app.py"
    sample.write_text('API_KEY = "Xk9mQ2vLp7Rt4Wz8Bn3Yc6"\neval(x)\n', encoding="utf-8")

    # 1. Binary unavailable -> degrades cleanly to builtin rules
    monkeypatch.setattr(
        "repozen.scanners.secrets.run_tool",
        lambda *_args, **_kw: ToolResult(available=False, ok=False, error="not found"),
    )
    sec_missing = scan_secrets(tmp_path, [("app.py", sample.stat().st_size)])
    assert sec_missing.status == "degraded"
    assert sec_missing.tool == "builtin"
    assert len(sec_missing.findings) == 1
    assert "Xk9mQ2" not in (sec_missing.findings[0].snippet or "")

    # 2. Semgrep timeout -> degrades cleanly to builtin SAST
    monkeypatch.setattr(
        "repozen.scanners.sast.run_tool",
        lambda *_args, **_kw: ToolResult(
            available=True, ok=False, timed_out=True, error="Scanner timed out"
        ),
    )
    sast_timeout = scan_sast(tmp_path, [("app.py", sample.stat().st_size, "Python")])
    assert sast_timeout.status == "degraded"
    assert any("timed out" in w.lower() for w in sast_timeout.warnings)
    assert any(f.rule_id == "repozen-py-eval" for f in sast_timeout.findings)

    # 3. Semgrep malformed JSON -> degrades cleanly
    monkeypatch.setattr(
        "repozen.scanners.sast.run_tool",
        lambda *_args, **_kw: ToolResult(available=True, ok=True, stdout="{bad json"),
    )
    sast_bad_json = scan_sast(tmp_path, [("app.py", sample.stat().st_size, "Python")])
    assert sast_bad_json.status == "degraded"

    # 4. Semgrep valid JSON fixture
    fixture = {
        "results": [
            {
                "check_id": "repozen-python-eval",
                "path": "app.py",
                "start": {"line": 2},
                "end": {"line": 2},
                "extra": {
                    "severity": "ERROR",
                    "message": "Avoid eval()",
                    "lines": "eval(x)",
                    "metadata": {"repozen_severity": "high", "repozen_confidence": "high"},
                },
            }
        ]
    }
    monkeypatch.setattr(
        "repozen.scanners.sast.run_tool",
        lambda *_args, **_kw: ToolResult(
            available=True, ok=True, version="1.90.0", stdout=json.dumps(fixture)
        ),
    )
    sast_ok = scan_sast(tmp_path, [("app.py", sample.stat().st_size, "Python")])
    assert sast_ok.status == "succeeded"
    assert sast_ok.tool == "semgrep"
    assert len(sast_ok.findings) == 1


def test_finding_priority_and_secret_redaction() -> None:
    p_direct, factors = compute_priority(
        severity="high",
        confidence="high",
        category="dependency",
        direct=True,
        fix_available=True,
    )
    p_transitive, _ = compute_priority(
        severity="high",
        confidence="high",
        category="dependency",
        direct=False,
        fix_available=False,
        chain_length=5,
    )
    assert p_direct > p_transitive
    assert any("Direct dependency" in f["label"] for f in factors)

    # Ensure raw secrets never survive redaction or JSON logging
    fake_gh = synthetic_github_token()
    fake_aws = synthetic_aws_access_key()
    raw_msg = f"Failed using token={fake_gh} key={fake_aws}"
    assert fake_gh not in redact_text(raw_msg)
    assert fake_aws not in redact_text(raw_msg)

    formatter = JsonFormatter()
    record = logging.LogRecord("repozen.test", logging.INFO, __file__, 1, raw_msg, (), None)
    formatted = formatter.format(record)
    assert fake_gh not in formatted
    assert fake_aws not in formatted

    # Database and cache connection strings use non-HTTP schemes and may
    # use an empty username (for example Redis ACL password-only URLs).
    db_value = "db" + "-secret" + "-83af"
    redis_value = "redis" + "-secret" + "-17bc"
    connection_urls = (
        f"postgresql+psycopg://repozen:{db_value}@db.internal:5432/repozen",
        f"redis://:{redis_value}@cache.internal:6379/0",
    )
    for connection_url, secret in zip(connection_urls, (db_value, redis_value), strict=True):
        safe_text = redact_text(f"connection failed: {connection_url}")
        safe_url = redact_url(connection_url)
        assert secret not in safe_text
        assert secret not in (safe_url or "")
        assert "***@" in safe_text
        assert "***@" in (safe_url or "")

    assert redact_url("https://example.test/path") == "https://example.test/path"

    # Fingerprint stability across line shifts
    f1 = RawFinding(
        category="sast",
        scanner="builtin-sast",
        rule_id="repozen-py-eval",
        title="eval",
        path="app.py",
        start_line=5,
        fingerprint_key="eval(x)",
    )
    f2 = RawFinding(
        category="sast",
        scanner="builtin-sast",
        rule_id="repozen-py-eval",
        title="eval",
        path="app.py",
        start_line=20,
        fingerprint_key="eval(x)",
    )
    assert f1.fingerprint() == f2.fingerprint()


def test_finding_auto_fixed_and_reopened_lifecycle(client: TestClient) -> None:
    def make_zip(code: str) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("app.py", code)
        return buf.getvalue()

    data = register(client)
    ws = workspace_id(data)
    hdrs = csrf_headers(client)

    # Upload vulnerable version
    up = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("app.zip", make_zip("def f(x):\n    return eval(x)\n"), "application/zip")},
        headers=hdrs,
    )
    assert up.status_code == 202
    repo_id = up.json()["repository"]["id"]
    wait_for_job(up.json()["job"]["id"], timeout=30)

    s1 = client.post(f"{API}/repositories/{repo_id}/scans", json={}, headers=hdrs).json()
    j1 = wait_for_job(s1["job"]["id"], timeout=30)
    assert j1 and j1.status == "succeeded"

    findings = client.get(f"{API}/repositories/{repo_id}/findings").json()["items"]
    assert len(findings) == 1
    assert findings[0]["status"] == "open"
    fid = findings[0]["id"]

    # Replace archive on disk with clean code and re-index + scan -> finding marked fixed
    from repozen.storage import zip_path

    zip_path(repo_id).write_bytes(make_zip("def f(x):\n    return str(x)\n"))
    ri = client.post(
        f"{API}/repositories/{repo_id}/index", params={"force": "true"}, headers=hdrs
    ).json()
    wait_for_job(ri["job"]["id"], timeout=30)

    s2 = client.post(f"{API}/repositories/{repo_id}/scans", json={}, headers=hdrs).json()
    j2 = wait_for_job(s2["job"]["id"], timeout=30)
    assert j2 and j2.status == "succeeded"
    scan2 = client.get(f"{API}/scans/{s2['scan']['id']}").json()
    assert scan2["stats"]["fixed_findings"] == 1
    assert client.get(f"{API}/findings/{fid}").json()["status"] == "fixed"

    # Re-introduce eval(x) -> finding automatically reopened!
    zip_path(repo_id).write_bytes(make_zip("def f(x):\n    return eval(x)\n"))
    ri2 = client.post(
        f"{API}/repositories/{repo_id}/index", params={"force": "true"}, headers=hdrs
    ).json()
    wait_for_job(ri2["job"]["id"], timeout=30)

    s3 = client.post(f"{API}/repositories/{repo_id}/scans", json={}, headers=hdrs).json()
    j3 = wait_for_job(s3["job"]["id"], timeout=30)
    assert j3 and j3.status == "succeeded"
    reloaded = client.get(f"{API}/findings/{fid}").json()
    assert reloaded["status"] == "reopened"
    assert reloaded["occurrence_count"] == 2


def test_tool_version_uses_isolated_home_and_ignores_errors(monkeypatch) -> None:
    import subprocess
    import tomllib

    from repozen.scanners.external import tool_version

    captured: dict[str, object] = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(
            cmd, returncode=1, stdout=b"", stderr=b"Traceback (most recent call last):\nOSError"
        )

    monkeypatch.setattr("repozen.scanners.external.resolve_tool", lambda _p: "/usr/bin/semgrep")
    monkeypatch.setattr("repozen.scanners.external.subprocess.run", fake_run)

    # Non-zero exit must never be recorded as a tool version string.
    assert tool_version("semgrep") is None
    env = captured["env"]
    assert isinstance(env, dict)
    assert env.get("HOME")
    assert env.get("XDG_CONFIG_HOME")
    assert env.get("XDG_CACHE_HOME")

    def ok_run(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, returncode=0, stdout=b"1.189.0\n", stderr=b"")

    monkeypatch.setattr("repozen.scanners.external.subprocess.run", ok_run)
    assert tool_version("semgrep") == "1.189.0"

    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    package_data = data["tool"]["setuptools"]["package-data"]["repozen"]
    assert "scanners/rules/*.yml" in package_data
