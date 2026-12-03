# PogChampTube — правила для ИИ-агентов

Видеохостинг в стиле YouTube (тестовое задание). Код пишет ИИ, инженер — архитектор и ревьюер.
Полный утверждённый план: [docs/plan.md](docs/plan.md). Архитектурные решения: `docs/adr/`.

## Как мы работаем
- Работаем **этапами** из плана. В конце этапа — стоп, сводка через `/stage-review`, ждём ревью инженера. Не начинаем следующий этап без явного «ок».
- **Спорный или неоднозначный момент → спросить**, а не угадывать. Это касается любого решения, которое нельзя вывести из плана или ADR.
- Принципы по приоритету: **просто → надёжно → безопасно**. Без преждевременных абстракций, без «на будущее».
- Всё, что желательно, но не нужно для тестового задания (найдено на ревью, в модели угроз, по ходу работы), — **не реализуем, а записываем** в [docs/backlog.md](docs/backlog.md) с источником.
- Ответы инженеру — на русском. Код, комментарии в коде, коммиты — на английском.

## Стек (фиксирован, не менять без ADR)
- Backend: Python 3.12, FastAPI, SQLAlchemy 2.0 async + asyncpg, Alembic, Pydantic v2, pydantic-settings, `uv`.
- DB: PostgreSQL 16 (данные + очередь задач `jobs`, `SELECT … FOR UPDATE SKIP LOCKED`).
- Storage: Garage (S3 API через boto3). Бакеты `raw` и `media` — только приватные.
- Media: ffmpeg/ffprobe → HLS 360p + 720p.
- Frontend: React 19 + Vite + TypeScript, React Router, TanStack Query, hls.js, CSS Modules. Без UI-китов.
- Infra: Docker Compose, nginx (TLS self-signed, статика, `auth_request` для медиа), `deploy.sh`.

## Структура репозитория
```
backend/app/core/        config, db, security, policies (права — ТОЛЬКО здесь)
backend/app/modules/<x>/ router.py → service.py → models.py, schemas.py
backend/app/worker/      обработка видео (тот же код, отдельный процесс)
backend/migrations/      Alembic
backend/tests/           pytest (integration на реальных Postgres/Garage)
frontend/src/            pages/, components/, api/, hooks/
infra/                   nginx, storage-init, скрипты
docs/                    plan, adr, architecture, database, security
```

## Архитектурные инварианты (нарушение = блокер ревью)
1. **Каждый** эндпоинт, отдающий или меняющий объект, проверяет права через `app/core/policies.py`. Никаких ad-hoc `if user.role == ...` в роутерах.
2. Чужое приватное, скрытое модерацией или необработанное видео → **404**, а не 403: не раскрываем факт существования.
3. Роутер не содержит бизнес-логики и SQL: только разбор запроса → вызов service → ответ.
4. Входные Pydantic-схемы содержат **только** поля, которые пользователь вправе менять (никаких `role`, `status`, `owner_id`, счётчиков) — защита от mass assignment.
5. Байты видео и картинок не проходят через API. Загрузка — presigned POST прямо в Garage, раздача — nginx → Garage после `auth_request`.
6. Ключи объектов в хранилище генерирует сервер (`uuid`), путь от пользователя не используется никогда.
7. Задача обработки создаётся **в той же транзакции**, что и смена статуса видео.
8. Счётчики (лайки, подписчики, комментарии) меняются атомарно SQL-выражением в той же транзакции, что и действие.
9. ffmpeg и ffprobe вызываются только через обёртку в `app/worker/ffmpeg.py`: `-protocol_whitelist file,pipe`, таймаут, список аргументов (никакого `shell=True`).
10. Изменение схемы БД — только через новую миграцию Alembic (см. скилл `db-migration`). Старые миграции не редактируем.

## Безопасность — всегда
- Никаких секретов в коде, тестах и логах. Конфигурация — через env (`app/core/config.py`). Файлы `.env` не читать и не коммитить.
- Пароли — только Argon2id. Сессии — httpOnly + Secure + SameSite=Lax cookie, в БД хранится только хэш токена.
- Изменяющие запросы проходят CSRF-проверку (Origin + `X-Requested-With`).
- SQL — только через ORM или bound-параметры, без f-строк.
- Frontend: без вставки сырого HTML (ESLint-правило `@eslint-react/dom-no-dangerously-set-innerhtml`), без `eval`, без inline-скриптов (строгая CSP).
- Новая зависимость — только популярная и поддерживаемая, версия фиксируется в lock-файле. Сообщить инженеру, зачем она нужна.

## Definition of Done для задачи
- Код + тесты на критичное поведение (особенно права доступа и state machine видео), тесты зелёные.
- `ruff check`, `ruff format --check`, `mypy` (backend); `eslint`, `tsc --noEmit` (frontend) — чисто.
- Новая или изменённая ручка видна в Swagger `/docs` с описанием и схемами ответов.
- Затронутые критерии из `docs/acceptance-criteria.md` выполнены.
- Для изменений в auth, правах, загрузке и раздаче — прогнан агент `security-reviewer`.

## Git
- Conventional Commits на английском: `feat(videos): ...`, `fix(security): ...`, `test(auth): ...`, `docs: ...`, `chore(infra): ...`.
- Коммит = связный осмысленный кусок (фича вместе с тестами). Не дробить по строчке и не склеивать этап в один коммит.
- Этап = ветка (`feat/...`), merge в `main` через `--no-ff` **только после ревью инженера**.
- Не делать `push`, `push --force`, `rebase` опубликованной истории и `reset --hard` без явной просьбы.
- В конце сообщения коммита: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Команды (после этапа 2)
```
./deploy.sh                                   # деплой на чистой Ubuntu (секреты, TLS, стек)
./deploy.sh --skip-os-check --host 127.0.0.1  # то же локально (Windows/macOS с Docker)
docker compose up -d --build --wait nginx api worker   # пересобрать и поднять уже настроенный стек
docker compose --profile test run --rm --build tests   # тесты бэкенда (реальные Postgres и Garage)
docker compose --profile test run --rm --no-deps tests sh -c "ruff check . && ruff format --check . && mypy app scripts tests"
infra/scripts/smoke.sh https://127.0.0.1      # smoke инфраструктуры через nginx
docker compose --profile seed run --rm seed   # демо-данные (идемпотентно; deploy.sh делает сам, --no-seed — пропустить)
infra/scripts/e2e.sh                          # Playwright e2e против стенда (создаёт тестовые аккаунты e2e_*/own_*/frd_*)
# фронт: node_modules ставятся в Linux-контейнере (npm 11), проверки там же
docker run --rm -v "$PWD/frontend:/app" -w /app node:24.22.2-alpine sh -c "npm ci && npm run lint && npm run typecheck && npm test"
```
Тесты бэкенда работают только с базой `pogchamptube_test`, её создаёт init-скрипт Postgres на пустом томе. На стенде, развёрнутом до этапа 3, базу нужно создать один раз вручную (SQL — в `infra/postgres/init-roles.sh`). Шаблон `.env` — `.env.example` (без значений). Сам `.env` и его копии (`.env.bak`, `.env.local`, …) агенту читать запрещено.
