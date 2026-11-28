---
name: db-migration
description: Rules for changing the PostgreSQL schema of PogChampTube with Alembic (naming, constraints, indexes, reversibility). Use whenever a SQLAlchemy model is added or changed.
---

# Changing the DB schema

1. Change the SQLAlchemy model in `backend/app/modules/<module>/models.py`.
2. Generate: `docker compose run --rm api alembic revision --autogenerate -m "<what changed>"`.
3. **Read the generated file and fix it** — autogenerate is a draft, not the truth:
   - Enum types: create/drop explicitly; adding a value needs `ALTER TYPE ... ADD VALUE`.
   - Extensions (`pg_trgm`, `citext`) — `op.execute("CREATE EXTENSION IF NOT EXISTS ...")`.
   - GIN trigram index: `postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"}`.
   - Server defaults for NOT NULL columns added to existing tables.
4. Conventions (naming convention is set on `Base.metadata`, keep it):
   - PK `id uuid` (generated in app with `uuid7`/`uuid4`), timestamps `timestamptz` with `server_default=now()`.
   - Every FK has an explicit `ondelete=` (CASCADE for owned rows like reactions/comments,
     RESTRICT/SET NULL where history must stay, e.g. `moderation_actions.actor_id`).
   - Invariants live in the DB too: `UNIQUE`, `CHECK` (e.g. `subscriber_id <> channel_id`,
     `value IN (-1, 1)`), partial unique indexes (one open report per user per video).
   - Index every FK used in lookups and every (filter, sort) pair a list endpoint uses.
5. Grants live in the same migration as the table (roles: `pct_owner` runs migrations,
   `pct_api` gets full DML, `pct_worker` only what `docs/database.md` → "Роли и права" lists —
   column-level `UPDATE` where possible). A new table without grants is a bug.
6. `downgrade()` must really revert the change.
7. Never edit a migration that is already merged into `main` — add a new one.
8. Verify: `alembic upgrade head` → `alembic downgrade -1` → `alembic upgrade head` on a clean DB,
   then run the tests. Update `docs/database.md` (ERD) in the same commit.
