"""Archive security, path traversal, symlink escape, zip-bomb and SSRF tests."""

from __future__ import annotations

import tarfile
import zipfile
from pathlib import Path

import pytest
from conftest import csrf_headers, register, workspace_id
from fastapi.testclient import TestClient

from repozen.errors import ApiError
from repozen.ingestion.archive import (
    ArchiveSecurityError,
    ExtractionLimits,
    extract_tar_gz,
    extract_zip,
    safe_relative_path,
)
from repozen.integrations.github import GitHubError, validate_github_api_url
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


def test_extract_tar_gz_rejects_symlinks_and_special_files(tmp_path: Path) -> None:
    tar_path = tmp_path / "evil.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        info = tarfile.TarInfo("repo/escape")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/shadow"
        tf.addfile(info)
    with pytest.raises(ArchiveSecurityError, match="link"):
        extract_tar_gz(tar_path, tmp_path / "out_tar")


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
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/v1",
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
        "http://127.0.0.1:8080",
        "https://localhost/api",
        "https://169.254.169.254/api",
        "https://10.0.0.5/api",
    ],
)
def test_github_api_url_blocks_private_targets(url: str) -> None:
    with pytest.raises(GitHubError):
        validate_github_api_url(url)
