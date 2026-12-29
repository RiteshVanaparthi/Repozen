"""Asynchronous repository indexing pipeline.

The pipeline copies or fetches a repository into a disposable directory,
applies ignore rules, records a file manifest, extracts symbols/imports with
Tree-sitter (falling back to heuristics), parses dependency manifests and
persists searchable chunks. Repository code is only read, never executed.
"""

from __future__ import annotations

import contextlib
import importlib.metadata
import os
import re
import shutil
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pathspec
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.constants import (
    DEFAULT_IGNORE_PATTERNS,
    IGNORED_DIRS,
    RepositoryStatus,
)
from repozen.db import utcnow
from repozen.errors import ApiError
from repozen.indexing.dependencies import ParseResult, parse_manifests
from repozen.indexing.languages import (
    detect_frameworks,
    detect_language,
    detect_manifest_kind,
    directory_summary,
    find_entry_points,
    is_binary_bytes,
)
from repozen.indexing.symbols import extract_symbols
from repozen.ingestion.archive import (
    ExtractionLimits,
    copy_local_tree,
    extract_zip,
    hash_directory,
    hash_file,
)
from repozen.integrations.github import fetch_repository_archive, get_branch_commit
from repozen.jobs.context import JobContext
from repozen.logging_setup import get_logger
from repozen.models import (
    CodeChunk,
    CodeImport,
    CodeSymbol,
    Dependency,
    DependencyEdge,
    FileRecord,
    Integration,
    Repository,
    RepositorySnapshot,
)
from repozen.security import decrypt_secret, safe_exception_message
from repozen.storage import (
    cleanup_snapshots,
    temporary_snapshot_directory,
    unique_snapshot_directory,
    zip_path,
)

logger = get_logger("repozen.indexing")

CHUNK_LINES = 140
MAX_INDEXED_CONTENT = 20_000_000
MAX_SYMBOL_FILE_BYTES = 500_000
MAX_MANIFEST_BYTES = 5_000_000


@dataclass
class IndexStats:
    indexed_files: int = 0
    indexed_bytes: int = 0
    skipped_ignored: int = 0
    skipped_binary: int = 0
    skipped_large: int = 0
    skipped_limit: int = 0
    symbols: int = 0
    imports: int = 0
    tree_sitter_files: int = 0
    heuristic_files: int = 0
    warnings: list[str] = field(default_factory=list)
    languages: Counter[str] = field(default_factory=Counter)
    language_bytes: Counter[str] = field(default_factory=Counter)
    file_paths: list[str] = field(default_factory=list)
    file_sizes: dict[str, int] = field(default_factory=dict)


def _versions() -> dict[str, str]:
    versions: dict[str, str] = {}
    for package in ("tree-sitter", "tree-sitter-language-pack", "pathspec"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = "unavailable"
    return versions


def _github_token(db: Session, workspace_id: str) -> str | None:
    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.provider == "github"
        )
    )
    if integration:
        token = decrypt_secret(integration.token_encrypted)
        if token:
            return token
    return get_settings().github_token or None


def _ignore_spec(root: Path) -> pathspec.PathSpec:
    patterns = list(DEFAULT_IGNORE_PATTERNS)
    for name in (".gitignore", ".repozenignore"):
        candidate = root / name
        if candidate.exists() and candidate.is_file():
            with contextlib.suppress(OSError):
                text = candidate.read_text(encoding="utf-8", errors="replace")
                patterns.extend(text.splitlines())
    return pathspec.PathSpec.from_lines("gitwildmatch", patterns)


