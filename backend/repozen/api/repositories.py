"""Repository onboarding, explorer and dependency API routes."""

from __future__ import annotations

import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from repozen.api.deps import AuthContext, client_ip, enforce_rate_limit, get_auth_context
from repozen.config import get_settings
from repozen.constants import RepositoryStatus, Role
from repozen.db import get_db
from repozen.errors import ApiError, bad_request, conflict, not_found
from repozen.integrations.github import (
    GitHubError,
)
from repozen.integrations.github import (
    get_repository as github_get_repository,
)
from repozen.jobs.queue import enqueue_job
from repozen.models import (
    CodeChunk,
    CodeSymbol,
    Dependency,
    DependencyEdge,
    FileRecord,
    Finding,
    Integration,
    Job,
    Repository,
    RepositorySnapshot,
    Scan,
)
from repozen.schemas import GithubConnectRequest, LocalConnectRequest, RepositoryUpdate
from repozen.security import decrypt_secret
from repozen.serializers import (
    dependency_dict,
    job_dict,
    repository_dict,
)
from repozen.services.access import require_repository, require_workspace
from repozen.services.audit import record_audit
from repozen.services.repositories import (
    dependency_stats,
    file_symbols_and_imports,
    file_tree,
    latest_snapshot,
    repository_detail,
    vulnerable_packages,
)
from repozen.services.workspaces import slugify
from repozen.storage import remove_repository_data, save_upload_stream, zip_path

router = APIRouter(tags=["repositories"])


def _workspace_upload_usage(db: Session, workspace_id: str) -> int:
    repos = db.scalars(select(Repository).where(Repository.workspace_id == workspace_id)).all()
    total = 0
    for repo in repos:
        path = zip_path(repo.id)
        if path.exists():
            total += path.stat().st_size
    return total


def _unique_upload_name(
    db: Session, workspace_id: str, workspace_slug: str, name: str
) -> tuple[str, str]:
    base = slugify(name) or "upload"
    candidate = base
    index = 2
    while db.scalar(
        select(Repository.id).where(
            Repository.workspace_id == workspace_id,
            Repository.full_name == f"{workspace_slug}/{candidate}",
        )
    ):
        candidate = f"{base}-{index}"
        index += 1
    return candidate, f"{workspace_slug}/{candidate}"


@router.get("/workspaces/{workspace_id}/repositories")
def list_repositories(
    workspace_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id)
    repos = db.scalars(
        select(Repository)
        .where(Repository.workspace_id == workspace_id)
        .order_by(Repository.updated_at.desc())
    ).all()
    items = []
    for repo in repos:
        scan = db.scalar(
            select(Scan)
            .where(Scan.repository_id == repo.id)
            .order_by(Scan.created_at.desc())
            .limit(1)
        )
        data = repository_dict(repo, latest_scan=scan)
        data["open_findings"] = db.scalar(
            select(func.count())
            .select_from(Finding)
            .where(
                Finding.repository_id == repo.id,
                Finding.status.in_(["open", "in_review", "reopened"]),
            )
        ) or 0
        items.append(data)
    return {"items": items}


