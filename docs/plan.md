# План: копия YouTube (тестовое задание)

> Исторический документ, утверждён до начала работ. Изменения по ходу: MinIO заменён на Garage ([ADR-0012](adr/0012-object-storage-garage.md), `minio-init` → `storage-init`); решения ревью этапа 1 — в [ADR-0011](adr/0011-centralized-policies-404.md) и [database.md](database.md). Актуальная архитектура — [architecture.md](architecture.md).

## Контекст
Тестовое задание: за 10 дней через ИИ построить копию YouTube. Проверяют: объём, похожесть на оригинал, деплой одной командой на чистой Ubuntu, архитектуру, БД, ИИ-обвязку, безопасность, git-историю. Фиксировано: Python + FastAPI, PostgreSQL, Swagger `/docs`, простой фронт, весь код через ИИ (сдаём `*.jsonl` сессий + обвязку как есть).

Принципы работы: **просто → надёжно → безопасно**; после каждого этапа — пауза на ревью; все спорные моменты — вопросом; best practices каждой технологии.

### Принятые решения (согласованы)
| Вопрос | Решение | Почему |
|---|---|---|
| Фронт | **React 19 + Vite + TypeScript**, React Router, TanStack Query, hls.js, CSS Modules (без UI-кита) | меньше boilerplate → больше экранов; статика через nginx; ИИ генерирует React стабильнее всего; без UI-кита проще повторить вид YouTube |
| Фоновая обработка | **Очередь в PostgreSQL** (`jobs` + `SELECT … FOR UPDATE SKIP LOCKED`) | задача создаётся в той же транзакции, что и видео (нет dual-write), на 1 компонент меньше, ретраи/таймауты явно в коде, легко тестировать |
| Раздача | **HLS 360p + 720p** (ffmpeg), hls.js в плеере | адаптивность и выбор качества как у YouTube |
| HTTPS | **Всегда self-signed TLS** (генерируется при деплое, SAN = IP сервера), 80 → 301 на 443 | шифрование всегда, cookie всегда `Secure`; HSTS **не** включаем (с self-signed это ловушка) |

### Прочие решения (по умолчанию, можно оспорить на ревью)
- **Бэкенд**: Python 3.12, FastAPI, SQLAlchemy 2.0 (async) + asyncpg, Alembic, Pydantic v2 + pydantic-settings, `uv` (lock-файл), boto3 (S3), argon2-cffi. Линт и проверки: ruff, mypy, bandit, pip-audit.
- **Объектное хранилище**: MinIO (S3-совместимое), бакеты приватные: `raw` (исходники), `media` (HLS + превью + аватары).
- **Аутентификация**: серверные сессии (а не JWT). Случайный токен хранится в httpOnly + Secure + SameSite=Lax cookie, в БД лежит только sha256 от него. Сессию можно отозвать мгновенно (бан, смена роли, logout), и nginx `auth_request` для медиа проверяет её тем же механизмом. JWT в localStorage уязвим к XSS — отказываемся.
- **Загрузка**: браузер грузит файл **напрямую в MinIO** по presigned POST. Политика ограничивает ключ, размер (`content-length-range`) и content-type. Запрос идёт через тот же nginx (тот же origin, без CORS), а API не проксирует гигабайты. Прогресс показываем через `XMLHttpRequest.upload.onprogress`.
- **Раздача медиа**: `/media/{video_id}/…` → nginx `auth_request` → `/internal/media-auth` (проверка видимости, статуса модерации и сессии) → proxy в MinIO. Приватность проверяется на **каждом** сегменте, доступ отзывается мгновенно.
- **Поиск**: по названию через `pg_trgm` (GIN-индекс, ILIKE и similarity). Работает с русским, отдельный движок не нужен.
- **Структура бэкенда**: модульный монолит по доменам. Каждый модуль: `router` (HTTP) → `service` (бизнес-логика) → `models`. Права проверяются централизованно в `policies.py`. Worker — отдельный процесс на том же коде.
- **Имя проекта и бренд**: **PogChampTube** (папка `c:\Users\maxlo\dev\PogChampTube`), свой логотип (не используем товарный знак YouTube), всё остальное — максимально похоже по раскладке и стилю.
- **Docker**: локально уже установлен и используется для разработки. `deploy.sh` всё равно ставит Docker на чистой Ubuntu, если его там нет, а если есть — пропускает этот шаг.
- **Лимиты**: файл до 2 ГБ, длительность до 60 мин; ВМ минимум 2 vCPU / 4 ГБ RAM (указываем в README).
- **Видимость**: public, unlisted (доступ по ссылке) и private с allowlist.
- **GitHub**: репозиторий есть → CI в GitHub Actions; push только по вашей команде.
- **Целевая ОС**: Ubuntu 24.04 LTS (проверяем и 22.04).
- **Git**: Conventional Commits, на каждый этап своя ветка `feat/…` → merge `--no-ff` в `main` после вашего ревью. Коммиты — осмысленными связными кусками, без мелочёвки и без склейки.

