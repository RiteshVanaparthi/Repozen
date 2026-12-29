"""Archive security, path traversal, symlink escape, zip-bomb and SSRF tests."""

from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path

import httpx
import pytest
from conftest import csrf_headers, register, workspace_id
from fastapi.testclient import TestClient

from repozen.config import get_settings
from repozen.errors import ApiError
from repozen.ingestion.archive import (
    ArchiveSecurityError,
    ExtractionLimits,
    extract_tar_gz,
    extract_zip,
    safe_relative_path,
)
from repozen.integrations.github import (
    GitHubError,
    _open_archive_response,
    _validate_download_url,
    validate_github_api_url,
)
from repozen.services.ai import validate_base_url

API = "/api/v1"


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "../secret.txt",
        "a/../../etc/passwd",
        "/etc/passwd",
        "~/id_rsa",
        "C:\\Windows\\System32\\cmd.exe",
        "foo:bar/baz.txt",
        "dir\x00/file.txt",
    ],
)
def test_safe_relative_path_rejects_malicious_paths(bad_path: str) -> None:
    with pytest.raises(ArchiveSecurityError):
        safe_relative_path(bad_path)


def test_extract_zip_rejects_traversal_and_symlinks(tmp_path: Path) -> None:
    traversal_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(traversal_zip, "w") as zf:
        zf.writestr("../../outside.txt", "pwned")
    with pytest.raises(ArchiveSecurityError):
        extract_zip(traversal_zip, tmp_path / "out1")

    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.create_system = 3  # Unix
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(ArchiveSecurityError, match="symlink"):
        extract_zip(symlink_zip, tmp_path / "out2")


def test_extract_zip_rejects_compression_bomb(tmp_path: Path) -> None:
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", "A" * 2_000_000)
    limits = ExtractionLimits(
        max_files=100,
        max_file_bytes=5_000_000,
        max_total_bytes=5_000_000,
        max_compression_ratio=10,
    )
    with pytest.raises(ArchiveSecurityError, match="compression ratio"):
        extract_zip(bomb_zip, tmp_path / "out_bomb", limits=limits)


def test_extract_zip_checks_entry_count_before_opening_directory(
    tmp_path: Path, monkeypatch
) -> None:
    archive_path = tmp_path / "many-entries.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        for index in range(1002):
            archive.writestr(f"repo/file-{index}.txt", "")

    def unexpected_open(*_args, **_kwargs):
        pytest.fail("ZIP central directory was opened before its entry count was checked")

    monkeypatch.setattr("repozen.ingestion.archive.zipfile.ZipFile", unexpected_open)
    limits = ExtractionLimits(
        max_files=1,
        max_file_bytes=1024,
        max_total_bytes=1024,
        max_compression_ratio=100,
    )
    with pytest.raises(ArchiveSecurityError, match="too many entries"):
        extract_zip(archive_path, tmp_path / "too-many", limits=limits)


def test_extract_tar_gz_rejects_symlinks_and_special_files(tmp_path: Path) -> None:
    tar_path = tmp_path / "evil.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        info = tarfile.TarInfo("repo/escape")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/shadow"
        tf.addfile(info)
    with pytest.raises(ArchiveSecurityError, match="link"):
        extract_tar_gz(tar_path, tmp_path / "out_tar")


def test_extract_tar_gz_stops_enumerating_after_entry_limit(
    tmp_path: Path, monkeypatch
) -> None:
    tar_path = tmp_path / "many-entries.tar.gz"
    with tarfile.open(tar_path, "w:gz") as archive:
        for index in range(1002):
            archive.addfile(tarfile.TarInfo(f"repo/file-{index}.txt"))

    def unexpected_getmembers(_archive):
        pytest.fail("TAR getmembers() materialized the full member list")

    monkeypatch.setattr(tarfile.TarFile, "getmembers", unexpected_getmembers)
    limits = ExtractionLimits(
        max_files=1,
        max_file_bytes=1024,
        max_total_bytes=1024,
        max_compression_ratio=100,
    )
    with pytest.raises(ArchiveSecurityError, match="too many entries"):
        extract_tar_gz(tar_path, tmp_path / "too-many-tar", limits=limits)


def test_external_ai_url_rejects_ipv6_private_and_metadata_targets() -> None:
    for url in (
        "https://[::1]:11434/v1",
        "https://[fd00:ec2::254]/v1",
        "https://169.254.170.2/v1",
    ):
        with pytest.raises(ApiError):
            validate_base_url(url, external=True)


def test_ollama_workspace_url_is_deployment_managed(client: TestClient) -> None:
    data = register(client)
    ws = workspace_id(data)
    configured = client.put(
        f"{API}/workspaces/{ws}/ai/config",
        json={
            "provider": "ollama",
            "base_url": "http://169.254.169.254/latest/meta-data",
            "model": "llama3.1",
        },
        headers=csrf_headers(client),
    )
    assert configured.status_code == 200
    assert configured.json()["base_url"] == get_settings().ollama_base_url


def test_github_webhook_rejects_oversized_content_length(client: TestClient) -> None:
    response = client.post(
        f"{API}/webhooks/github",
        headers={"Content-Length": str(5 * 1024 * 1024 + 1)},
    )
    assert response.status_code == 413


