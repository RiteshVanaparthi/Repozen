"""Background worker recovery behavior."""

from __future__ import annotations

from contextlib import contextmanager

from repozen import worker


def test_recover_queued_jobs_dispatches_every_database_job(monkeypatch) -> None:
    job_ids = ["job-a", "job-b"]
    from repozen.services import email_outbox

    class FakeDatabase:
        def scalars(self, _statement):
            return self

        def all(self):
            return job_ids

    @contextmanager
    def fake_session_scope():
        yield FakeDatabase()

    dispatched: list[str] = []
    monkeypatch.setattr(worker, "session_scope", fake_session_scope)
    monkeypatch.setattr(worker, "dispatch_job", dispatched.append)
    monkeypatch.setattr(email_outbox, "recover_due_email_outbox", lambda: 0)

    assert worker.recover_queued_jobs() == 2
    assert dispatched == job_ids


def test_recovery_loop_continues_after_a_failed_sweep(monkeypatch) -> None:
    stop = worker.threading.Event()
    calls: list[str] = []

    def fail_once() -> int:
        calls.append("reset")
        if len(calls) == 1:
            raise RuntimeError("temporary database failure")
        stop.set()
        return 0

    monkeypatch.setattr(worker, "reset_stale_running_jobs", fail_once)
    monkeypatch.setattr(worker, "recover_queued_jobs", lambda: calls.append("recover") or 0)
    monkeypatch.setattr(worker.logger, "exception", lambda *_args: None)

    worker._recovery_loop(stop, interval_seconds=0)

    assert calls == ["reset", "reset", "recover"]