## Архитектура (runtime)
```
Browser ──HTTPS──> nginx (TLS, статика SPA, rate limit, security headers)
                    ├─ /api/*, /docs      → api (FastAPI, uvicorn, non-root)
                    ├─ /upload/raw/*      → minio (presigned POST, path-style)
                    └─ /media/*  ─auth_request→ api /internal/media-auth → minio
api ──> postgres (данные + очередь jobs)    api ──> minio (presign, HEAD)
worker ──> postgres (claim job SKIP LOCKED) ──> minio (raw → ffprobe/ffmpeg → media)
одноразовые: migrate (alembic upgrade), minio-init (бакеты + app-пользователь с минимальными правами), seed
```
Наружу открыты только 80/443. Postgres и MinIO живут во внутренней docker-сети.

### Жизненный цикл видео (state machine)
`draft/uploading` → (клиент: `POST /videos/{id}/complete`; API делает HEAD объекта и сверяет размер) → `queued` (job создаётся в той же транзакции) → `processing` → `ready` | `failed`.
Модерация — **ортогональное** поле `moderation_state: ok | hidden`. Видимость — `visibility: public | unlisted | private`.
Worker: ffprobe (валидация реального контента, лимиты длительности и разрешения) → ffmpeg с `-protocol_whitelist file,pipe` (защита от SSRF через вредоносные плейлисты) → HLS 360/720 + превью-кадр → загрузка в `media` → `ready`. Таймаут, ограниченное число ретраев, зависшие задачи возвращаются в очередь по `locked_until`.

## Схема БД (основное)
- `users` (id uuid, email citext uniq, username uniq, password_hash, role enum `user|moderator|admin`, is_banned, created_at)
- `channels` 1:1 с users (handle uniq, title, description, avatar_key, banner_key, subscribers_count)
- `sessions` (id, user_id FK, token_hash uniq, created_at, expires_at, last_seen_at, ip, user_agent)
- `videos` (id, channel_id FK, title, description, visibility, status, moderation_state, duration_s, width, height, raw_key, hls_prefix, thumbnail_key, views/likes/dislikes/comments_count, published_at, created_at, updated_at); индексы: trgm(title), (status, visibility, moderation_state, published_at)
- `video_access` (video_id, user_id) PK — кому владелец открыл приватное видео
- `video_reactions` (user_id, video_id) PK, value ±1
- `comments` (id, video_id, user_id, parent_id NULL — один уровень ответов, body, created_at, deleted_at)
- `subscriptions` (subscriber_id, channel_id) PK, CHECK, что нельзя подписаться на себя
- `playlists` (id, channel_id, title, visibility) / `playlist_items` (playlist_id, video_id, position)
- `reports` (id, video_id, reporter_id, reason enum, details, status `open|resolved|rejected`, resolved_by, resolved_at); UNIQUE(video_id, reporter_id), пока жалоба открыта
- `moderation_actions` — аудит-лог (actor_id, action, target, reason, created_at)
- `jobs` (id, type, payload jsonb, status, attempts, max_attempts, locked_until, last_error, timestamps)
- `video_views` — дедупликация просмотров (video_id, viewer_key, day)

Денормализованные счётчики обновляются атомарно (`UPDATE … SET x = x + 1`) в той же транзакции, что и действие. Повторный лайк — upsert, гонок нет. Байты лежат в MinIO, в БД хранятся только ключи объектов.

