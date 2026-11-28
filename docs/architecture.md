# Архитектура PogChampTube

Документ описывает, **из чего состоит система и как по ней идут запросы**. Почему выбрано именно так — в ADR ([список ниже](#журнал-решений-adr)). Схема БД — [database.md](database.md), модель угроз — [security/threat-model.md](security/threat-model.md), контракт поведения — [acceptance-criteria.md](acceptance-criteria.md).

## 1. Контекст

Видеохостинг в стиле YouTube: регистрация, канал, загрузка видео, обработка в HLS, просмотр с выбором качества, лайки, комментарии, подписки, плейлисты, поиск, модерация. Разворачивается одной командой (`deploy.sh`) на чистой Ubuntu 24.04 (минимум 2 vCPU / 4 ГБ RAM).

Нефункциональные приоритеты: **просто → надёжно → безопасно**. Это одна ВМ и умеренная нагрузка, поэтому горизонтальное масштабирование не проектируем, но и не закрываем ему дорогу: API и worker не хранят состояние в процессе.

## 2. Компоненты (runtime)

```mermaid
flowchart LR
    B[Browser<br/>React SPA + hls.js]
    subgraph host[Ubuntu VM — наружу только 80/443]
        N[nginx<br/>TLS · статика · limit_req · headers]
        A[api<br/>FastAPI / uvicorn]
        W[worker<br/>тот же код, отдельный процесс]
        P[(PostgreSQL 16<br/>данные + очередь jobs)]
        M[(MinIO<br/>raw · media)]
    end
    B -- HTTPS --> N
    N -- /api/*, /docs --> A
    N -- /upload/raw/* --> M
    N -- /media/* auth_request --> A
    N -- /media/* после 2xx --> M
    A --> P
    A -- presign, HEAD --> M
    W -- claim SKIP LOCKED --> P
    W -- raw → ffmpeg → media --> M
```

| Компонент | Ответственность | Не делает |
|---|---|---|
| **nginx** | TLS (self-signed), редирект 80→443, раздача собранного SPA, проксирование, `limit_req`, security-заголовки, `auth_request` для медиа | бизнес-логику |
| **api** | HTTP API (`/api/v1/*`), Swagger `/docs`, выдача presigned-политик, проверка прав, `/internal/media-auth` | не пропускает через себя байты видео и картинок |
| **worker** | забирает задачи из `jobs`, ffprobe/ffmpeg → HLS 360p/720p + превью, перекодирование картинок (Pillow) | не принимает HTTP-запросы |
| **PostgreSQL** | все данные, очередь задач, поиск (`pg_trgm`) | — |
| **MinIO** | бакет `raw` — исходники загрузок, `media` — HLS, превью, аватары, баннеры. Оба приватные | — |
| одноразовые | `migrate` (`alembic upgrade head`), `minio-init` (бакеты + пользователь приложения с минимальной политикой), `seed` (демо-данные) | — |

Postgres и MinIO доступны только во внутренней docker-сети. Все контейнеры работают от non-root пользователя и имеют healthcheck.

## 3. Структура кода

```
backend/app/
  main.py                 сборка FastAPI-приложения, подключение роутеров, middleware (CSRF)
  core/
    config.py             Settings (pydantic-settings, только env)
    db.py                 async engine, session dependency, транзакции
    security.py           хэширование паролей (Argon2id), токены сессий, current_user
    policies.py           ВСЕ проверки прав (can_view_video, can_edit_video, …)
    storage.py            S3-клиент: presigned POST/GET, HEAD, delete
    errors.py             единый формат ошибок
  modules/
    auth/  users/  channels/  videos/  reactions/  comments/
    subscriptions/  playlists/  search/  moderation/  media_auth/
      router.py → service.py → models.py, schemas.py
  worker/
    main.py               цикл: claim → handle → ack/retry
    jobs.py               постановка и захват задач
    ffmpeg.py             ЕДИНСТВЕННАЯ обёртка над ffprobe/ffmpeg
    handlers/             transcode_video, process_image, delete_media
backend/migrations/       Alembic
frontend/src/  pages/ components/ api/ hooks/
```

Правило зависимостей: `router → service → models`. Роутер только разбирает запрос, вызывает сервис и формирует ответ. Сервис владеет транзакцией и вызывает `policies`. Модули могут вызывать сервисы друг друга, но не роутеры.

## 4. Ключевые потоки

### 4.1 Загрузка видео

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as nginx
    participant A as api
    participant P as Postgres
    participant M as MinIO
    participant W as worker
    B->>N: POST /api/v1/videos {title, description, visibility}
    N->>A: proxy
    A->>P: INSERT video(status=uploading, raw_key=raw/{uuid})
    A-->>B: 201 {id, upload: {url:/upload/raw/, fields(policy, signature)}}
    B->>N: POST /upload/raw/ (multipart, presigned)
    N->>M: proxy → /raw/ (политика: ключ, ≤2 ГБ, content-type video/*)
    M-->>B: 204
    B->>A: POST /api/v1/videos/{id}/complete
    A->>M: HEAD raw/{uuid} (существует? размер ≤ лимита?)
    A->>P: BEGIN; UPDATE videos SET status=queued WHERE status=uploading;<br/>INSERT jobs(transcode_video); COMMIT
    A-->>B: 202 {status: queued}
    W->>P: claim job (FOR UPDATE SKIP LOCKED)
    W->>M: GET raw → ffprobe → ffmpeg HLS 360/720 + thumb → PUT media/v/{id}/…
    W->>P: UPDATE videos SET status=ready, duration, hls_prefix, published_at
    B->>A: GET /api/v1/videos/{id} (поллинг статуса)
```

- Ключ объекта генерирует сервер (`raw/{uuid}`), presigned-политика жёстко фиксирует ключ (`eq $key`), размер (`content-length-range`) и `starts-with $Content-Type video/`. Политика живёт 1 час.
- `complete` идемпотентен по смыслу: переход выполняется условным `UPDATE … WHERE status='uploading'`, поэтому повторный или параллельный вызов получает 409, а лишняя задача не создаётся.
- Подписанная POST-политика не зависит от Host, поэтому браузер шлёт форму на тот же origin (`/upload/raw/`), а nginx переписывает путь в `/raw/` MinIO. CORS не нужен.

### 4.2 Обработка (worker)

1. Захват: `UPDATE jobs SET status='running', attempts=attempts+1, locked_until=now()+timeout WHERE id = (SELECT id … WHERE (status='queued' AND run_after<=now()) OR (status='running' AND locked_until<now()) ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING …`. Зависшая задача (worker упал) снова становится доступной после `locked_until`.
2. `transcode_video`: скачать исходник во временный каталог → `ffprobe` (есть видеопоток, длительность ≤ 60 мин, стороны ≤ 4096 px) → `ffmpeg` с `-protocol_whitelist file,pipe`, таймаутом и лимитами → HLS-варианты 360p и 720p (720p только если исходник ≥ 720 px по высоте, апскейла нет) + `master.m3u8` + кадр-превью → загрузка в `media/v/{video_id}/…` → `status=ready` в той же транзакции, что и `jobs.status=done`.
3. Ошибка: если `attempts < max_attempts` и ошибка временная (сеть, MinIO), задача возвращается в `queued` с `run_after = now() + backoff`. Ошибка контента (ffprobe отверг файл) не ретраится. Финальная ошибка ставит `videos.status=failed` с пользовательской причиной (без stderr ffmpeg).
4. Исходник в `raw` удаляется после успешной обработки.

Worker опрашивает очередь раз в 1–2 с. Этого достаточно, `LISTEN/NOTIFY` не нужен.

### 4.3 Просмотр и раздача медиа

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser (hls.js)
    participant N as nginx
    participant A as api /internal/media-auth
    participant M as MinIO
    B->>N: GET /media/v/{video_id}/720p/seg_0003.ts (cookie)
    N->>A: auth_request (X-Original-URI, Cookie)
    A->>A: разбор пути строгим regex → policies.can_view_video(user, video)
    alt доступ есть
        A-->>N: 204 + X-Media-Upstream: /media/v/{id}/720p/seg_0003.ts?X-Amz-…(presigned GET, 60 с)
        N->>M: proxy_pass http://minio:9000$upstream
        M-->>B: 200 bytes
    else нет доступа / нет видео / не готово / скрыто
        A-->>N: 404
        N-->>B: 404
    end
```

- Бакет `media` остаётся приватным: nginx не имеет ключей MinIO и ходит в него только по короткоживущей presigned-ссылке, которую API выдаёт в ответе `auth_request` ([ADR-0008](adr/0008-media-delivery-auth-request.md)).
- Права проверяются на **каждом** запросе (плейлист, сегмент, превью). Если сменить видимость, забанить пользователя или скрыть видео, это подействует со следующего сегмента.
- Публичные картинки (аватары, баннеры: `/media/i/{uuid}.webp`) проходят ту же цепочку, политика для них просто всегда разрешает доступ.
- Ответы медиа кэшируются браузером как `private`, сегменты — с `max-age`. Плейлисты не кэшируются.

### 4.4 Аутентификация

- `POST /api/v1/auth/login` проверяет Argon2id, создаёт сессию (32 байта `secrets.token_urlsafe`, в БД хранится `sha256(token)`) и ставит cookie `pct_session` с флагами `HttpOnly; Secure; SameSite=Lax; Path=/`.
- `current_user` (dependency) ищет сессию по хэшу, проверяет `expires_at` (абсолютный TTL 30 дней) и idle timeout (7 дней по `last_seen_at`). `last_seen_at` обновляется не чаще раза в 5 минут, чтобы не писать в БД на каждый HLS-сегмент.
- CSRF-middleware для `POST/PUT/PATCH/DELETE`: `Origin` должен совпадать с `PUBLIC_ORIGIN`, заголовок `X-Requested-With: XMLHttpRequest` обязателен. Вместе с `SameSite=Lax` этого достаточно ([ADR-0006](adr/0006-server-side-sessions.md)).

## 5. API — соглашения

- Префикс `/api/v1`. Swagger на `/docs`, схема на `/openapi.json`.
- Ошибки в едином формате: `{"error": {"code": "video_not_found", "message": "..."}}`. Наружу не уходят стектрейсы, SQL и stderr ffmpeg.
- Пагинация курсорная (keyset) по `(published_at, id)` или `(created_at, id)`: `?cursor=…&limit=…`, `limit ≤ 50`.
- Время в UTC, ISO 8601. Идентификаторы — UUID (v4).
- Невидимый объект → **404** (не 403). Код 403 отдаётся только там, где объект заведомо виден пользователю, но действие ему запрещено (например, модератор пытается назначить роль).

## 6. Конфигурация и секреты

Только переменные окружения, читаются в `app/core/config.py`. `deploy.sh` генерирует `.env` (права 600) с `openssl rand`: пароль Postgres, root-ключи MinIO, ключи пользователя приложения MinIO, пароль первого admin. В репозитории лежит только `.env.example` без значений.

## 7. Наблюдаемость и эксплуатация (минимум)

- Логи в stdout в JSON (`docker compose logs`). В логах нет токенов, паролей, cookie и presigned-подписей.
- `GET /healthz` (жив ли процесс) и `GET /readyz` (доступны ли БД и MinIO) — для healthcheck в compose.
- Бэкап: `pg_dump` + `mc mirror` бакета `media` (описывается на этапе 8).

## Журнал решений (ADR)

| № | Решение | Статус |
|---|---|---|
| [0001](adr/0001-modular-monolith.md) | Модульный монолит на FastAPI, worker — тот же код | принято |
| [0002](adr/0002-frontend-react-vite.md) | Фронт: React 19 + Vite + TS, без UI-кита | принято |
| [0003](adr/0003-postgres-job-queue.md) | Очередь задач в PostgreSQL (`SKIP LOCKED`) | принято |
| [0004](adr/0004-hls-360-720.md) | Раздача HLS 360p + 720p, hls.js | принято |
| [0005](adr/0005-self-signed-tls.md) | Всегда TLS (self-signed), без HSTS | принято |
| [0006](adr/0006-server-side-sessions.md) | Серверные сессии в cookie вместо JWT, CSRF через Origin + заголовок | принято |
| [0007](adr/0007-direct-upload-presigned-post.md) | Загрузка напрямую в MinIO по presigned POST | принято |
| [0008](adr/0008-media-delivery-auth-request.md) | Раздача медиа: nginx `auth_request` + presigned GET | принято |
| [0009](adr/0009-object-storage-minio.md) | MinIO как S3-хранилище, приватные бакеты, отдельный пользователь | принято |
| [0010](adr/0010-search-pg-trgm.md) | Поиск по названию через `pg_trgm` | принято |
| [0011](adr/0011-centralized-policies-404.md) | Права централизованно в `policies.py`, невидимое → 404 | принято |