def _prepare_source(
    db: Session,
    repo: Repository,
    ctx: JobContext,
    *,
    source_full_name: str | None = None,
    source_ref: str | None = None,
) -> tuple[Path, str, str, dict, dict]:
    settings = get_settings()
    ctx.update(5, "Preparing repository source")
    temp_dir = temporary_snapshot_directory(repo.id)
    extraction: dict = {}
    source_meta: dict = {}
    try:
        if repo.provider == "zip":
            archive = zip_path(repo.id)
            if not archive.exists():
                raise ApiError(
                    400, "archive_missing", "The uploaded archive is no longer available"
                )
            commit_sha = hash_file(archive)
            ref = "upload"
            report = extract_zip(archive, temp_dir, ExtractionLimits.from_settings())
            extraction = report.as_dict()
            source_meta = {"archive_sha256": commit_sha, "source": "zip"}
        elif repo.provider == "github":
            token = _github_token(db, repo.workspace_id)
            if repo.visibility == "private" and not token:
                raise ApiError(
                    400,
                    "github_credentials_missing",
                    "A GitHub token is required to index a private repository",
                )
            source_name = source_full_name or repo.full_name
            branch = source_ref or (repo.settings.get("ref") if repo.settings else None)
            ctx.update(8, "Downloading repository archive from GitHub")
            result = fetch_repository_archive(source_name, branch, token, temp_dir)
            commit_sha = result["commit_sha"]
            ref = result["ref"]
            extraction = result["extraction"]
            source_meta = {
                "github_id": result["meta"].get("id"),
                "description": result["meta"].get("description"),
                "visibility": result["meta"].get("visibility"),
                "source_full_name": source_name,
                "source_ref": ref,
            }
            if source_full_name is None:
                repo.visibility = result["meta"].get("visibility", repo.visibility)
        elif repo.provider == "local":
            if not settings.allow_local_paths or settings.is_production:
                raise ApiError(400, "local_disabled", "Local path ingestion is disabled")
            source_path = (repo.settings or {}).get("source_path")
            if not source_path or not Path(source_path).is_dir():
                raise ApiError(400, "source_missing", "The local source directory is unavailable")
            report = copy_local_tree(Path(source_path), temp_dir, ExtractionLimits.from_settings())
            extraction = report.as_dict()
            commit_sha = hash_directory(temp_dir)
            ref = "local"
            source_meta = {"source": "local"}
        else:
            raise ApiError(400, "unsupported_provider", "Unsupported repository provider")

        if not commit_sha:
            raise ApiError(500, "commit_missing", "Could not determine a source revision")
        final_dir = unique_snapshot_directory(repo.id, commit_sha)
        temp_dir.replace(final_dir)
        extraction["extracted_bytes"] = sum(
            p.stat().st_size for p in final_dir.rglob("*") if p.is_file()
        )
        return final_dir, commit_sha, ref, extraction, source_meta
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


def _walk_files(
    root: Path, spec: pathspec.PathSpec, stats: IndexStats, ctx: JobContext
) -> IteratorFiles:  # type: ignore[valid-type]
    return IteratorFiles(root=root, spec=spec, stats=stats, ctx=ctx)


@dataclass
class IteratorFiles:
    root: Path
    spec: pathspec.PathSpec
    stats: IndexStats
    ctx: JobContext

    def __iter__(self):
        settings = get_settings()
        total_budget = settings.indexed_content_max_bytes
        index_budget = 0
        visited = 0
        for current_root, dirs, files in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in IGNORED_DIRS and not (Path(current_root) / d).is_symlink()
            )
            for filename in sorted(files):
                file_path = Path(current_root) / filename
                visited += 1
                if visited % 50 == 0:
                    self.ctx.check()
                if file_path.is_symlink():
                    self.stats.skipped_ignored += 1
                    continue
                try:
                    relative = file_path.relative_to(self.root).as_posix()
                except ValueError:
                    continue
                if len(relative) > 900:
                    self.stats.skipped_ignored += 1
                    continue
                if self.spec.match_file(relative):
                    self.stats.skipped_ignored += 1
                    continue
                try:
                    size = file_path.stat().st_size
                except OSError:
                    continue
                if size > settings.file_max_bytes:
                    self.stats.skipped_large += 1
                    continue
                if index_budget + size > total_budget:
                    self.stats.skipped_limit += 1
                    continue
                yield relative, file_path, size
                index_budget += size


