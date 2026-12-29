"""Reconcile requested remediation checks against their scanner-run evidence."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.constants import ACTIVE_FINDING_STATUSES, FindingStatus
from repozen.db import utcnow
from repozen.models import (
    Finding,
    FindingOccurrence,
    RemediationVerification,
    Scan,
    ScannerRun,
    User,
)
from repozen.scanners.normalizer import apply_manual_status
from repozen.services.audit import record_audit


def complete_remediation_verifications(db: Session, scan: Scan) -> None:
    verifications = db.scalars(
        select(RemediationVerification).where(
            RemediationVerification.scan_id == scan.id,
            RemediationVerification.status == "pending",
        )
    ).all()
    if not verifications:
        return

    runs = db.scalars(select(ScannerRun).where(ScannerRun.scan_id == scan.id)).all()
    runs_by_scanner = {run.scanner: run for run in runs}
    for verification in verifications:
        finding = db.get(Finding, verification.finding_id)
        if finding is None:
            verification.status = "inconclusive"
            verification.evidence = {"reason": "finding_unavailable"}
        else:
            run = runs_by_scanner.get(finding.category)
            occurrence = db.scalar(
                select(FindingOccurrence.id).where(
                    FindingOccurrence.finding_id == finding.id,
                    FindingOccurrence.scan_id == scan.id,
                )
            )
            run_stats = run.stats or {} if run else {}
            detectors = run_stats.get("detectors") or []
            complete = run_stats.get("complete", bool(run and run.status == "succeeded"))
            can_verify = (
                scan.status == "succeeded"
                and run is not None
                and run.status in {"succeeded", "degraded"}
                and complete
                and finding.scanner in detectors
            )
            if can_verify and run:
                if occurrence is not None:
                    verification.status = "still_present"
                    verification.evidence = {
                        "scan_id": scan.id,
                        "scanner": run.scanner,
                        "scanner_run_id": run.id,
                        "commit_sha": scan.commit_sha,
                        "occurrence_id": occurrence,
                        "absent": False,
                    }
                else:
                    verification.status = "not_detected"
                    verification.evidence = {
                        "scan_id": scan.id,
                        "scanner": run.scanner,
                        "scanner_run_id": run.id,
                        "commit_sha": scan.commit_sha,
                        "absent": True,
                    }
                    if finding.status in ACTIVE_FINDING_STATUSES:
                        apply_manual_status(
                            db,
                            finding,
                            FindingStatus.FIXED.value,
                            actor_label="scanner",
                            reason=f"Absent in successful verification scan {scan.id}",
                        )
            else:
                verification.status = "inconclusive"
                verification.evidence = {
                    "scan_id": scan.id,
                    "scan_status": scan.status,
                    "scanner": finding.category,
                    "scanner_status": run.status if run else "not_run",
                    "absent": False,
                }

        verification.completed_at = utcnow()
        requester = (
            db.get(User, verification.requested_by_id)
            if verification.requested_by_id
            else None
        )
        record_audit(
            db,
            workspace_id=verification.workspace_id,
            actor=requester,
            actor_label=requester.email if requester else "system",
            action="finding.remediation_verification_completed",
            target_type="finding",
            target_id=verification.finding_id,
            metadata={
                "verification_id": verification.id,
                "scan_id": scan.id,
                "status": verification.status,
                "evidence": verification.evidence,
            },
        )
