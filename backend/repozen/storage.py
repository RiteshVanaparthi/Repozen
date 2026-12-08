"""Filesystem storage for uploads and extracted repository snapshots."""

from __future__ import annotations

import hashlib
import re
import shutil
import uuid
from pathlib import Path

from repozen.config import get_settings
from repozen.errors import ApiError


def _root() -> Path:
    root = get_settings().data_dir
    root.mkdir(parents=True, exist_ok=True)
    return root


def uploads_dir() -> Path:
    path = _root() / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def repos_dir() -> Path:
    path = _root() / "repos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned[:100] or "archive.zip"


def zip_path(repository_id: str) -> Path:
    return uploads_dir() / f"{repository_id}.zip"


def snapshot_directory(repository_id: str, commit_sha: str) -> Path:
    safe_commit = re.sub(r"[^a-zA-Z0-9_-]", "", commit_sha)[:24] or "snapshot"
    path = repos_dir() / repository_id / safe_commit
    path.mkdir(parents=True, exist_ok=True)
    return path


def temporary_snapshot_directory(repository_id: str) -> Path:
    path = repos_dir() / repository_id / f".tmp-{uuid.uuid4().hex[:16]}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def unique_snapshot_directory(repository_id: str, commit_sha: str) -> Path:
    safe_commit = re.sub(r"[^a-zA-Z0-9_-]", "", commit_sha)[:20] or "snapshot"
    path = repos_dir() / repository_id / f"{safe_commit}-{uuid.uuid4().hex[:8]}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def remove_repository_data(repository_id: str) -> None:
    shutil.rmtree(repos_dir() / repository_id, ignore_errors=True)
    zip_path(repository_id).unlink(missing_ok=True)


def cleanup_snapshots(repository_id: str, keep: list[str]) -> None:
    """Delete snapshot directories not referenced by recent commits."""
    root = repos_dir() / repository_id
    if not root.exists():
        return
    keep_names = {
        Path(path).name for path in keep if path
    }
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if child.name in keep_names:
            continue
        if child.name.startswith(".tmp-"):
            continue
        shutil.rmtree(child, ignore_errors=True)


def save_upload_stream(stream, destination: Path, max_bytes: int) -> tuple[int, str]:
    """Persist an upload while enforcing a hard byte cap. Returns (size, sha256)."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    total = 0
    temp = destination.with_suffix(destination.suffix + ".part")
    try:
        with temp.open("wb") as handle:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ApiError(
                        413,
                        "upload_too_large",
                        f"Upload exceeds the {max_bytes // (1024 * 1024)} MB limit",
                    )
                digest.update(chunk)
                handle.write(chunk)
        temp.replace(destination)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return total, digest.hexdigest()