def _index_file(
    db: Session,
    repo: Repository,
    snapshot: RepositorySnapshot,
    relative: str,
    file_path: Path,
    size: int,
    language: str,
    stats: IndexStats,
    text: str,
) -> None:
    import hashlib

    line_count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    file_record = FileRecord(
        repository_id=repo.id,
        snapshot_id=snapshot.id,
        path=relative,
        language=language,
        size_bytes=size,
        sha256=hashlib.sha256(text.encode("utf-8", "replace")).hexdigest(),
        line_count=line_count,
        is_binary=False,
    )
    db.add(file_record)
    db.flush()
    stats.indexed_files += 1
    stats.indexed_bytes += size
    stats.languages[language] += 1
    stats.language_bytes[language] += size
    stats.file_paths.append(relative)
    stats.file_sizes[relative] = size

    lines = text.splitlines()
    for start in range(0, len(lines), CHUNK_LINES):
        end = min(start + CHUNK_LINES, len(lines))
        db.add(
            CodeChunk(
                repository_id=repo.id,
                snapshot_id=snapshot.id,
                file_id=file_record.id,
                path=relative,
                language=language,
                start_line=start + 1,
                end_line=max(end, start + 1),
                content="\n".join(lines[start:end]),
            )
        )

    indexable_language = language not in {
        "Text",
        "JSON",
        "YAML",
        "TOML",
        "XML",
        "Markdown",
        "HTML",
        "CSS",
    }
    if indexable_language and size <= MAX_SYMBOL_FILE_BYTES:
        symbols, imports, parser_name = extract_symbols(relative, language, text)
        if parser_name.startswith("tree-sitter"):
            stats.tree_sitter_files += 1
        else:
            stats.heuristic_files += 1
        for symbol in symbols:
            db.add(
                CodeSymbol(
                    repository_id=repo.id,
                    snapshot_id=snapshot.id,
                    file_id=file_record.id,
                    path=relative,
                    name=symbol.name,
                    qualified_name=symbol.qualified_name,
                    kind=symbol.kind,
                    parent=symbol.parent,
                    start_line=symbol.start_line,
                    end_line=symbol.end_line,
                    signature=symbol.signature,
                    language=language,
                )
            )
            stats.symbols += 1
        for imp in imports:
            db.add(
                CodeImport(
                    repository_id=repo.id,
                    snapshot_id=snapshot.id,
                    file_id=file_record.id,
                    path=relative,
                    module=imp.module[:500],
                    imported_name=(imp.imported_name or "")[:300] or None,
                    line=imp.line,
                )
            )
            stats.imports += 1


def _parse_dependencies(root: Path, ctx: JobContext) -> ParseResult:
    files: dict[str, str] = {}
    unsupported_lockfiles = {"yarn.lock", "pnpm-lock.yaml", "poetry.lock"}
    for current_root, dirs, filenames in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]
        for filename in filenames:
            file_path = Path(current_root) / filename
            relative = file_path.relative_to(root).as_posix()
            is_manifest = bool(detect_manifest_kind(relative))
            is_lock_or_req = filename in unsupported_lockfiles or (
                filename.endswith(".txt") and "requirement" in relative.lower()
            )
            if not is_manifest and not is_lock_or_req:
                continue
            try:
                if file_path.stat().st_size > MAX_MANIFEST_BYTES:
                    continue
                files[relative] = file_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
        if len(files) > 200:
            break
    ctx.check()
    return parse_manifests(files)


