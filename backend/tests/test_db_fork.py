"""Database connection pools must be reset in forked worker processes."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from repozen import db


def test_fork_handler_replaces_pool_without_closing_parent_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = db.create_db_engine("sqlite:///:memory:")
    parent_connection = engine.connect()
    parent_pool = engine.pool
    monkeypatch.setattr(db, "_engine", engine)

    try:
        db._dispose_engine_after_fork()

        assert engine.pool is not parent_pool
        assert parent_connection.execute(text("SELECT 1")).scalar_one() == 1
        with engine.connect() as child_connection:
            assert child_connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        parent_connection.close()
        engine.dispose()