## Безопасность (встроена с этапа 1, не прикручиваем в конце)
- Пароли — Argon2id, политика длины, одинаковые ответы при ошибке логина и регистрации (без user enumeration). Rate limit: nginx `limit_req` + счётчик неудачных попыток на аккаунт.
- Сессии: ротация при логине, инвалидация при logout, бане и смене роли; TTL + idle timeout.
- CSRF: SameSite=Lax + проверка `Origin` и обязательный заголовок `X-Requested-With` на всех изменяющих запросах.
- AuthZ: проверки на уровне объектов в `policies.py`. Для чужого приватного или скрытого видео — 404 (не раскрываем, что оно существует). Mass assignment невозможен (у Pydantic-схем входа нет полей role/status). Модератор не может повышать роли, это делает только admin.
- Ввод: Pydantic с лимитами длины, только параметризованный SQL, React экранирует вывод, вставка сырого HTML запрещена правилом линтера (`react/no-danger`).
- Заголовки: строгая CSP (`script-src 'self'`, шрифты лежат локально), `X-Content-Type-Options`, `frame-ancestors 'none'`, `Referrer-Policy`, `Permissions-Policy`.
- Загрузки: лимит размера в presigned-политике, ключ объекта генерирует сервер (uuid, без пути от пользователя), реальная валидация через ffprobe, ffmpeg в изоляции (non-root, лимиты CPU/RAM, таймаут, protocol whitelist). Изображения (аватар, превью) перекодируются через Pillow с лимитом на decompression bomb, EXIF удаляется.
- Инфраструктура: секреты генерируются при деплое (`openssl rand`), `.env` с правами 600 и в `.gitignore`. У приложения свой MinIO-пользователь с минимальной политикой (не root). Контейнеры non-root, образы с зафиксированными версиями, БД и MinIO наружу не открыты, у сервисов есть healthchecks.
- Supply chain: lock-файлы (uv.lock, package-lock.json), `pip-audit` и `npm audit` в CI.
- Модель угроз (STRIDE) — `docs/security/threat-model.md`.

## Агентная обвязка (часть оценки)
- `CLAUDE.md` — цели, архитектурные инварианты, стиль, «definition of done», запреты (никаких секретов в коде, никакой вставки сырого HTML, все эндпоинты через policies).
- `.claude/settings.json` — permissions (allow: тесты, линтеры, docker compose; deny: чтение `.env`, `rm -rf`, `git push --force`) и hooks (ruff format и eslint после правок, тесты перед коммитом).
- `.claude/agents/`: `security-reviewer` (ревью диффа по OWASP), `test-writer` (тесты критичного поведения), `code-reviewer` (архитектурные инварианты).
- `.claude/skills/`: `new-endpoint` (шаблон router + schema + service + policy + тест), `db-migration` (правила Alembic), `pentest` (чек-лист атаки).
- `.claude/commands/`: `/stage-review` (сводка этапа для вашего ревью), `/verify-deploy`.
- `.mcp.json` — Playwright MCP (визуальная сверка UI и e2e-прогон).
- `docs/ai-workflow.md` — как декомпозировали задачи, какие промпты, как проверяли результат ИИ.

**Гигиена сессий (важно для сдачи):** все сессии после этого запускаем **из папки проекта** `c:\Users\maxlo\dev\PogChampTube`. Тогда диалоги ложатся в отдельный `~/.claude/projects/c--Users-maxlo-dev-PogChampTube/` и туда не попадают чужие переписки. Текущую сессию планирования (лежит в `c--Users-maxlo-dev/`) копируем отдельно по её id вместе с подкаталогом subagents. Глобальные скиллы из `~/.claude/skills`, если они использовались (react-*), тоже кладём в архив как есть.

## Этапы (после каждого — стоп и ваше ревью)

**Этап 0. Каркас и обвязка** (день 1)
`git init` в `PogChampTube/`, `.gitignore`, `.editorconfig`, `CLAUDE.md`, `.claude/*`, `.mcp.json`, перенос этого плана в `docs/plan.md`.
Коммиты: `chore: init repo`, `chore(ai): add agent harness`.

**Этап 1. Проектные документы** (день 1)
`docs/architecture.md` (схема, ADR-лист), `docs/adr/0001…` (по каждому решению из таблиц выше), `docs/database.md` (ERD на mermaid), `docs/security/threat-model.md`, `docs/acceptance-criteria.md` — **собственные критерии «работает правильно»** по каждой фиче (например: «приватное видео: аноним, посторонний и владелец из allowlist → 404/404/200, в том числе для HLS-сегментов»). Это контракт для тестов.

**Этап 2. Инфраструктура и деплой — раньше всего остального** (день 2)
`docker-compose.yml` (nginx, api, worker, postgres, minio, minio-init, migrate), Dockerfile'ы (multi-stage, non-root), nginx-конфиг (TLS, headers, limit_req, auth_request), `deploy.sh`: проверка ОС → установка Docker из официального apt-репозитория → генерация `.env` и сертификата → `docker compose up -d --build --wait` → миграции → `seed` (флаг `--no-seed`) → вывод URL и демо-логинов. Скрипт идемпотентный. API пока отдаёт только `/healthz`.
Проверка: прогон на **чистой Ubuntu-ВМ** (Hyper-V Quick Create или Multipass). Это ваш шаг: на Windows у меня нет чистой ВМ.