def _architecture(
    repo: Repository,
    snapshot: RepositorySnapshot,
    stats: IndexStats,
    parsed: ParseResult,
) -> dict:
    frameworks = detect_frameworks(
        dependency_names=[d.name for d in parsed.dependencies],
        file_paths=stats.file_paths,
        manifests=parsed.manifests,
    )
    entry_points = find_entry_points(stats.file_paths)
    language_rows: list[dict[str, int | float | str]] = [
        {
            "language": language,
            "files": count,
            "bytes": stats.language_bytes.get(language, 0),
            "percent": round(
                (stats.language_bytes.get(language, 0) / max(stats.indexed_bytes, 1)) * 100, 1
            ),
        }
        for language, count in stats.languages.items()
    ]
    languages = sorted(
        language_rows,
        key=lambda item: float(item["bytes"]),
        reverse=True,
    )
    return {
        "frameworks": frameworks,
        "entry_points": entry_points,
        "languages": languages,
        "top_directories": directory_summary(stats.file_paths, stats.file_sizes),
        "manifest_count": len(parsed.manifests),
        "dependency_count": len(parsed.dependencies),
    }


def _check_incremental_hit(
    db: Session, repo: Repository, *, force: bool
) -> RepositorySnapshot | None:
    """Return an existing ready snapshot if commit SHA matches and force=False."""
    if force or not repo.last_indexed_commit:
        return None
    latest = db.scalar(
        select(RepositorySnapshot)
        .where(
            RepositorySnapshot.repository_id == repo.id,
            RepositorySnapshot.commit_sha == repo.last_indexed_commit,
            RepositorySnapshot.status == "ready",
        )
        .order_by(RepositorySnapshot.created_at.desc())
        .limit(1)
    )
    if latest is None or not latest.storage_path or not Path(latest.storage_path).is_dir():
        return None
    if repo.provider == "zip":
        archive = zip_path(repo.id)
        if not archive.exists() or hash_file(archive) != repo.last_indexed_commit:
            return None
        return latest
    if repo.provider == "github":
        token = _github_token(db, repo.workspace_id)
        branch = (repo.settings or {}).get("ref") or repo.default_branch
        try:
            remote_sha = get_branch_commit(repo.full_name, branch, token)
        except Exception:
            return None
        if remote_sha == repo.last_indexed_commit:
            return latest
    return None


def _populate_dependency_edges(
    db: Session, snapshot_id: str, persisted_deps: list[Dependency]
) -> int:
    """Create DependencyEdge rows from lockfile dependency chains."""
    by_coord: dict[tuple[str, str, str | None], Dependency] = {}
    by_name: dict[tuple[str, str], Dependency] = {}
    for dep in persisted_deps:
        by_coord[(dep.ecosystem, dep.name, dep.version)] = dep
        by_name.setdefault((dep.ecosystem, dep.name), dep)

    edges_seen: set[tuple[str, str]] = set()
    created = 0
    for dep in persisted_deps:
        meta = dep.metadata_json or {}
        raw_chain = meta.get("chain") if isinstance(meta, dict) else None
        if not isinstance(raw_chain, list) or len(raw_chain) < 2:
            continue
        for idx in range(len(raw_chain) - 1):
            parent_token = str(raw_chain[idx])
            child_token = str(raw_chain[idx + 1])
            p_name, p_ver = (
                parent_token.rsplit("@", 1) if "@" in parent_token[1:] else (parent_token, None)
            )
            c_name, c_ver = (
                child_token.rsplit("@", 1) if "@" in child_token[1:] else (child_token, None)
            )
            parent_dep = by_coord.get((dep.ecosystem, p_name, p_ver)) or by_name.get(
                (dep.ecosystem, p_name)
            )
            child_dep = by_coord.get((dep.ecosystem, c_name, c_ver)) or by_name.get(
                (dep.ecosystem, c_name)
            )
            if not parent_dep or not child_dep or parent_dep.id == child_dep.id:
                continue
            pair = (parent_dep.id, child_dep.id)
            if pair in edges_seen:
                continue
            edges_seen.add(pair)
            db.add(
                DependencyEdge(
                    snapshot_id=snapshot_id,
                    from_dependency_id=parent_dep.id,
                    to_dependency_id=child_dep.id,
                    relationship="depends_on",
                )
            )
            created += 1
    return created


