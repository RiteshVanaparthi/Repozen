"""Safe archive extraction and filesystem helpers.

Repository archives are hostile input. Every entry is canonicalised, symlinks
and special files are rejected, and hard limits are enforced on entry count,
individual file size, total uncompressed size and compression ratio.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import tarfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from repozen.config import get_settings

CHUNK_SIZE = 1024 * 1024


class ArchiveSecurityError(Exception):
    """Raised when an archive violates security constraints."""


@dataclass
class ExtractionLimits:
    max_files: int
    max_file_bytes: int
    max_total_bytes: int
    max_compression_ratio: int
    max_seconds: int = 300

    @classmethod
    def from_settings(cls) -> ExtractionLimits:
        s = get_settings()
        return cls(
            max_files=s.repo_max_files,
            max_file_bytes=s.archive_max_file_mb * 1024 * 1024,
            max_total_bytes=s.repo_max_total_uncompressed_mb * 1024 * 1024,
            max_compression_ratio=s.repo_max_compression_ratio,
            max_seconds=max(60, s.job_timeout_seconds // 4),
        )


@dataclass
class ExtractionReport:
    files: int = 0
    bytes: int = 0
    skipped: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    root_prefix: str = ""

    def as_dict(self) -> dict:
        return {
            "files": self.files,
            "bytes": self.bytes,
            "skipped": self.skipped[:200],
            "warnings": self.warnings[:50],
            "root_prefix": self.root_prefix,
        }


def safe_relative_path(name: str) -> str:
    if not name or "\x00" in name:
        raise ArchiveSecurityError("Archive contains an invalid empty path")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or normalized.startswith("~"):
        raise ArchiveSecurityError(f"Absolute path rejected: {name[:120]}")
    if len(normalized) > 2 and normalized[1] == ":":
        raise ArchiveSecurityError(f"Drive-qualified path rejected: {name[:120]}")
    parts: list[str] = []
    for part in PurePosixPath(normalized).parts:
        if part in {"", "."}:
            continue
        if part == "..":
            raise ArchiveSecurityError(f"Path traversal rejected: {name[:120]}")
        if ":" in part:
            raise ArchiveSecurityError(f"Invalid path segment rejected: {name[:120]}")
        parts.append(part)
    if not parts:
        raise ArchiveSecurityError("Archive contains an invalid empty path")
    return "/".join(parts)


def _common_prefix(names: list[str]) -> str:
    if not names:
        return ""
    first = names[0].split("/")[0]
    if not first:
        return ""
    for name in names:
        if not name.startswith(first + "/"):
            return ""
    return first


def _safe_destination(dest: Path, relative: str) -> Path:
    root = dest.resolve()
    target = (root / relative).resolve()
    if target != root and root not in target.parents:
        raise ArchiveSecurityError(f"Path escapes extraction root: {relative[:120]}")
    return target


def _write_stream(stream, target: Path, max_bytes: int) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(target, flags, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            while True:
                chunk = stream.read(CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise ArchiveSecurityError("File exceeds the configured size limit")
                handle.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return written


def extract_zip(
    source: Path,
    destination: Path,
    limits: ExtractionLimits | None = None,
    *,
    strip_single_root: bool = True,
) -> ExtractionReport:
    limits = limits or ExtractionLimits.from_settings()
    report = ExtractionReport()
    destination.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        with zipfile.ZipFile(source) as archive:
            infos = archive.infolist()
            if len(infos) > limits.max_files + 1000:
                raise ArchiveSecurityError("Archive contains too many entries")
            files = [i for i in infos if not i.is_dir()]
            names: list[str] = []
            validated: list[tuple[zipfile.ZipInfo, str]] = []
            for info in files:
                if info.flag_bits & 0x1:
                    raise ArchiveSecurityError("Encrypted archives are not supported")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ArchiveSecurityError("Archive contains a symlink")
                relative = safe_relative_path(info.filename)
                names.append(relative)
                validated.append((info, relative))
            prefix = _common_prefix(names) if strip_single_root else ""
            if prefix:
                report.root_prefix = prefix
            total_compressed = sum(max(i.compress_size, 1) for i, _ in validated)
            declared_total = sum(i.file_size for i, _ in validated)
            if declared_total > limits.max_total_bytes:
                raise ArchiveSecurityError("Archive expands beyond the configured size limit")
            if (
                total_compressed > 0
                and declared_total / total_compressed > limits.max_compression_ratio
            ):
                raise ArchiveSecurityError("Archive compression ratio exceeds the safety limit")
            if len(validated) > limits.max_files:
                raise ArchiveSecurityError("Archive contains too many files")
            for info, relative in validated:
                if time.monotonic() - started > limits.max_seconds:
                    raise ArchiveSecurityError("Archive extraction timed out")
                if prefix and relative.startswith(prefix + "/"):
                    relative = relative[len(prefix) + 1 :]
                if not relative:
                    continue
                if info.file_size > limits.max_file_bytes:
                    report.skipped.append({"path": relative, "reason": "file_too_large"})
                    continue
                if report.bytes + info.file_size > limits.max_total_bytes:
                    raise ArchiveSecurityError("Archive expands beyond the configured size limit")
                target = _safe_destination(destination, relative)
                try:
                    with archive.open(info) as stream:
                        written = _write_stream(stream, target, limits.max_file_bytes)
                except ArchiveSecurityError:
                    report.skipped.append({"path": relative, "reason": "file_too_large"})
                    continue
                report.files += 1
                report.bytes += written
    except (zipfile.BadZipFile, RuntimeError) as exc:
        shutil.rmtree(destination, ignore_errors=True)
        raise ArchiveSecurityError(f"Invalid ZIP archive: {exc}") from exc
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return report


def extract_tar_gz(
    source: Path,
    destination: Path,
    limits: ExtractionLimits | None = None,
) -> ExtractionReport:
    limits = limits or ExtractionLimits.from_settings()
    report = ExtractionReport()
    destination.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    try:
        with tarfile.open(source, mode="r:gz") as archive:
            members = archive.getmembers()
            if len(members) > limits.max_files + 1000:
                raise ArchiveSecurityError("Archive contains too many entries")
            files: list[tuple[tarfile.TarInfo, str]] = []
            names: list[str] = []
            for member in members:
                if member.isdir():
                    continue
                if member.issym() or member.islnk():
                    raise ArchiveSecurityError("Archive contains a link")
                if member.ischr() or member.isblk() or member.isfifo() or member.isdev():
                    raise ArchiveSecurityError("Archive contains a special file")
                if not member.isfile():
                    continue
                relative = safe_relative_path(member.name)
                names.append(relative)
                files.append((member, relative))
            prefix = _common_prefix(names)
            if prefix:
                report.root_prefix = prefix
            if len(files) > limits.max_files:
                raise ArchiveSecurityError("Archive contains too many files")
            declared_total = sum(m.size for m, _ in files)
            if declared_total > limits.max_total_bytes:
                raise ArchiveSecurityError("Archive expands beyond the configured size limit")
            compressed_size = max(source.stat().st_size, 1)
            if declared_total / compressed_size > limits.max_compression_ratio:
                raise ArchiveSecurityError("Archive compression ratio exceeds the safety limit")
            for member, relative in files:
                if time.monotonic() - started > limits.max_seconds:
                    raise ArchiveSecurityError("Archive extraction timed out")
                if prefix and relative.startswith(prefix + "/"):
                    relative = relative[len(prefix) + 1 :]
                if not relative:
                    continue
                if member.size > limits.max_file_bytes:
                    report.skipped.append({"path": relative, "reason": "file_too_large"})
                    continue
                if report.bytes + member.size > limits.max_total_bytes:
                    raise ArchiveSecurityError("Archive expands beyond the configured size limit")
                target = _safe_destination(destination, relative)
                stream = archive.extractfile(member)
                if stream is None:
                    continue
                written = _write_stream(stream, target, limits.max_file_bytes)
                report.files += 1
                report.bytes += written
    except (tarfile.TarError, OSError) as exc:
        shutil.rmtree(destination, ignore_errors=True)
        raise ArchiveSecurityError(f"Invalid archive: {exc}") from exc
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
    return report


def copy_local_tree(
    source: Path,
    destination: Path,
    limits: ExtractionLimits | None = None,
) -> ExtractionReport:
    """Copy a local directory (development mode only), never following symlinks."""
    limits = limits or ExtractionLimits.from_settings()
    source = source.resolve()
    if not source.is_dir():
        raise ArchiveSecurityError("Local path is not a directory")
    report = ExtractionReport()
    destination.mkdir(parents=True, exist_ok=True)
    excluded = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__"}
    total = 0
    count = 0
    for root, dirs, files in os.walk(source, followlinks=False):
        dirs[:] = [d for d in dirs if d not in excluded and not (Path(root) / d).is_symlink()]
        for filename in files:
            file_path = Path(root) / filename
            if file_path.is_symlink():
                report.skipped.append(
                    {"path": str(file_path.relative_to(source)), "reason": "symlink"}
                )
                continue
            relative = str(file_path.relative_to(source)).replace("\\", "/")
            try:
                relative = safe_relative_path(relative)
            except ArchiveSecurityError as exc:
                report.skipped.append({"path": relative, "reason": str(exc)})
                continue
            try:
                size = file_path.stat().st_size
            except OSError:
                continue
            if size > limits.max_file_bytes:
                report.skipped.append({"path": relative, "reason": "file_too_large"})
                continue
            if total + size > limits.max_total_bytes or count >= limits.max_files:
                raise ArchiveSecurityError("Local repository exceeds configured limits")
            target = _safe_destination(destination, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file_path, target)
            total += size
            count += 1
            report.files = count
            report.bytes = total
    return report


def hash_directory(path: Path) -> str:
    """Deterministic content hash for local/synthetic commits."""
    digest = hashlib.sha256()
    files = sorted(
        p for p in path.rglob("*") if p.is_file() and ".git" not in p.parts
    )
    for file_path in files:
        relative = file_path.relative_to(path).as_posix()
        digest.update(relative.encode("utf-8", "replace"))
        digest.update(b"\0")
        with file_path.open("rb") as handle:
            while chunk := handle.read(CHUNK_SIZE):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()