@router.post(
    "/workspaces/{workspace_id}/repositories/upload",
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_repository(
    workspace_id: str,
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    access = require_workspace(db, context.user, workspace_id, Role.DEVELOPER)
    enforce_rate_limit(request, "repo-upload", limit=20, window=3600)
    settings = get_settings()
    filename = file.filename or "upload.zip"
    if not filename.lower().endswith(".zip"):
        raise bad_request("Only .zip archives are supported")
    usage = _workspace_upload_usage(db, workspace_id)
    if usage >= settings.upload_quota_mb_per_workspace * 1024 * 1024:
        raise ApiError(413, "quota_exceeded", "Workspace upload quota exceeded")
    display_name = (name or Path(filename).stem)[:160]
    repo_name, full_name = _unique_upload_name(
        db, workspace_id, access.workspace.slug, display_name
    )
    repo = Repository(
        workspace_id=workspace_id,
        provider="zip",
        owner=access.workspace.slug,
        name=repo_name,
        full_name=full_name,
        visibility="private",
        default_branch="upload",
        status=RepositoryStatus.CONNECTED.value,
        created_by_id=context.user.id,
        settings={"original_filename": filename[:200]},
    )
    db.add(repo)
    db.flush()
    archive_path = zip_path(repo.id)
    try:
        size, digest = save_upload_stream(
            file.file, archive_path, settings.upload_max_mb * 1024 * 1024
        )
        file.file.close()
        if not zipfile.is_zipfile(archive_path):
            raise bad_request("The uploaded file is not a valid ZIP archive")
        with zipfile.ZipFile(archive_path) as archive:
            if len(archive.infolist()) > settings.repo_max_files + 1000:
                raise bad_request("Archive contains too many entries")
        repo.size_bytes = size
        repo.settings = {**(repo.settings or {}), "archive_sha256": digest, "archive_bytes": size}
    except Exception:
        db.rollback()
        archive_path.unlink(missing_ok=True)
        raise
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="repository.uploaded",
        target_type="repository",
        target_id=repo.id,
        metadata={"name": repo.full_name, "bytes": size},
        ip_address=client_ip(request),
    )
    repo.status = RepositoryStatus.INDEXING.value
    job = enqueue_job(
        db,
        job_type="index_repository",
        payload={"repository_id": repo.id},
        workspace_id=workspace_id,
        repository_id=repo.id,
        created_by_id=context.user.id,
        message="Queued for indexing",
    )
    return {"repository": repository_detail(db, repo), "job": job_dict(job)}


@router.post(
    "/workspaces/{workspace_id}/repositories/github",
    status_code=status.HTTP_202_ACCEPTED,
)
def connect_github_repository(
    workspace_id: str,
    payload: GithubConnectRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    require_workspace(db, context.user, workspace_id, Role.DEVELOPER)
    enforce_rate_limit(request, "github-connect", limit=30, window=3600)
    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.provider == "github"
        )
    )
    token = decrypt_secret(integration.token_encrypted) if integration else None
    token = token or get_settings().github_token or None
    try:
        meta = github_get_repository(payload.full_name, token)
    except GitHubError as exc:
        raise ApiError(exc.status_code, "github_error", exc.message) from exc
    existing = db.scalar(
        select(Repository).where(
            Repository.workspace_id == workspace_id, Repository.full_name == meta["full_name"]
        )
    )
    if existing:
        raise conflict("This repository is already connected to the workspace")
    repo = Repository(
        workspace_id=workspace_id,
        provider="github",
        external_id=meta.get("id"),
        owner=meta["owner"],
        name=meta["name"],
        full_name=meta["full_name"],
        url=meta.get("html_url"),
        visibility=meta.get("visibility", "private"),
        default_branch=meta.get("default_branch", "main"),
        status=RepositoryStatus.CONNECTED.value,
        created_by_id=context.user.id,
        settings={
            "ref": payload.branch or meta.get("default_branch", "main"),
            "description": meta.get("description", ""),
        },
        size_bytes=meta.get("size_kb", 0) * 1024,
    )
    db.add(repo)
    db.flush()
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="repository.github_connected",
        target_type="repository",
        target_id=repo.id,
        metadata={"full_name": repo.full_name, "visibility": repo.visibility},
        ip_address=client_ip(request),
    )
    repo.status = RepositoryStatus.INDEXING.value
    job = enqueue_job(
        db,
        job_type="index_repository",
        payload={"repository_id": repo.id},
        workspace_id=workspace_id,
        repository_id=repo.id,
        created_by_id=context.user.id,
        message="Queued for indexing",
    )
    return {"repository": repository_detail(db, repo), "job": job_dict(job)}