**Этап 3. Бэкенд-ядро + аутентификация + фронт-каркас** (дни 2–3)
Конфиг, DB-сессия, базовые модели, Alembic. Auth: register / login / logout / me, роли, сессии, CSRF, rate limit. Фронт: Vite-проект, layout YouTube (шапка с поиском, сайдбар, сетка), страницы входа и регистрации. Тесты pytest на реальном Postgres (compose test-профиль).

**Этап 4. Сердце: загрузка → обработка → раздача** (дни 3–5)
API: `POST /videos` (draft + presigned POST), `POST /videos/{id}/complete`, статус, редактирование метаданных, видимость, allowlist приватного доступа. Worker: очередь, ffprobe и ffmpeg HLS, превью, ретраи. `/internal/media-auth`. Фронт: страница загрузки (выбор файла, drag&drop, прогресс, метаданные, статус обработки), страница просмотра с плеером (hls.js, выбор качества). Самый плотный блок тестов: state machine, авторизация медиа, подмена ключа, превышение размера, битый файл → `failed`.

**Этап 5. Социальное** (дни 5–7)
Лайки и дизлайки, комментарии с ответами, подписки, канал (вкладки «Видео» и «Плейлисты», баннер, кнопка подписки), плейлисты, главная лента, поиск по названию, счётчик просмотров, «Мои видео» (лайт-студия). Фронт по каждому пункту + тесты.

**Этап 6. Модерация и админка** (день 7)
Жалобы (форма на видео), очередь жалоб для модератора, скрытие и восстановление видео, бан пользователя, назначение ролей (только admin), аудит-лог. Первый admin создаётся из `.env` при деплое (`ADMIN_EMAIL` и пароль генерируются и выводятся в консоль).

**Этап 7. Демо-данные и e2e** (день 8)
`seed`: 5–8 пользователей (включая moderator и admin), ~20 видео, которые генерирует ffmpeg (lavfi testsrc + синус, разные цвета и надписи, без лицензионных проблем) и которые проходят **через реальный пайплайн**, комментарии, лайки, подписки, плейлисты, жалобы, приватное видео с allowlist. Playwright e2e: «регистрация → загрузка → просмотр → лайк и комментарий» + приватное видео. CI: `.github/workflows/ci.yml` (линт, типы, тесты, аудит зависимостей).

**Этап 8. Полировка похожести и документация** (день 9)
Сверка UI с YouTube (отступы, карточки, шапка, адаптив, тёмная тема), skeleton-загрузка, `README.md` (быстрый старт, демо-учётки, архитектура кратко), `docs/` (API, эксплуатация: логи, бэкап `pg_dump` + MinIO, обновление, troubleshooting).

**Этап 9. Пентест — моя попытка взломать проект** (день 9–10)
По чек-листу из скилла `pentest`, с реальными запросами к развёрнутому стенду:
IDOR и обход приватности (API, HLS-плейлисты и сегменты, превью, комментарии к приватному видео, поиск, лента канала); эскалация ролей и mass assignment; CSRF; фиксация и угон сессии; брутфорс и перечисление пользователей; XSS (title, description, comments, handle); SQLi в поиске и пагинации; злоупотребление presigned-политикой (чужой ключ, превышение размера, другой content-type); вредоносные файлы (HLS/concat-плейлист для SSRF в ffmpeg, полиглоты, огромное разрешение, decompression bomb); path traversal в ключах; гонки (двойной лайк, двойной complete); утечки в ошибках и `/docs`; скан портов; аудит зависимостей и образов.
Результат: `docs/security/pentest-report.md` (находка → риск → фикс → регрессионный тест). Каждый фикс — отдельный коммит `fix(security): …`.

**Этап 10. Сборка сдачи** (день 10)
Финальный прогон `deploy.sh` на свежей ВМ из zip. Копирование `*.jsonl` (целиком, без правок) в `ai-sessions/`, проверка, что вся обвязка на месте. Zip всего репозитория вместе с `.git`.

## Verification (как проверяем «работает»)
- Каждый этап: `pytest` (unit + integration на реальных Postgres и MinIO), `ruff`, `mypy`, `eslint`, `tsc`, сборка фронта.
- С этапа 2: `deploy.sh` на чистой Ubuntu 24.04 ВМ → открыть `https://<IP>` → сценарий из критериев приёмки.
- Этап 7+: Playwright e2e против развёрнутого стенда (`ignoreHTTPSErrors`).
- Перед каждым merge: агент `security-reviewer` по диффу + ваше ревью.

## Открытые вопросы
Все закрыты. Новые спорные моменты задаём по ходу этапов.
