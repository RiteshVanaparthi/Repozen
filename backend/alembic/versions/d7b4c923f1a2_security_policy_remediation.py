"""Add policy ownership and remediation verification tracking.

Revision ID: d7b4c923f1a2
Revises: c9a6b2d1e4f0
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "d7b4c923f1a2"
down_revision: str | Sequence[str] | None = "c9a6b2d1e4f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("suppressions") as batch_op:
        batch_op.add_column(sa.Column("owner_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            "fk_suppressions_owner_id_users",
            "users",
            ["owner_id"],
            ["id"],
            ondelete="SET NULL",
        )
    op.create_table(
        "remediation_verifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("finding_id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("repository_id", sa.String(length=36), nullable=False),
        sa.Column("scan_id", sa.String(length=36), nullable=True),
        sa.Column("requested_by_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["finding_id"], ["findings.id"], ondelete="CASCADE",
            name="fk_remediation_verifications_finding_id_findings",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name="fk_remediation_verifications_workspace_id_workspaces",
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"], ["repositories.id"], ondelete="CASCADE",
            name="fk_remediation_verifications_repository_id_repositories",
        ),
        sa.ForeignKeyConstraint(
            ["scan_id"], ["scans.id"], ondelete="SET NULL",
            name="fk_remediation_verifications_scan_id_scans",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"], ["users.id"], ondelete="SET NULL",
            name="fk_remediation_verifications_requested_by_id_users",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_remediation_verifications"),
    )
    op.create_index(
        "ix_remediation_verifications_finding_id",
        "remediation_verifications",
        ["finding_id"],
    )
    op.create_index(
        "ix_remediation_verifications_workspace_id",
        "remediation_verifications",
        ["workspace_id"],
    )
    op.create_index(
        "ix_remediation_verifications_repository_id",
        "remediation_verifications",
        ["repository_id"],
    )
    op.create_index(
        "ix_remediation_verifications_scan_id",
        "remediation_verifications",
        ["scan_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_remediation_verifications_scan_id", table_name="remediation_verifications")
    op.drop_index(
        "ix_remediation_verifications_repository_id", table_name="remediation_verifications"
    )
    op.drop_index(
        "ix_remediation_verifications_workspace_id", table_name="remediation_verifications"
    )
    op.drop_index(
        "ix_remediation_verifications_finding_id", table_name="remediation_verifications"
    )
    op.drop_table("remediation_verifications")
    with op.batch_alter_table("suppressions") as batch_op:
        batch_op.drop_constraint("fk_suppressions_owner_id_users", type_="foreignkey")
        batch_op.drop_column("owner_id")