@router.post(
    "/workspaces/{workspace_id}/repositories/local",
    status_code=status.HTTP_202_ACCEPTED,
)
def connect_local_repository(
    workspace_id: str,
    payload: LocalConnectRequest,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    if settings.is_production or not settings.allow_local_paths:
        raise ApiError(
            404,
            "not_found",
            "Local path ingestion is disabled. Enable REPOZEN_ALLOW_LOCAL_PATHS in development.",
        )
    access = require_workspace(db, context.user, workspace_id, Role.ADMIN)
    path = Path(payload.path).expanduser()
    if not path.is_absolute() or not path.is_dir():
        raise bad_request("Provide an absolute path to an existing directory")
    name = (payload.name or path.name)[:160]
    repo_name, full_name = _unique_upload_name(db, workspace_id, access.workspace.slug, name)
    repo = Repository(
        workspace_id=workspace_id,
        provider="local",
        owner="local",
        name=repo_name,
        full_name=full_name,
        visibility="private",
        default_branch="local",
        status=RepositoryStatus.CONNECTED.value,
        created_by_id=context.user.id,
        settings={"source_path": str(path)},
    )
    db.add(repo)
    db.flush()
    repo.status = RepositoryStatus.INDEXING.value
    job = enqueue_job(
        db,
        job_type="index_repository",
        payload={"repository_id": repo.id},
        workspace_id=workspace_id,
        repository_id=repo.id,
        created_by_id=context.user.id,
        message="Queued for indexing",
    )
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="repository.local_connected",
        target_type="repository",
        target_id=repo.id,
        metadata={"name": repo.full_name},
    )
    db.commit()
    return {"repository": repository_detail(db, repo), "job": job_dict(job)}