def test_upload_rejects_non_zip_and_invalid_zip(client: TestClient) -> None:
    data = register(client)
    ws = workspace_id(data)
    hdrs = csrf_headers(client)

    non_zip = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        headers=hdrs,
    )
    assert non_zip.status_code == 400

    fake_zip = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("fake.zip", b"not-a-zip-archive", "application/zip")},
        headers=hdrs,
    )
    assert fake_zip.status_code == 400


def test_local_path_ingestion_disabled_by_default(client: TestClient, tmp_path: Path) -> None:
    data = register(client)
    ws = workspace_id(data)
    resp = client.post(
        f"{API}/workspaces/{ws}/repositories/local",
        json={"path": str(tmp_path)},
        headers=csrf_headers(client),
    )
    assert resp.status_code == 404


@pytest.mark.parametrize(
    "url",
    [
        "http://api.openai.com/v1",  # plain HTTP disallowed for external
        "https://127.0.0.1:8080/v1",
        "https://localhost/v1",
        "https://[::1]:11434/v1",
        "https://[fd00::1]/v1",
        "https://[fd00:ec2::254]/latest/meta-data",
        "https://[::ffff:127.0.0.1]/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://metadata.google.internal/computeMetadata/v1",
        "https://10.0.0.5/v1",
        "https://172.16.0.10/v1",
        "https://192.168.1.50/v1",
        "https://100.64.0.10/v1",
        "https://0.0.0.0/v1",
        "https://user:pass@example.com/v1",
        "file:///etc/passwd",
    ],
)
def test_ssrf_blocks_disallowed_external_ai_urls(url: str) -> None:
    with pytest.raises(ApiError):
        validate_base_url(url, external=True)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://[fd00:ec2::254]/latest/meta-data",
        "http://[fe80::1]:11434",
        "http://metadata.google.internal/computeMetadata/v1",
        "http://0.0.0.0:11434",
    ],
)
def test_ssrf_blocks_metadata_for_internal_ollama_urls(url: str) -> None:
    with pytest.raises(ApiError):
        validate_base_url(url, external=False)


def test_ollama_production_allowlist_and_workspace_internal_url_rejection(
    monkeypatch: pytest.MonkeyPatch, auth_client: tuple[TestClient, dict]
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        "repozen.services.ai.get_settings",
        lambda: SimpleNamespace(
            is_production=True,
            ollama_allowed_hosts=["ollama.internal"],
            ollama_base_url="http://ollama.internal:11434",
        ),
    )
    assert validate_base_url("http://ollama.internal:11434", external=False) == (
        "http://ollama.internal:11434"
    )
    with pytest.raises(ApiError, match="allowlist"):
        validate_base_url("http://evil.internal:11434", external=False)

    monkeypatch.setattr(
        "repozen.services.ai.get_settings",
        lambda: SimpleNamespace(
            is_production=True,
            ollama_allowed_hosts=[],
            ollama_base_url="http://ollama.internal:11434",
        ),
    )
    with pytest.raises(ApiError, match="allowlist"):
        validate_base_url("http://ollama.internal:11434", external=False)

    client, data = auth_client
    ws = workspace_id(data)
    resp = client.put(
        f"{API}/workspaces/{ws}/ai/config",
        json={
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:8080/v1",
            "model": "test-model",
            "external_enabled": False,
        },
        headers=csrf_headers(client),
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_ai_url"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8080",
        "https://localhost/api",
        "https://169.254.169.254/api",
        "https://10.0.0.5/api",
    ],
)
def test_github_api_url_blocks_private_targets(url: str) -> None:
    with pytest.raises(GitHubError):
        validate_github_api_url(url)


def test_github_archive_redirect_rejects_private_target_before_request() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            302,
            headers={"Location": "http://127.0.0.1/admin"},
            request=request,
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(
        base_url="https://api.github.com", transport=transport, follow_redirects=False
    ) as client, pytest.raises(GitHubError, match="unsafe download URL"):
        _open_archive_response(
            client, "/repos/acme/app/tarball/main", {"Authorization": "Bearer test"}
        )

    assert len(requests) == 1
    assert str(requests[0].url) == "https://api.github.com/repos/acme/app/tarball/main"


def test_github_archive_redirect_strips_credentials_from_download_host() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "api.github.com":
            return httpx.Response(
                302,
                headers={"Location": "https://codeload.github.com/acme/app/tar.gz/main"},
                request=request,
            )
        return httpx.Response(200, content=b"archive", request=request)

    transport = httpx.MockTransport(handler)
    with httpx.Client(
        base_url="https://api.github.com", transport=transport, follow_redirects=False
    ) as client:
        response = _open_archive_response(
            client, "/repos/acme/app/tarball/main", {"Authorization": "Bearer test"}
        )
        try:
            assert response.read() == b"archive"
        finally:
            response.close()

    assert len(requests) == 2
    assert requests[0].headers.get("Authorization") == "Bearer test"
    assert "Authorization" not in requests[1].headers


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/archive",
        "https://github.com.attacker.invalid/x",
        "https://[::1",
    ],
)
def test_github_archive_download_url_rejects_unsafe_urls(url: str) -> None:
    with pytest.raises(GitHubError):
        _validate_download_url(url)


def test_production_github_api_url_requires_https(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(
        "repozen.integrations.github.get_settings",
        lambda: SimpleNamespace(is_production=True, is_test=False),
    )
    with pytest.raises(GitHubError, match="must use HTTPS in production"):
        validate_github_api_url("http://github.enterprise.example/api/v3")
