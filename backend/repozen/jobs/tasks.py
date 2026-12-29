"""Job execution entry points. Must remain importable by RQ workers."""

from __future__ import annotations

from repozen.db import session_scope, utcnow
from repozen.jobs.context import JobCancelled, JobContext, job_error_message
from repozen.logging_setup import get_logger
from repozen.models import Job

logger = get_logger("repozen.jobs")


def _maybe_post_pr_summary(
    db, repository_id: str, pr_number: int, scan_result: dict
) -> dict[str, str | int]:
    from sqlalchemy import select

    from repozen.config import get_settings
    from repozen.integrations.github import GitHubError, post_pull_request_comment
    from repozen.models import Integration, Repository
    from repozen.security import decrypt_secret

    repository = db.get(Repository, repository_id)
    if repository is None or repository.provider != "github":
        return {"status": "skipped", "reason": "repository_unavailable"}
    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == repository.workspace_id,
            Integration.provider == "github",
        )
    )
    if not integration or not integration.post_pr_summary:
        return {"status": "skipped", "reason": "summary_disabled"}
    token = decrypt_secret(integration.token_encrypted) or get_settings().github_token
    if not token:
        return {"status": "skipped", "reason": "github_token_unavailable"}
    by_sev = scan_result.get("by_severity") or {}
    new_findings = int(scan_result.get("new_findings", 0))
    lines = [
        f"### Repozen Security Scan Summary (`{repository.full_name}`)",
        "",
        f"- **Status:** {scan_result.get('status', 'unknown')}",
        f"- **New findings:** {new_findings}",
        (
            f"- **Severity breakdown:** "
            f"critical={by_sev.get('critical', 0)}, "
            f"high={by_sev.get('high', 0)}, "
            f"medium={by_sev.get('medium', 0)}, "
            f"low={by_sev.get('low', 0)}"
        ),
        "",
        "_Review detailed evidence and remediation steps inside Repozen. "
        "Secrets are never included in pull-request comments._",
    ]
    try:
        comment = post_pull_request_comment(
            repository.full_name, pr_number, "\n".join(lines), token
        )
    except GitHubError as exc:
        logger.warning("Failed to post PR summary comment: %s", exc.message)
        return {"status": "failed", "error": exc.message}
    return {"status": "posted", "comment_id": str(comment.get("id") or "")}


def _scan_after_index(
    db,
    repository_id: str,
    ctx: JobContext,
    *,
    trigger: str = "push",
    commit_sha: str | None = None,
) -> dict:
    from repozen.models import Repository, Scan, Workspace
    from repozen.scanners.pipeline import run_scan

    repository = db.get(Repository, repository_id)
    if repository is None:
        return {"status": "skipped", "reason": "repository_missing"}
    workspace = db.get(Workspace, repository.workspace_id)
    configured = (workspace.settings or {}).get("scanners") if workspace else {}
    scanners = [
        name
        for name in ("dependency", "secret", "sast")
        if not isinstance(configured, dict) or configured.get(name, True)
    ]
    if not scanners:
        return {"status": "skipped", "reason": "all_scanners_disabled"}
    scan = Scan(
        workspace_id=repository.workspace_id,
        repository_id=repository.id,
        commit_sha=commit_sha or repository.last_indexed_commit,
        trigger=trigger[:30],
        status="queued",
        scanners=scanners,
        created_by_id=None,
        stats={},
    )
    db.add(scan)
    db.commit()
    return run_scan(db, scan.id, ctx=ctx)


def execute_job(job_id: str) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if not job:
            return
        if job.status in {"succeeded", "failed", "cancelled"}:
            return
        if job.status == "running":
            # Prevent duplicate delivery from executing concurrently.
            logger.warning("job %s is already running; skipping duplicate", job_id)
            return
        job.status = "running"
        job.started_at = utcnow()
        job.attempts += 1
        job.progress = 1
        job.message = "Starting"
        job.error = None
        db.commit()

        ctx = JobContext(db, job.id)
        try:
            if job.type == "index_repository":
                from repozen.indexing.pipeline import index_repository

                trigger = str(job.payload.get("trigger") or "push")
                pr_number = job.payload.get("pr_number")
                result = index_repository(
                    db,
                    job.payload["repository_id"],
                    ctx=ctx,
                    force=bool(job.payload.get("force", False)),
                    source_full_name=job.payload.get("source_full_name"),
                    source_ref=job.payload.get("source_ref"),
                    snapshot_context=(
                        "pull_request" if trigger == "pull_request" else "default"
                    ),
                    pr_number=int(pr_number) if pr_number else None,
                )
                if job.payload.get("scan_after"):
                    scan_result = _scan_after_index(
                        db,
                        job.payload["repository_id"],
                        ctx,
                        trigger=trigger,
                        commit_sha=result.get("commit_sha"),
                    )
                    result = {**result, "scan": scan_result}
                    if trigger == "pull_request" and pr_number:
                        summary_status = _maybe_post_pr_summary(
                            db, job.payload["repository_id"], int(pr_number), scan_result
                        )
                        result = {**result, "pr_summary": summary_status}
            elif job.type == "run_scan":
                from repozen.scanners.pipeline import run_scan

                result = run_scan(db, job.payload["scan_id"], ctx=ctx)
            elif job.type == "deliver_email":
                from repozen.services.email_outbox import deliver_email_outbox

                result = deliver_email_outbox(db, job.payload["outbox_id"])
            else:
                raise ValueError(f"Unknown job type: {job.type}")
            ctx.update(100, "Completed")
            job = db.get(Job, job.id)
            if job:
                job.status = "succeeded"
                job.progress = 100
                job.message = "Completed"
                job.result = result if isinstance(result, dict) else {"result": result}
                job.finished_at = utcnow()
                db.commit()
            logger.info("job %s succeeded", job_id)
        except JobCancelled:
            db.rollback()
            cancelled_job = db.get(Job, job_id)
            if cancelled_job:
                cancelled_job.status = "cancelled"
                cancelled_job.message = "Cancelled"
                cancelled_job.finished_at = utcnow()
                db.commit()
            logger.info("job %s cancelled", job_id)
        except Exception as exc:
            db.rollback()
            failed_job = db.get(Job, job_id)
            message = job_error_message(exc)
            if failed_job:
                failed_job.status = "failed"
                failed_job.error = message[:2000]
                failed_job.message = "Failed"
                failed_job.finished_at = utcnow()
                db.commit()
            logger.exception("job %s failed", job_id)