@router.get("/repositories/{repository_id}")
def get_repository(
    repository_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    return repository_detail(db, repo)


@router.patch("/repositories/{repository_id}")
def update_repository(
    repository_id: str,
    payload: RepositoryUpdate,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id, Role.ADMIN)
    settings = dict(repo.settings or {})
    if payload.default_branch is not None:
        repo.default_branch = payload.default_branch
        settings["ref"] = payload.default_branch
    if payload.auto_scan is not None:
        settings["auto_scan"] = payload.auto_scan
    repo.settings = settings
    record_audit(
        db,
        workspace_id=repo.workspace_id,
        actor=context.user,
        action="repository.updated",
        target_type="repository",
        target_id=repo.id,
        metadata=payload.model_dump(exclude_none=True),
        ip_address=client_ip(request),
    )
    db.commit()
    return repository_detail(db, repo)


@router.delete("/repositories/{repository_id}")
def delete_repository(
    repository_id: str,
    request: Request,
    confirm: str = Query(..., description="Repository name to confirm deletion"),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id, Role.ADMIN)
    if confirm not in {repo.name, repo.full_name}:
        raise bad_request("Confirmation does not match the repository name")
    workspace_id = repo.workspace_id
    record_audit(
        db,
        workspace_id=workspace_id,
        actor=context.user,
        action="repository.deleted",
        target_type="repository",
        target_id=repo.id,
        metadata={"full_name": repo.full_name},
        ip_address=client_ip(request),
    )
    db.delete(repo)
    db.commit()
    remove_repository_data(repository_id)
    return {"ok": True}


@router.post("/repositories/{repository_id}/index", status_code=status.HTTP_202_ACCEPTED)
def reindex_repository(
    repository_id: str,
    force: bool = Query(default=False, description="Force full re-index even if commit matches"),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id, Role.DEVELOPER)
    if repo.provider == "zip" and not zip_path(repo.id).exists():
        raise bad_request(
            "The original archive is unavailable; delete and re-upload the repository"
        )
    if repo.provider == "local":
        source = (repo.settings or {}).get("source_path")
        if not source or not Path(source).is_dir():
            raise bad_request("The local source directory is unavailable")
    repo.status = RepositoryStatus.INDEXING.value
    job = enqueue_job(
        db,
        job_type="index_repository",
        payload={"repository_id": repo.id, "force": force},
        workspace_id=repo.workspace_id,
        repository_id=repo.id,
        created_by_id=context.user.id,
        message="Queued for indexing",
    )
    record_audit(
        db,
        workspace_id=repo.workspace_id,
        actor=context.user,
        action="repository.reindex_requested",
        target_type="repository",
        target_id=repo.id,
        metadata={"force": force},
    )
    db.commit()
    return {"job": job_dict(job)}


@router.get("/repositories/{repository_id}/jobs")
def repository_jobs(
    repository_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    jobs = db.scalars(
        select(Job)
        .where(Job.repository_id == repo.id)
        .order_by(Job.created_at.desc())
        .limit(20)
    ).all()
    return {"items": [job_dict(job) for job in jobs]}


# ---------------------------------------------------------------------------
# Explorer
# ---------------------------------------------------------------------------


def _require_snapshot(db: Session, repo: Repository) -> RepositorySnapshot:
    snapshot = latest_snapshot(db, repo.id)
    if not snapshot:
        raise ApiError(409, "not_indexed", "Repository has not been indexed yet")
    return snapshot


@router.get("/repositories/{repository_id}/files")
def list_files(
    repository_id: str,
    q: str = "",
    language: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    stmt = select(FileRecord).where(FileRecord.snapshot_id == snapshot.id)
    if q:
        escaped = q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(FileRecord.path.ilike(f"%{escaped}%", escape="\\"))
    if language:
        stmt = stmt.where(FileRecord.language == language)
    count_stmt = select(func.count()).select_from(FileRecord).where(
        FileRecord.snapshot_id == snapshot.id
    )
    if q:
        escaped = q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        count_stmt = count_stmt.where(FileRecord.path.ilike(f"%{escaped}%", escape="\\"))
    if language:
        count_stmt = count_stmt.where(FileRecord.language == language)
    total = db.scalar(count_stmt) or 0
    files = db.scalars(
        stmt.order_by(FileRecord.path.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [
            {
                "path": f.path,
                "language": f.language,
                "size_bytes": f.size_bytes,
                "line_count": f.line_count,
            }
            for f in files
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
        "snapshot": {"id": snapshot.id, "commit_sha": snapshot.commit_sha},
    }


@router.get("/repositories/{repository_id}/tree")
def get_file_tree(
    repository_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    paths = db.scalars(
        select(FileRecord.path)
        .where(FileRecord.snapshot_id == snapshot.id)
        .order_by(FileRecord.path.asc())
        .limit(20000)
    ).all()
    return {
        "tree": file_tree(list(paths)),
        "file_count": len(paths),
        "snapshot": {"id": snapshot.id, "commit_sha": snapshot.commit_sha},
    }


@router.get("/repositories/{repository_id}/file")
def get_file_content(
    repository_id: str,
    path: str = Query(..., min_length=1, max_length=900),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    file_record = db.scalar(
        select(FileRecord).where(
            FileRecord.snapshot_id == snapshot.id, FileRecord.path == path
        )
    )
    if not file_record:
        raise not_found("File")
    chunks = db.scalars(
        select(CodeChunk)
        .where(CodeChunk.file_id == file_record.id)
        .order_by(CodeChunk.start_line.asc())
    ).all()
    content = "\n".join(chunk.content for chunk in chunks)
    symbols, imports = file_symbols_and_imports(db, snapshot.id, path)
    return {
        "path": file_record.path,
        "language": file_record.language,
        "size_bytes": file_record.size_bytes,
        "line_count": file_record.line_count,
        "content": content,
        "symbols": symbols,
        "imports": imports,
        "snapshot": {"id": snapshot.id, "commit_sha": snapshot.commit_sha},
    }


@router.get("/repositories/{repository_id}/symbols")
def list_symbols(
    repository_id: str,
    q: str = "",
    kind: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    stmt = select(CodeSymbol).where(CodeSymbol.snapshot_id == snapshot.id)
    if q:
        escaped = q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(
            or_(
                CodeSymbol.name.ilike(f"%{escaped}%", escape="\\"),
                CodeSymbol.qualified_name.ilike(f"%{escaped}%", escape="\\"),
            )
        )
    if kind:
        stmt = stmt.where(CodeSymbol.kind == kind)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    symbols = db.scalars(
        stmt.order_by(CodeSymbol.name.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [
            {
                "id": s.id,
                "name": s.name,
                "qualified_name": s.qualified_name,
                "kind": s.kind,
                "parent": s.parent,
                "path": s.path,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "signature": s.signature,
                "language": s.language,
            }
            for s in symbols
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/repositories/{repository_id}/search")
def search_code(
    repository_id: str,
    q: str = Query(..., min_length=2, max_length=200),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    chunks = db.scalars(
        select(CodeChunk)
        .where(
            CodeChunk.snapshot_id == snapshot.id,
            CodeChunk.content.ilike(f"%{escaped}%", escape="\\"),
        )
        .order_by(CodeChunk.path.asc(), CodeChunk.start_line.asc())
        .limit(50)
    ).all()
    needle = q.lower()
    items = []
    for chunk in chunks:
        lines = chunk.content.splitlines()
        match_index = next(
            (i for i, line in enumerate(lines) if needle in line.lower()), 0
        )
        from_line = max(0, match_index - 2)
        to_line = min(len(lines), match_index + 3)
        snippet_lines = []
        for offset in range(from_line, to_line):
            snippet_lines.append(f"{chunk.start_line + offset}: {lines[offset]}")
        items.append(
            {
                "path": chunk.path,
                "start_line": chunk.start_line + from_line,
                "end_line": chunk.start_line + to_line - 1,
                "language": chunk.language,
                "snippet": "\n".join(snippet_lines)[:4000],
                "score": 1.0,
            }
        )
    return {"items": items, "count": len(items), "query": q}


@router.get("/repositories/{repository_id}/architecture")
def repository_architecture(
    repository_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    stats = snapshot.stats or {}
    return {
        "overview": {
            "commit_sha": snapshot.commit_sha,
            "file_count": stats.get("file_count", 0),
            "indexed_bytes": stats.get("indexed_bytes", 0),
            "languages": (stats.get("architecture") or {}).get("languages", []),
            "frameworks": (stats.get("architecture") or {}).get("frameworks", []),
            "entry_points": (stats.get("architecture") or {}).get("entry_points", []),
            "top_directories": (stats.get("architecture") or {}).get("top_directories", []),
            "symbol_count": stats.get("symbols", 0),
            "dependency_count": stats.get("dependencies", 0),
            "warnings": stats.get("warnings", []),
            "skipped": stats.get("skipped", {}),
            "tool_versions": stats.get("tool_versions", {}),
            "indexed_at": stats.get("indexed_at"),
        },
        "snapshot": {
            "id": snapshot.id,
            "commit_sha": snapshot.commit_sha,
            "created_at": snapshot.created_at.isoformat() + "Z",
        },
    }


@router.get("/repositories/{repository_id}/dependencies")
def list_dependencies(
    repository_id: str,
    q: str = "",
    ecosystem: str = "",
    direct: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    stmt = select(Dependency).where(Dependency.snapshot_id == snapshot.id)
    if q:
        escaped = q[:200].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Dependency.name.ilike(f"%{escaped}%", escape="\\"))
    if ecosystem:
        stmt = stmt.where(Dependency.ecosystem == ecosystem)
    if direct is not None:
        stmt = stmt.where(Dependency.direct.is_(direct))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    deps = db.scalars(
        stmt.order_by(Dependency.name.asc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    vulns = vulnerable_packages(db, repo.id)
    items = []
    for dep in deps:
        item = dependency_dict(dep)
        finding_ids = vulns.get((dep.name, dep.version), [])
        item["vulnerable"] = bool(finding_ids)
        item["finding_ids"] = finding_ids
        items.append(item)
    ecosystems = db.scalars(
        select(Dependency.ecosystem).where(Dependency.snapshot_id == snapshot.id).distinct()
    ).all()
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "stats": dependency_stats(db, snapshot.id),
        "ecosystems": list(ecosystems),
        "malformed": any(
            "Could not parse" in w or "Invalid" in w
            for w in (snapshot.stats or {}).get("warnings", [])
        ),
    }


@router.get("/repositories/{repository_id}/dependencies/graph")
def get_dependency_graph(
    repository_id: str,
    context: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict:
    repo, _access = require_repository(db, context.user, repository_id)
    snapshot = _require_snapshot(db, repo)
    deps = db.scalars(
        select(Dependency)
        .where(Dependency.snapshot_id == snapshot.id)
        .order_by(Dependency.depth.asc(), Dependency.name.asc())
        .limit(1000)
    ).all()
    edges = db.scalars(
        select(DependencyEdge)
        .where(DependencyEdge.snapshot_id == snapshot.id)
        .limit(3000)
    ).all()
    vulns = vulnerable_packages(db, repo.id)
    return {
        "snapshot_id": snapshot.id,
        "nodes": [
            {
                "id": dep.id,
                "name": dep.name,
                "version": dep.version,
                "ecosystem": dep.ecosystem,
                "direct": dep.direct,
                "depth": dep.depth,
                "scope": dep.scope,
                "vulnerable": bool(vulns.get((dep.name, dep.version))),
            }
            for dep in deps
        ],
        "edges": [
            {
                "id": edge.id,
                "source": edge.from_dependency_id,
                "target": edge.to_dependency_id,
                "relationship": edge.relationship,
            }
            for edge in edges
        ],
    }
