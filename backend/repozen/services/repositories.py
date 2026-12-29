"""Repository query helpers and response shaping."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from repozen.models import (
    CodeImport,
    CodeSymbol,
    Dependency,
    Finding,
    Job,
    Repository,
    RepositorySnapshot,
    Scan,
)
from repozen.serializers import iso, repository_dict, scan_dict


def latest_snapshot(
    db: Session,
    repository_id: str,
    *,
    include_pull_requests: bool = False,
) -> RepositorySnapshot | None:
    query = select(RepositorySnapshot).where(RepositorySnapshot.repository_id == repository_id)
    if not include_pull_requests:
        query = query.where(RepositorySnapshot.context == "default")
    return db.scalar(
        query.order_by(RepositorySnapshot.created_at.desc(), RepositorySnapshot.id.desc()).limit(1)
    )


def latest_scan(db: Session, repository_id: str) -> Scan | None:
    return db.scalar(
        select(Scan)
        .where(Scan.repository_id == repository_id)
        .order_by(Scan.created_at.desc())
        .limit(1)
    )


def active_job(db: Session, repository_id: str) -> Job | None:
    return db.scalar(
        select(Job)
        .where(
            Job.repository_id == repository_id,
            Job.status.in_(["queued", "running"]),
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )


def repository_detail(db: Session, repo: Repository) -> dict[str, Any]:
    snapshot = latest_snapshot(db, repo.id)
    scan = latest_scan(db, repo.id)
    job = active_job(db, repo.id)
    active_findings = db.scalar(
        select(func.count()).select_from(Finding).where(
            Finding.repository_id == repo.id,
            Finding.status.in_(["open", "in_review", "reopened"]),
        )
    )
    severity_rows = db.execute(
        select(Finding.severity, func.count())
        .where(
            Finding.repository_id == repo.id,
            Finding.status.in_(["open", "in_review", "reopened"]),
        )
        .group_by(Finding.severity)
    ).all()
    data = repository_dict(repo, latest_scan=scan)
    data.update(
        {
            "latest_snapshot": snapshot_dict(snapshot) if snapshot else None,
            "active_job": {
                "id": job.id,
                "type": job.type,
                "status": job.status,
                "progress": job.progress,
                "message": job.message,
            }
            if job
            else None,
            "open_findings": active_findings or 0,
            "findings_by_severity": {str(sev): count for sev, count in severity_rows},
        }
    )
    return data


def snapshot_dict(snapshot: RepositorySnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "commit_sha": snapshot.commit_sha,
        "ref": snapshot.ref,
        "context": snapshot.context,
        "pr_number": snapshot.pr_number,
        "status": snapshot.status,
        "stats": snapshot.stats or {},
        "created_at": iso(snapshot.created_at),
        "completed_at": iso(snapshot.completed_at),
    }


def file_tree(paths: list[str]) -> list[dict[str, Any]]:
    root: dict[str, Any] = {"children": {}}
    for path in paths:
        node = root
        parts = path.split("/")
        for index, part in enumerate(parts):
            is_file = index == len(parts) - 1
            child = node["children"].get(part)
            if child is None:
                child = {
                    "name": part,
                    "path": "/".join(parts[: index + 1]),
                    "type": "file" if is_file else "directory",
                    "children": {},
                }
                node["children"][part] = child
            node = child

    def to_list(node: dict[str, Any]) -> list[dict[str, Any]]:
        items = []
        children = sorted(
            node["children"].values(),
            key=lambda item: (item["type"] != "directory", item["name"].lower()),
        )
        for child in children:
            entry = {
                "name": child["name"],
                "path": child["path"],
                "type": child["type"],
            }
            if child["type"] == "directory":
                entry["children"] = to_list(child)
            items.append(entry)
        return items

    return to_list(root)


def file_symbols_and_imports(
    db: Session, snapshot_id: str, path: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    symbols = db.scalars(
        select(CodeSymbol)
        .where(CodeSymbol.snapshot_id == snapshot_id, CodeSymbol.path == path)
        .order_by(CodeSymbol.start_line.asc())
    ).all()
    imports = db.scalars(
        select(CodeImport)
        .where(CodeImport.snapshot_id == snapshot_id, CodeImport.path == path)
        .order_by(CodeImport.line.asc())
    ).all()
    return (
        [
            {
                "name": s.name,
                "qualified_name": s.qualified_name,
                "kind": s.kind,
                "parent": s.parent,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "signature": s.signature,
            }
            for s in symbols
        ],
        [
            {"module": i.module, "imported_name": i.imported_name, "line": i.line}
            for i in imports
        ],
    )


def vulnerable_packages(db: Session, repository_id: str) -> dict[tuple[str, str | None], list[str]]:
    rows = db.execute(
        select(Finding.package_name, Finding.package_version, Finding.id).where(
            Finding.repository_id == repository_id,
            Finding.category == "dependency",
            Finding.status.in_(["open", "in_review", "reopened"]),
        )
    ).all()
    mapping: dict[tuple[str, str | None], list[str]] = {}
    for name, version, finding_id in rows:
        if name:
            mapping.setdefault((name, version), []).append(finding_id)
    return mapping


def dependency_stats(db: Session, snapshot_id: str) -> dict[str, int]:
    total = db.scalar(
        select(func.count()).select_from(Dependency).where(Dependency.snapshot_id == snapshot_id)
    ) or 0
    direct = db.scalar(
        select(func.count())
        .select_from(Dependency)
        .where(Dependency.snapshot_id == snapshot_id, Dependency.direct.is_(True))
    ) or 0
    return {"total": total, "direct": direct, "transitive": max(0, total - direct)}


def scan_with_runs(db: Session, scan: Scan) -> dict[str, Any]:
    from repozen.models import ScannerRun

    runs = db.scalars(
        select(ScannerRun)
        .where(ScannerRun.scan_id == scan.id)
        .order_by(ScannerRun.started_at.asc())
    ).all()
    return scan_dict(scan, runs)
