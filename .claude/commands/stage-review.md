---
description: Prepare the end-of-stage summary for the engineer's review (run checks, list changes, open questions)
argument-hint: "[stage number or name]"
---

The current stage ($ARGUMENTS) is considered finished. Prepare it for the engineer's review.
Do NOT merge, push or start the next stage.

1. Run all checks that exist at this point (skip the ones that don't exist yet, and say so):
   backend tests, `ruff check`, `ruff format --check`, `mypy`; frontend `lint`, `typecheck`, tests, build.
2. If the stage touched auth, permissions, upload, media delivery, worker, nginx or deploy —
   run the `security-reviewer` agent on `git diff main...HEAD`. Run `code-reviewer` in any case.
   Fix blockers before reporting, mention the rest.
3. Reply in Russian with:
   - **Что сделано** — по пунктам, со ссылками на ключевые файлы.
   - **Коммиты** — `git log --oneline main..HEAD`.
   - **Проверки** — что запускалось и результат (честно, включая падения).
   - **Как проверить руками** — 3–6 конкретных шагов/команд.
   - **Решения, принятые по ходу** — что было не очевидно и почему так.
   - **Вопросы к ревью** — спорные места, где нужно решение инженера.
   - **Что дальше** — следующий этап по `docs/plan.md`.
