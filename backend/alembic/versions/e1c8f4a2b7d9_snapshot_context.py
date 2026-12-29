"""Separate pull-request snapshots from default repository snapshots.

Revision ID: e1c8f4a2b7d9
Revises: d7b4c923f1a2
Create Date: 2026-12-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1c8f4a2b7d9"
down_revision: str | Sequence[str] | None = "d7b4c923f1a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("repository_snapshots") as batch_op:
        batch_op.add_column(
            sa.Column(
                "context",
                sa.String(length=30),
                nullable=False,
                server_default="default",
            )
        )
        batch_op.add_column(sa.Column("pr_number", sa.Integer(), nullable=True))
    op.create_index(
        "ix_snapshot_repo_context_created",
        "repository_snapshots",
        ["repository_id", "context", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_snapshot_repo_context_created", table_name="repository_snapshots")
    with op.batch_alter_table("repository_snapshots") as batch_op:
        batch_op.drop_column("pr_number")
        batch_op.drop_column("context")
