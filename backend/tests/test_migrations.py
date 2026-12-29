"""Alembic database migration tests (empty DB -> head -> downgrade -> head)."""

from __future__ import annotations

import os
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_alembic_upgrade_and_downgrade(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("REPOZEN_DATABASE_URL", db_url)
    # Clear cached settings so alembic/env.py picks up the temporary DB URL.
    from repozen.config import get_settings

    get_settings.cache_clear()
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

        command.upgrade(cfg, "head")
        engine = create_engine(db_url)
        tables = set(inspect(engine).get_table_names())
        expected = {
            "users",
            "workspaces",
            "workspace_members",
            "invitations",
            "auth_sessions",
            "password_reset_tokens",
            "repositories",
            "repository_snapshots",
            "file_records",
            "code_chunks",
            "code_symbols",
            "code_imports",
            "dependencies",
            "dependency_edges",
            "advisory_cache",
            "scans",
            "scanner_runs",
            "findings",
            "finding_occurrences",
            "finding_state_history",
            "finding_comments",
            "suppressions",
            "remediation_verifications",
            "ai_provider_configs",
            "ai_request_audits",
            "integrations",
            "webhook_events",
            "notifications",
            "email_outbox",
            "audit_logs",
            "jobs",
        }
        assert expected.issubset(tables)
        engine.dispose()

        command.downgrade(cfg, "base")
        engine2 = create_engine(db_url)
        tables_after = set(inspect(engine2).get_table_names()) - {"alembic_version"}
        assert tables_after == set()
        engine2.dispose()

        command.upgrade(cfg, "head")
    finally:
        get_settings.cache_clear()
        os.environ.pop("REPOZEN_DATABASE_URL", None)
