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
        M[(Garage<br/>raw · media)]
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
| **Garage** | бакет `raw` — исходники загрузок, `media` — HLS, превью, аватары, баннеры. Оба приватные | — |
| одноразовые | `migrate` (`alembic upgrade head`), `storage-init` (layout, бакеты, ключи api и worker с минимальными правами, lifecycle), `seed` (демо-данные) | — |

Postgres и Garage доступны только во внутренней docker-сети. Все контейнеры работают от non-root пользователя и имеют healthcheck.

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

Правило зависимостей: `router → service → models`. Транзакциями владеет сервис: `async with db.begin(): …`. Сессии БД создаются с `autobegin=False`, поэтому запрос вне явной транзакции сразу падает. Загрузка объекта, проверка политики и изменение идут в одной транзакции. Пользователь из `current_user` отсоединён от сессии: сервис использует его поля (`user.id`), а не ленивую загрузку связей. Хэширование паролей (Argon2) выполняется в пуле потоков, не больше 4 одновременно, чтобы не блокировать event loop. Роутер только разбирает запрос, вызывает сервис и формирует ответ. Сервис владеет транзакцией и вызывает `policies`. Модули могут вызывать сервисы друг друга, но не роутеры.

## 4. Ключевые потоки

### 4.1 Загрузка видео

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as nginx
    participant A as api
    participant P as Postgres
    participant M as Garage
    participant W as worker
    B->>N: POST /api/v1/videos {title, description, visibility}
    N->>A: proxy
    A->>P: INSERT video(status=uploading, raw_key={uuid})
    A-->>B: 201 {id, upload: {url:/upload/raw/, fields(policy, signature)}}
    B->>N: POST /upload/raw/ (multipart, presigned)
    N->>M: proxy → /raw/ (политика: ключ, ≤2 ГБ, content-type video/*)
    M-->>B: 204
    B->>A: POST /api/v1/videos/{id}/complete
    A->>M: HEAD raw:{uuid} (существует? размер ≤ лимита?)
    A->>P: BEGIN; UPDATE videos SET status=queued WHERE status=uploading;<br/>INSERT jobs(transcode_video); COMMIT
    A-->>B: 202 {status: queued}
    W->>P: claim job (FOR UPDATE SKIP LOCKED)
    W->>M: GET raw → ffprobe → ffmpeg HLS 360/720 + thumb → PUT media/v/{id}/…
    W->>P: UPDATE videos SET status=ready, duration, hls_prefix, published_at
    B->>A: GET /api/v1/videos/{id} (поллинг статуса)
```

- Ключ объекта генерирует сервер (бакет `raw`, ключ `{uuid}`), presigned-политика жёстко фиксирует ключ (`eq $key`), размер (`content-length-range`) и `starts-with $Content-Type video/`. Политика живёт 1 час.
- nginx на `location = /upload/raw/` пропускает только `POST` (`limit_except POST { deny all; }`) и вырезает `Cookie` и `Authorization` перед Garage, чтобы снаружи не было доступно остальное S3 API.
- `complete` идемпотентен по смыслу: переход выполняется условным `UPDATE … WHERE status='uploading'`, поэтому повторный или параллельный вызов получает 409, а лишняя задача не создаётся.
- Подписанная POST-политика не зависит от Host, поэтому браузер шлёт форму на тот же origin (`/upload/raw/`), а nginx переписывает путь в `/raw/` Garage. CORS не нужен.

### 4.2 Обработка (worker)

1. Захват — один SQL-запрос ([ADR-0003](adr/0003-postgres-job-queue.md)): берутся задачи с `attempts < max_attempts`, которые в `queued` или зависли в `running` (`locked_until` в прошлом). В той же транзакции видео переходит в `processing`.
2. `transcode_video`: скачать исходник во временный каталог (docker volume на диске, не tmpfs: исходник до 2 ГБ) → `ffprobe` → проверки → `ffmpeg` → HLS-варианты 360p и 720p (720p только если исходник ≥ 720 px по высоте, апскейла нет) + `master.m3u8` + кадр-превью → загрузка в `media/v/{video_id}/…` → `status=ready` (условно, `WHERE status='processing'`) в той же транзакции, что и `jobs.status=done`.
   - ffprobe и ffmpeg запускаются через обёртку `app/worker/ffmpeg.py` с параметрами:
     - `-protocol_whitelist file,pipe`;
     - **`-format_whitelist mov,mp4,m4a,matroska,webm,avi,flv,mpegts,ogg`** — без этого вложенный HLS/concat-плейлист внутри «видео» прочитает локальные файлы (`/proc/self/environ`) через разрешённый `file`;
     - пустое окружение (`env={}`), таймаут, список аргументов.
   - Проверки по ffprobe: `format_name` из allowlist, ровно один видеопоток и не больше одного аудио, длительность ≤ 60 мин, стороны ≤ 4096 px, fps ≤ 60. Заголовкам контейнера доверять нельзя, поэтому ffmpeg дополнительно обрезает выход `-t 3600`.
3. Ошибка: если `attempts < max_attempts` и ошибка инфраструктурная (Garage, БД), задача возвращается в `queued` с `run_after = now() + backoff`. Ошибка контента (ffprobe отверг файл, таймаут ffmpeg) не ретраится. Финальная ошибка ставит `videos.status=failed` с пользовательской причиной (без stderr ffmpeg).
4. Исходник в `raw` удаляется после успешной обработки. Если видео удалили во время обработки, финальный `UPDATE` затрагивает 0 строк, и worker удаляет то, что успел загрузить.
5. Суточная уборка — таймер в цикле worker ([database.md](database.md#уборка)).

Worker опрашивает очередь раз в 1–2 с. Этого достаточно, `LISTEN/NOTIFY` не нужен.

### 4.3 Просмотр и раздача медиа

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser (hls.js)
    participant N as nginx
    participant A as api /internal/media-auth
    participant M as Garage
    B->>N: GET /media/v/{video_id}/720p/seg_00003.ts (cookie)
    N->>A: auth_request (X-Original-URI, Cookie)
    A->>A: разбор пути строгим regex → policies.can_view_video(user, video)
    alt доступ есть
        A-->>N: 204 + X-Media-Upstream: /media/v/{id}/720p/seg_00003.ts?X-Amz-…(presigned GET, 60 с)
        N->>M: proxy_pass http://garage:3900$upstream
        M-->>B: 200 bytes
    else нет доступа / нет видео / не готово / скрыто / плохой путь
        A-->>N: 403 (auth_request понимает только 2xx/401/403)
        N-->>B: 404 (error_page 401 403 =404)
    end
```

- Бакет `media` остаётся приватным: nginx не имеет ключей Garage и ходит в него только по короткоживущей presigned-ссылке, которую API выдаёт в ответе `auth_request` ([ADR-0008](adr/0008-media-delivery-auth-request.md)).
- Права проверяются на **каждом** запросе (плейлист, сегмент, превью). Если сменить видимость, забанить пользователя или скрыть видео, это подействует со следующего сегмента.
- Аватары и баннеры каналов (`/media/i/{uuid}.webp`) проходят ту же цепочку, политика для них всегда разрешает доступ. Превью видео (и автоматическое, и своё) лежат **только** под `/media/v/{video_id}/` и подчиняются правам видео.
- Ответы медиа кэшируются браузером как `private`, сегменты — с `max-age`. Плейлисты не кэшируются. Уже скачанные в кэш сегменты отзыв доступа не стирает (остаточный риск, [ADR-0008](adr/0008-media-delivery-auth-request.md)).
- nginx перед Garage вырезает `Cookie` и `Authorization`, пропускает только `GET/HEAD` и включает `proxy_intercept_errors on`: XML-ошибки хранилища (имя бакета, request-id) не доходят до клиента.

### 4.4 Аутентификация

- `POST /api/v1/auth/login` проверяет Argon2id, создаёт сессию (32 байта `secrets.token_urlsafe`, в БД хранится `sha256(token)`) и ставит cookie `pct_session` с флагами `HttpOnly; Secure; SameSite=Lax; Path=/`.
- `current_user` (dependency) ищет сессию по хэшу **с join на `users`**, проверяет `expires_at` (абсолютный TTL 30 дней), idle timeout (7 дней по `last_seen_at`) и `users.is_banned = false` на каждом запросе. Последнее закрывает гонку «логин в момент бана». `last_seen_at` обновляется не чаще раза в 5 минут, чтобы не писать в БД на каждый HLS-сегмент.
- CSRF-middleware для `POST/PUT/PATCH/DELETE`: `Origin` (если его нет — `Referer`; нет обоих — 403) должен совпадать с `PUBLIC_ORIGIN`, заголовок `X-Requested-With: XMLHttpRequest` обязателен. Вместе с `SameSite=Lax` этого достаточно ([ADR-0006](adr/0006-server-side-sessions.md)).
- IP клиента: nginx перезаписывает `X-Forwarded-For` и `X-Real-IP` значением `$remote_addr`. uvicorn доверяет proxy-заголовкам только от nginx (`--forwarded-allow-ips`). Подделанный XFF не влияет на ключ просмотра и логи.
- Лимиты nginx: `limit_req` 5 r/min на IP только для `POST /api/v1/auth/login` и `/register`, общий лимит на `/api/`. `GET /auth/me` под жёсткий лимит не попадает.

## 5. API — соглашения

- Префикс `/api/v1`. Swagger на `/docs`, схема на `/openapi.json`. Swagger UI по умолчанию грузит JS и CSS с CDN и содержит inline-скрипт. Поэтому ассеты swagger-ui кладём локально (`get_swagger_ui_html(swagger_js_url=…)`), а у `location /docs` своя CSP с хэшем скрипта. Глобальная CSP не ослабляется.
- Ошибки в едином формате: `{"error": {"code": "video_not_found", "message": "..."}}`. Наружу не уходят стектрейсы, SQL и stderr ffmpeg.
- Пагинация курсорная (keyset) по `(published_at, id)` или `(created_at, id)`: `?cursor=…&limit=…`, `limit ≤ 50`. Исключение — поиск, там `offset` ([ADR-0010](adr/0010-search-pg-trgm.md)).
- Нет GET-запросов, меняющих состояние: на этом держится защита SameSite=Lax. Счётчик просмотров меняется через `POST /videos/{id}/view`.
- Время в UTC, ISO 8601. Идентификаторы — UUID (v4).
- Невидимый объект → **404** (не 403). Код 403 отдаётся только там, где объект заведомо виден пользователю, но действие ему запрещено (например, модератор пытается назначить роль).

## 6. Конфигурация и секреты

Только переменные окружения, читаются в `app/core/config.py`. `deploy.sh` генерирует `.env` (права 600) с `openssl rand`: пароли ролей Postgres (bootstrap-суперпользователь, `pct_owner`, `pct_api`, `pct_worker`), `rpc_secret`, admin- и metrics-токены Garage, S3-ключи `api` и `worker`, секрет HMAC для ключей просмотров. Там же пароль первого admin и пароли демо-аккаунтов; они печатаются в консоль один раз, при генерации. В репозитории лежит только шаблон `.env.example` без значений. Секреты не перегенерируются при повторном деплое: они должны совпадать с уже инициализированными томами Postgres и Garage. Смена `--host` меняет только адрес и сертификат.

## 7. Наблюдаемость и эксплуатация (минимум)

- Логи в stdout в JSON (`docker compose logs`). В логах нет токенов, паролей, cookie и presigned-подписей.
- `GET /healthz` (жив ли процесс) используется healthcheck-ом compose. `GET /readyz` (доступны ли БД и Garage) — для диагностики изнутри сети (`docker compose exec api …`), снаружи недоступен.
- Бэкап: `pg_dump` + снимок тома `garage` при остановленных api и worker; команды, восстановление и обновление — [operations.md](operations.md).

## Журнал решений (ADR)

| № | Решение | Статус |
|---|---|---|
| [0001](adr/0001-modular-monolith.md) | Модульный монолит на FastAPI, worker — тот же код | принято |
| [0002](adr/0002-frontend-react-vite.md) | Фронт: React 19 + Vite + TS, без UI-кита | принято |
| [0003](adr/0003-postgres-job-queue.md) | Очередь задач в PostgreSQL (`SKIP LOCKED`) | принято |
| [0004](adr/0004-hls-360-720.md) | Раздача HLS 360p + 720p, hls.js | принято |
| [0005](adr/0005-self-signed-tls.md) | Всегда TLS (self-signed), без HSTS | принято |
| [0006](adr/0006-server-side-sessions.md) | Серверные сессии в cookie вместо JWT, CSRF через Origin + заголовок | принято |
| [0007](adr/0007-direct-upload-presigned-post.md) | Загрузка напрямую в Garage по presigned POST | принято |
| [0008](adr/0008-media-delivery-auth-request.md) | Раздача медиа: nginx `auth_request` + presigned GET | принято |
| [0009](adr/0009-object-storage-minio.md) | MinIO как S3-хранилище | заменён 0012 |
| [0010](adr/0010-search-pg-trgm.md) | Поиск по названию через `pg_trgm` | принято |
| [0011](adr/0011-centralized-policies-404.md) | Права централизованно в `policies.py`, невидимое → 404 | принято |
| [0012](adr/0012-object-storage-garage.md) | Garage как S3-хранилище (вместо MinIO), приватные бакеты, отдельные ключи api и worker | принято |