def index_repository(
    db: Session,
    repository_id: str,
    job_id: str | None = None,
    ctx: JobContext | None = None,
    *,
    force: bool = False,
    source_full_name: str | None = None,
    source_ref: str | None = None,
    snapshot_context: str = "default",
    pr_number: int | None = None,
) -> dict:
    ctx = ctx or JobContext(db, job_id)
    repo = db.get(Repository, repository_id)
    if not repo:
        raise ApiError(404, "not_found", "Repository not found")
    settings = get_settings()
    has_source_override = source_full_name is not None or source_ref is not None
    effective_context = (
        "pull_request" if has_source_override or snapshot_context == "pull_request" else "default"
    )
    is_pr_snapshot = effective_context == "pull_request"
    incremental = None if is_pr_snapshot else _check_incremental_hit(db, repo, force=force)
    if incremental is not None:
        repo.status = RepositoryStatus.READY.value
        repo.error = None
        db.commit()
        ctx.update(100, "Repository unchanged; reused existing index")
        inc_stats = incremental.stats or {}
        return {
            "snapshot_id": incremental.id,
            "commit_sha": incremental.commit_sha,
            "files": inc_stats.get("file_count", 0),
            "symbols": inc_stats.get("symbols", 0),
            "dependencies": inc_stats.get("dependencies", 0),
            "warnings": inc_stats.get("warnings", []),
            "incremental_skipped": True,
        }
    if not is_pr_snapshot:
        repo.status = RepositoryStatus.INDEXING.value
        repo.error = None
        db.commit()

    stats = IndexStats()
    snapshot: RepositorySnapshot | None = None
    final_dir: Path | None = None
    try:
        final_dir, commit_sha, ref, extraction, source_meta = _prepare_source(
            db,
            repo,
            ctx,
            source_full_name=source_full_name,
            source_ref=source_ref,
        )
        ctx.update(20, "Extracting file manifest")
        snapshot = RepositorySnapshot(
            repository_id=repo.id,
            commit_sha=commit_sha,
            ref=ref,
            context=effective_context,
            pr_number=pr_number if is_pr_snapshot else None,
            storage_path=str(final_dir),
            status="indexing",
            stats={"extraction": extraction, "source": source_meta},
        )
        db.add(snapshot)
        db.flush()
        db.commit()

        spec = _ignore_spec(final_dir)
        total_files = sum(
            1
            for r, d, f in os.walk(final_dir)
            for _ in f
        )
        processed = 0
        for relative, file_path, size in _walk_files(final_dir, spec, stats, ctx):
            processed += 1
            if processed % 25 == 0 or processed == 1:
                progress = 25 + int((processed / max(total_files, 1)) * 50)
                ctx.update(progress, f"Indexing files ({processed}/{max(total_files, 1)})")
            try:
                raw = file_path.read_bytes()
            except OSError:
                continue
            if is_binary_bytes(raw):
                stats.skipped_binary += 1
                continue
            text = raw.decode("utf-8", errors="replace")
            language = detect_language(relative)
            _index_file(db, repo, snapshot, relative, file_path, size, language, stats, text)
            if processed % 100 == 0:
                db.commit()

        ctx.update(78, "Parsing dependency manifests")
        parsed = _parse_dependencies(final_dir, ctx)
        seen: set[tuple[str, str, str | None, str]] = set()
        persisted_deps: list[Dependency] = []
        for dep in parsed.dependencies:
            key = (dep.ecosystem, dep.name, dep.version, dep.manifest_path)
            if key in seen:
                continue
            seen.add(key)
            chain = dep.metadata.get("chain") or []
            if isinstance(chain, list):
                dep.metadata["chain"] = [str(item)[:300] for item in chain[:40]]
            dep_row = Dependency(
                repository_id=repo.id,
                snapshot_id=snapshot.id,
                ecosystem=dep.ecosystem,
                name=dep.name[:300],
                version=(dep.version or "")[:120] or None,
                requirement=(dep.requirement or "")[:200] or None,
                direct=dep.direct,
                scope=dep.scope[:30],
                manifest_path=dep.manifest_path[:1000],
                depth=dep.depth,
                metadata_json=dep.metadata,
            )
            db.add(dep_row)
            persisted_deps.append(dep_row)
        db.flush()
        edge_count = _populate_dependency_edges(db, snapshot.id, persisted_deps)
        ctx.update(86, "Finalizing code intelligence")
        db.commit()

        architecture = _architecture(repo, snapshot, stats, parsed)
        warnings = sorted(set(parsed.warnings))[:50]
        snapshot.stats = {
            **(snapshot.stats or {}),
            "file_count": stats.indexed_files,
            "indexed_bytes": stats.indexed_bytes,
            "skipped": {
                "ignored": stats.skipped_ignored,
                "binary": stats.skipped_binary,
                "too_large": stats.skipped_large,
                "content_limit": stats.skipped_limit,
            },
            "symbols": stats.symbols,
            "imports": stats.imports,
            "dependencies": len(persisted_deps),
            "dependency_edges": edge_count,
            "tree_sitter_files": stats.tree_sitter_files,
            "heuristic_files": stats.heuristic_files,
            "warnings": warnings,
            "tool_versions": _versions(),
            "architecture": architecture,
            "indexed_at": datetime.now(UTC).isoformat(),
        }
        snapshot.status = "ready"
        snapshot.completed_at = utcnow()
        if not is_pr_snapshot:
            repo.status = RepositoryStatus.READY.value
            repo.last_indexed_commit = commit_sha
            repo.storage_path = str(final_dir)
            repo.size_bytes = stats.indexed_bytes
            repo.languages = {
                item["language"]: {
                    "files": item["files"],
                    "bytes": item["bytes"],
                    "percent": item["percent"],
                }
                for item in architecture["languages"]
            }
            is_commit_sha = bool(ref and re.fullmatch(r"[0-9a-fA-F]{40}", ref))
            if (
                (not repo.default_branch or repo.default_branch == "main")
                and ref
                and ref not in {"upload", "local"}
                and not is_commit_sha
            ):
                repo.default_branch = ref
            repo.error = None
        db.commit()

        # Retain a bounded number of snapshots per context so PR snapshots do not evict
        # the repository's default-branch snapshot.
        keep_count = max(2, settings.snapshot_keep)
        keep: list[RepositorySnapshot] = []
        for snap_ctx in ("default", "pull_request"):
            ctx_snapshots = db.scalars(
                select(RepositorySnapshot)
                .where(
                    RepositorySnapshot.repository_id == repo.id,
                    RepositorySnapshot.context == snap_ctx,
                )
                .order_by(RepositorySnapshot.created_at.desc())
            ).all()
            ctx_keep = list(ctx_snapshots[:keep_count])
            keep.extend(ctx_keep)
            ctx_keep_ids = {s.id for s in ctx_keep}
            for old in ctx_snapshots:
                if old.id not in ctx_keep_ids:
                    db.delete(old)
        db.commit()
        cleanup_snapshots(repo.id, [s.storage_path or "" for s in keep])
        ctx.update(100, "Indexing complete")
        return {
            "snapshot_id": snapshot.id,
            "commit_sha": commit_sha,
            "files": stats.indexed_files,
            "symbols": stats.symbols,
            "dependencies": len(parsed.dependencies),
            "warnings": warnings,
        }
    except Exception as exc:
        db.rollback()
        repo = db.get(Repository, repository_id)
        if repo and not is_pr_snapshot:
            repo.status = RepositoryStatus.ERROR.value
            repo.error = safe_exception_message(exc)[:2000]
        if snapshot is not None:
            snapshot = db.get(RepositorySnapshot, snapshot.id)
            if snapshot is not None:
                snapshot.status = "failed"
        if final_dir and final_dir.exists():
            # Preserve failed artifacts only briefly for debugging; remove them.
            shutil.rmtree(final_dir, ignore_errors=True)
        db.commit()
        logger.exception("indexing failed for repository %s", repository_id)
        raise
