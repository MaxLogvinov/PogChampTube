---
name: new-endpoint
description: Step-by-step recipe for adding a FastAPI endpoint to PogChampTube the project way (schema → policy → service → router → test → docs). Use whenever adding or changing an API route.
---

# Adding an API endpoint

Follow the steps in order. Do not skip the policy and test steps.

1. **Contract first.** Write the acceptance criterion in `docs/acceptance-criteria.md`
   (who may call it, what each role/visibility sees, error codes) if it is not there yet.

2. **Schemas** — `backend/app/modules/<module>/schemas.py`
   - Separate input (`XCreate`, `XUpdate`) and output (`XRead`) models.
   - Input models contain ONLY user-editable fields, with `Field(min_length=…, max_length=…)`.
     Use `model_config = ConfigDict(extra="forbid")` so unknown fields (e.g. `role`) → 422.
   - Output models never expose: password_hash, token hashes, raw object keys, emails of other users.

3. **Policy** — `backend/app/core/policies.py`
   - Add/reuse a pure function `can_<action>(actor: User | None, obj) -> bool`.
   - Visibility rule for videos: return 404 (raise `NotFound`) when the actor may not *see* the
     object, 403 only when they can see it but may not perform the action.

4. **Service** — `backend/app/modules/<module>/service.py`
   - Business logic + DB access with `AsyncSession`. Calls the policy.
   - Mutations that touch counters use `update(...).values(x=Model.x + 1)` in the same transaction.
   - Blocking calls (boto3, subprocess) via `run_in_threadpool`.

5. **Router** — `backend/app/modules/<module>/router.py`
   - Thin: dependencies (`current_user` / `optional_user`, `db`), call service, return schema.
   - Always declare `response_model`, `status_code`, `summary`, and `responses={404: ..., 403: ...}`
     so Swagger `/docs` is complete. State-changing routes use the CSRF dependency.
   - Paginated lists: `limit` (≤ 50) + cursor/offset, never unbounded.

6. **Tests** — `backend/tests/<module>/test_<feature>.py`
   - Happy path + every role/visibility row from the criterion + validation limits.
   - Use the `test-writer` agent for larger matrices.

7. **Verify**: `docker compose run --rm api pytest -q`, `ruff check`, `mypy`, open `/docs`.
