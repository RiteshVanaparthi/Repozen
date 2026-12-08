# ADR 0001: Modular Monolith with Portable Relational Schema

- **Status:** Accepted
- **Context:** Repozen needs a fast developer onboarding experience (single-command local dev) alongside production-grade persistence, background workers, and tenant isolation.
- **Decision:** Build a FastAPI modular monolith (`backend/repozen/`) backed by SQLAlchemy 2.x + Alembic and RQ/Redis workers, with an inline thread-pool and SQLite fallback strictly for local development/testing. Production startup validators enforce PostgreSQL and Redis/RQ.
- **Consequences:** Clear module boundaries allow future service extraction without premature distributed complexity, while avoiding any fake/mocked database layer.
