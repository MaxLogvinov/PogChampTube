# База данных

PostgreSQL 16. Схема меняется только миграциями Alembic (скилл `db-migration`). Расширения: `citext` (регистронезависимый email), `pg_trgm` (поиск).

Общие правила:
- PK — `uuid` (генерирует приложение, `uuid4`). Исключение: связующие таблицы с составным PK.
- Время — `timestamptz`, `created_at DEFAULT now()`.
- Перечисления — PostgreSQL `ENUM` (через `sqlalchemy.Enum(..., name=...)`). Значение добавляется миграцией.
- Денормализованные счётчики — `integer NOT NULL DEFAULT 0 CHECK (x >= 0)`. Меняются только выражением `x = x ± 1` в той же транзакции, что и действие (инвариант 8).
- Байты не хранятся в БД, только ключи объектов Garage.
- Имена ограничений задаются naming convention в `MetaData` (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`), чтобы автогенерация Alembic была детерминированной.

## ERD

```mermaid
erDiagram
    users ||--|| channels : "1:1 (общий id)"
    users ||--o{ sessions : has
    channels ||--o{ videos : uploads
    videos ||--o{ video_access : "allowlist"
    users ||--o{ video_access : "allowed"
    users ||--o{ video_reactions : reacts
    videos ||--o{ video_reactions : ""
    videos ||--o{ comments : ""
    users ||--o{ comments : writes
    comments ||--o{ comments : "replies (1 уровень)"
    users ||--o{ subscriptions : subscribes
    channels ||--o{ subscriptions : ""
    channels ||--o{ playlists : owns
    playlists ||--o{ playlist_items : ""
    videos ||--o{ playlist_items : ""
    videos ||--o{ reports : ""
    users ||--o{ reports : files
    users ||--o{ moderation_actions : performs
    videos ||--o{ video_views : ""
    users ||--o{ watch_history : watched
    videos ||--o{ watch_history : ""
    users ||--o{ image_uploads : ""

    users {
        uuid id PK
        citext email UK
        text password_hash
        user_role role
        bool is_banned
        int failed_login_count
        timestamptz login_locked_until
    }
    channels {
        uuid id PK "= users.id"
        text handle UK
        text title
        text description
        text avatar_key
        text banner_key
        int subscribers_count
    }
    sessions {
        uuid id PK
        uuid user_id FK
        bytea token_hash UK
        timestamptz expires_at
        timestamptz last_seen_at
    }
    videos {
        uuid id PK
        uuid channel_id FK
        text title
        video_status status
        video_visibility visibility
        moderation_state moderation_state
        text raw_key
        text hls_prefix
        text thumbnail_key
        int views_count
        int likes_count
        int dislikes_count
        int comments_count
        timestamptz published_at
    }
    video_access {
        uuid video_id PK
        uuid user_id PK
    }
    video_reactions {
        uuid user_id PK
        uuid video_id PK
        smallint value
    }
    comments {
        uuid id PK
        uuid video_id FK
        uuid user_id FK
        uuid parent_id FK
        text body
        timestamptz deleted_at
    }
    subscriptions {
        uuid subscriber_id PK
        uuid channel_id PK
    }
    playlists {
        uuid id PK
        uuid channel_id FK
        text title
        playlist_visibility visibility
    }
    playlist_items {
        uuid playlist_id PK
        uuid video_id PK
        int position
    }
    reports {
        uuid id PK
        uuid video_id FK
        uuid reporter_id FK
        report_reason reason
        report_status status
    }
    moderation_actions {
        uuid id PK
        uuid actor_id FK
        moderation_action action
        text target_type
        uuid target_id
    }
    jobs {
        uuid id PK
        job_type type
        jsonb payload
        job_status status
        int attempts
        timestamptz run_after
        timestamptz locked_until
    }
    video_views {
        uuid video_id PK
        bytea viewer_key PK
        date day PK
    }
    watch_history {
        uuid user_id PK
        uuid video_id PK
        timestamptz watched_at
    }
    image_uploads {
        uuid id PK
        uuid user_id FK
        image_purpose purpose
        uuid video_id FK
        text raw_key
        image_upload_status status
    }
```

## Таблицы

### users
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| email | citext | NOT NULL, UNIQUE, `CHECK (length(email) <= 254)` |
| password_hash | text | NOT NULL (Argon2id, PHC-строка) |
| role | `user_role` (`user`, `moderator`, `admin`) | NOT NULL DEFAULT `user` |
| is_banned | boolean | NOT NULL DEFAULT false |
| failed_login_count | integer | NOT NULL DEFAULT 0 — неудачные входы **подряд**, успешный вход сбрасывает в 0 |
| login_locked_until | timestamptz | NULL — при 10-й неудаче подряд ставится `now() + 15 min`. Первая попытка после истечения блокировки начинает счёт заново с 1 |
| created_at, updated_at | timestamptz | NOT NULL |

Публичного имени у `users` нет: публичная идентичность пользователя — его канал (`@handle`, `title`). Это убирает дублирование `username`/`handle`, которое было в плане (отклонение от плана, вынесено на ревью этапа 1).

### channels
Создаётся в той же транзакции, что и пользователь. **PK совпадает с `users.id`** (общий ключ 1:1), поэтому «нельзя подписаться на себя» выражается простым `CHECK`.

| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK, FK → users.id ON DELETE CASCADE |
| handle | text | NOT NULL, UNIQUE, `CHECK (handle ~ '^[a-z0-9_]{3,30}$')`. Сервис приводит к нижнему регистру до записи. Не `citext`: на нём `~` регистронезависим и CHECK пропустил бы `ABC` |
| title | text | NOT NULL, 1–50 |
| description | text | NOT NULL DEFAULT '', ≤ 1000 |
| avatar_key, banner_key | text | NULL — ключ в `media` (`i/{uuid}.webp`) |
| subscribers_count | integer | NOT NULL DEFAULT 0, ≥ 0 |
| created_at | timestamptz | NOT NULL |

### sessions
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK → users.id ON DELETE CASCADE, индекс |
| token_hash | bytea | NOT NULL, UNIQUE (`sha256(token)`, 32 байта) |
| created_at, expires_at, last_seen_at | timestamptz | NOT NULL |
| ip | inet | NULL |
| user_agent | text | NULL, обрезается до 512 |

Просроченные сессии удаляет суточная уборка worker (см. [Уборка](#уборка)).

### videos
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| channel_id | uuid | FK → channels.id ON DELETE CASCADE |
| title | text | NOT NULL, 1–100 |
| description | text | NOT NULL DEFAULT '', ≤ 5000 |
| visibility | `video_visibility` (`public`, `unlisted`, `private`) | NOT NULL DEFAULT `public` |
| status | `video_status` (`uploading`, `queued`, `processing`, `ready`, `failed`) | NOT NULL DEFAULT `uploading` |
| failure_reason | text | NULL — человекочитаемая причина (без stderr ffmpeg) |
| moderation_state | `moderation_state` (`ok`, `hidden`) | NOT NULL DEFAULT `ok` |
| raw_key | text | NULL после обработки (исходник удаляется) |
| hls_prefix | text | NULL до `ready` (`v/{id}/`) |
| thumbnail_key | text | NULL до `ready`. Автоматическое `v/{id}/thumb.jpg` или своё `v/{id}/thumb_{uuid}.webp`. Всегда под префиксом видео, чтобы превью подчинялось правам видео ([ADR-0008](adr/0008-media-delivery-auth-request.md)) |
| duration_s, width, height | integer | NULL до `ready` |
| views_count, likes_count, dislikes_count, comments_count | integer | NOT NULL DEFAULT 0, ≥ 0 |
| published_at | timestamptz | NULL до первого `ready` |
| created_at, updated_at | timestamptz | NOT NULL |

`CHECK (status <> 'ready' OR (hls_prefix IS NOT NULL AND published_at IS NOT NULL))`.

Индексы:
- `ix_videos_feed` — `(published_at DESC, id DESC) WHERE status='ready' AND visibility='public' AND moderation_state='ok'` (частичный: главная лента и рекомендации).
- `ix_videos_channel` — `(channel_id, created_at DESC, id DESC)` («Мои видео» — там есть видео с `published_at IS NULL`). Вкладка канала фильтрует `ready` и сортирует по `published_at`, при наших объёмах этого индекса хватает.
- `ix_videos_title_trgm` — `GIN (lower(title) gin_trgm_ops)` (поиск).

Переходы статуса (state machine, enforced в сервисе условными `UPDATE … WHERE status = :from`):

```mermaid
stateDiagram-v2
    [*] --> uploading: POST /videos
    uploading --> queued: POST /complete (HEAD ок) + INSERT job
    queued --> processing: worker claim
    processing --> ready: HLS + thumb загружены
    processing --> queued: временная ошибка, attempts < max
    processing --> failed: ошибка контента или attempts = max
    queued --> failed: задача исчерпала попытки (уборка)
    ready --> [*]
    failed --> [*]
```

- Захват задачи и `UPDATE videos SET status='processing' WHERE id=:id AND status IN ('queued','processing')` выполняются **в одной транзакции**. `processing` в условии нужен для повторного захвата зависшей задачи.
- Финальный переход — `UPDATE videos SET status='ready', … WHERE id=:id AND status='processing'`. Если обновлено 0 строк (видео удалили во время обработки), worker сам удаляет загруженный префикс `v/{id}/`, чтобы не оставлять сирот в хранилище.

### video_access
Allowlist приватного видео. PK `(video_id, user_id)`, оба FK ON DELETE CASCADE. Записи имеют смысл только при `visibility='private'`. При смене видимости они не удаляются, чтобы список сохранился при возврате в private.

### video_reactions
PK `(user_id, video_id)`, `value smallint CHECK (value IN (-1, 1))`, `created_at`.

Поставить реакцию одним выражением (старое значение `RETURNING` не возвращает, но при `value ∈ {−1, 1}` оно выводится):
```sql
INSERT INTO video_reactions (user_id, video_id, value) VALUES (:u, :v, :val)
ON CONFLICT (user_id, video_id) DO UPDATE SET value = EXCLUDED.value
  WHERE video_reactions.value <> EXCLUDED.value
RETURNING (xmax = 0) AS inserted;
```
Нет строки — реакция уже такая, счётчики не трогаем. `inserted = true` — `+1` к счётчику новой реакции. `inserted = false` — переключение: `+1` новой, `−1` противоположной. Всё в той же транзакции. Снять реакцию — `DELETE … RETURNING value`, затем `−1` к соответствующему счётчику.

### comments
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| video_id | uuid | FK → videos.id ON DELETE CASCADE |
| user_id | uuid | FK → users.id ON DELETE CASCADE |
| parent_id | uuid | NULL, FK → comments.id ON DELETE CASCADE. Только корневой комментарий того же видео (проверяется в сервисе) |
| body | text | NOT NULL, 1–2000 |
| created_at | timestamptz | NOT NULL |
| deleted_at | timestamptz | NULL — мягкое удаление. Если у комментария есть живые ответы, показывается «Комментарий удалён» |

Индексы: `(video_id, created_at DESC, id DESC) WHERE parent_id IS NULL`, `(parent_id, created_at, id)`.

`videos.comments_count` считает **все живые** комментарии, корневые и ответы (как на YouTube): `+1` при создании, `−1` при мягком удалении. На удалённый комментарий ответить нельзя.

### subscriptions
PK `(subscriber_id, channel_id)`, FK → users / channels ON DELETE CASCADE, `CHECK (subscriber_id <> channel_id)`, индекс `(channel_id)`. Подписка — `INSERT … ON CONFLICT DO NOTHING RETURNING`, и `subscribers_count + 1` только если строка вставлена.

### playlists / playlist_items
- `playlists`: id PK, `channel_id` FK CASCADE, `title` 1–150, `description` ≤ 1000, `visibility` (`public`, `unlisted`, `private`), `created_at`, `updated_at`.
- `playlist_items`: PK `(playlist_id, video_id)` (видео в плейлисте один раз), `position integer NOT NULL`, `added_at`. Индекс `(playlist_id, position)`. Порядок: `position, added_at`. Видео, невидимые текущему зрителю, отфильтровываются при выдаче предикатом `playlist_items_clause(viewer, владелец плейлиста)`: это `viewable_videos_clause` плюс правило «unlisted — только видео владельца плейлиста», проверяемое при каждом чтении ([ADR-0011](adr/0011-centralized-policies-404.md)). Карточки плейлистов считаются двумя агрегатными запросами на любое число плейлистов. `PUT /playlists/{id}/order` принимает ровно текущий набор видео (≤ 500) и выполняется одним `UPDATE … FROM (VALUES …)`.

### reports
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| video_id | uuid | FK → videos.id ON DELETE CASCADE |
| reporter_id | uuid | FK → users.id ON DELETE CASCADE |
| reason | `report_reason` (`spam`, `violence`, `sexual`, `hate`, `copyright`, `other`) | NOT NULL |
| details | text | NOT NULL DEFAULT '', ≤ 1000 |
| status | `report_status` (`open`, `resolved`, `rejected`) | NOT NULL DEFAULT `open` |
| resolved_by | uuid | NULL, FK → users.id ON DELETE SET NULL |
| resolved_at | timestamptz | NULL |
| created_at | timestamptz | NOT NULL |

`UNIQUE (video_id, reporter_id) WHERE status = 'open'` (частичный уникальный индекс): одна открытая жалоба от пользователя на видео. Сервис вставляет с `ON CONFLICT (video_id, reporter_id) WHERE status = 'open' DO NOTHING RETURNING id`, и отсутствие строки означает 409. Индекс очереди: `(status, created_at)`.

### moderation_actions (аудит-лог: только добавление)
id PK, `actor_id` FK → users ON DELETE SET NULL, `action` (`hide_video`, `restore_video`, `ban_user`, `unban_user`, `change_role`, `resolve_report`, `reject_report`, `delete_comment`, `view_video`), `target_type` (`video`, `user`, `comment`, `report`), `target_id uuid`, `reason text ≤ 1000`, `details jsonb` (например, `{"from": "user", "to": "moderator"}`), `created_at`. Индекс `(created_at DESC, id DESC)` под keyset-пагинацию журнала. Записывается в той же транзакции, что и само действие. У роли `pct_api` отозваны `UPDATE`, `DELETE`, `TRUNCATE` на таблицу (миграция 0005): даже через SQL-инъекцию API не может переписать журнал. `ON DELETE SET NULL` при этом работает, потому что ссылочные действия выполняются от владельца таблицы.

Персонал видит private-видео только при открытой жалобе на него: это условие входит в `viewable_videos_clause` для mod/admin и в `can_view_video`; их совпадение проверяет тест VIS-11 на полной матрице. Каждое открытие private- или hidden-видео персоналом пишет `view_video`.

### jobs
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| type | `job_type` (`transcode_video`, `process_image`, `delete_media`) | NOT NULL |
| payload | jsonb | NOT NULL (например, `{"video_id": "…"}`) |
| status | `job_status` (`queued`, `running`, `done`, `failed`) | NOT NULL DEFAULT `queued` |
| attempts / max_attempts | integer | NOT NULL DEFAULT 0 / 3 |
| run_after | timestamptz | NOT NULL DEFAULT now() |
| locked_until | timestamptz | NULL |
| last_error | text | NULL, обрезается до 2000 |
| created_at, updated_at | timestamptz | NOT NULL |

Индекс захвата: `(run_after) WHERE status IN ('queued', 'running')`. Захват берёт только задачи с `attempts < max_attempts`. Лимиты на пользователя: не больше 10 черновиков `uploading` за 24 ч и не больше 3 видео `queued`/`processing` одновременно — один аккаунт не может занять worker. Проверки лимитов сериализуются блокировкой строки канала (`SELECT … FOR UPDATE`). Зависшую задачу, которая исчерпала попытки (например, файл, на котором worker падает по OOM), уборка переводит в `failed` вместе с видео. Иначе такая «ядовитая» задача крутилась бы вечно.

### video_views
PK `(video_id, viewer_key, day)`, `video_id` FK CASCADE. `viewer_key bytea` = `HMAC-SHA256(secret, "u:" ‖ user_id)` для вошедшего или `HMAC-SHA256(secret, "a:" ‖ ip ‖ day)` для анонима (IP в открытом виде не хранится). User-Agent в ключ не входит: его контролирует клиент, и смена UA накручивала бы просмотры. Ключ `VIEW_KEY_SECRET` обязателен (≥ 32 символов), без него просмотр не засчитывается. `INSERT … ON CONFLICT DO NOTHING`, и `views_count + 1` только если строка вставлена: один просмотр на зрителя в сутки. Строки старше 30 дней удаляет уборка.

### watch_history
«История»: когда вошедший пользователь последний раз начал смотреть видео. PK `(user_id, video_id)` — одна строка на пару, повторный просмотр переносит её наверх (`INSERT … ON CONFLICT DO UPDATE SET watched_at = now()`, в той же транзакции, что и счётчик просмотров). Оба FK — `ON DELETE CASCADE`. Индекс `(user_id, watched_at DESC)` под ленту истории с keyset-пагинацией, индекс по `video_id` под каскад. Выдача идёт через `viewable_videos_clause`: видео, ставшее приватным или скрытым, из истории пропадает, а не раскрывает название. Анонимные просмотры историю не пишут. Удаление записи и очистка истории не трогают `views_count`.

### Shorts (без отдельной таблицы)
Shorts — не флаг, а свойство обработанного файла: `height > width` и `duration_s ≤ 180`. Python-форма — `videos.models.is_short`, SQL-форма — `shorts_clause()`; их совпадение проверяет тест. Размеры берутся с учётом поворота из метаданных (`displaymatrix`): ролик с телефона, записанный как 1920×1080 с поворотом 90°, хранится как 1080×1920. У шортсов обложка вертикальная, 720×1280.

### image_uploads
Нужна, чтобы `complete` картинки принимал только ключ, который сервер выдал этому пользователю для этой цели.
id PK, `user_id` FK CASCADE, `purpose` (`avatar`, `banner`, `thumbnail`), `video_id uuid NULL` FK → videos.id ON DELETE CASCADE, `raw_key text NOT NULL` (`img-<uuid hex>` в бакете `raw`), `status` (`pending`, `processing`, `done`, `failed`), `failure_reason text NULL`, `created_at`.
`CHECK ((purpose = 'thumbnail') = (video_id IS NOT NULL))`. При выдаче политики на превью сервис проверяет `can_edit_video(user, video)`.

## Роли и права в Postgres
Права на уровне БД ограничивают ущерб, если через уязвимость ffmpeg кто-то выполнит код в worker (решение ревью этапа 1).

| Роль | Кто использует | Права |
|---|---|---|
| `postgres` | только образ Postgres и `infra/postgres/init-roles.sh` при первом старте | суперпользователь для bootstrap. Приложение его не использует |
| `pct_owner` | `migrate` (Alembic), владелец БД, схемы `public` и всех объектов | DDL. **Не** суперпользователь: `citext` и `pg_trgm` — trusted-расширения, владелец БД ставит их сам |
| `pct_api` | api, seed | `SELECT, INSERT, UPDATE, DELETE` на все таблицы. Без DDL |
| `pct_worker` | worker | `SELECT, UPDATE` на `jobs`, `DELETE` на `jobs`; `SELECT` + `UPDATE (status, failure_reason, hls_prefix, thumbnail_key, raw_key, duration_s, width, height, published_at, updated_at)` на `videos`; `SELECT, UPDATE (status, failure_reason)` на `image_uploads`; `SELECT` + `UPDATE (avatar_key, banner_key)` на `channels`; `DELETE` на `sessions`, `SELECT (day), DELETE` на `video_views` (уборка). Массовые `DELETE` уборки идут с `synchronize_session=False`: иначе ORM делает предварительный `SELECT` ключей, на который у роли нет прав. Ничего больше: не видит `users.password_hash`, не создаёт сессии, не меняет роли |

Роли создаёт init-скрипт Postgres при первом старте (пароли из `.env`). Там же создаётся база `pogchamptube_test` с теми же владельцем и правами: тесты (`docker compose --profile test run --rm tests`) мигрируют и чистят только её, а `conftest.py` отказывается работать с базой без суффикса `_test`. `GRANT` для каждой таблицы пишется **в той же миграции**, что её создаёт (скилл `db-migration`). Тест проверяет, что worker получает permission denied на `INSERT INTO sessions` и `UPDATE users`.

## Уборка
Таймер в цикле worker (раз в сутки и при старте), без отдельного типа задачи. Он удаляет просроченные сессии, задачи `done` и `failed` старше 7 дней и (с этапа 5) `video_views` старше 30 дней. Отдельно, на каждом цикле опроса, worker переводит в `failed` зависшие задачи, исчерпавшие попытки («ядовитые»), вместе с их видео.

**Аренда задачи (lease).** Захват ставит `locked_until = now() + 2 мин`. Пока обработчик жив, фоновая задача продлевает аренду каждые 30 с. Если worker упал, задача освобождается через ≤ 2 мин. Живую задачу перехватить нельзя, сколько бы ни шло транскодирование. Итог (`done`/`failed`/повтор) записывается только с условием `attempts = <номер своей попытки> AND status = 'running'`: устаревший запуск не перетрёт новый. По SIGTERM обработчик отменяется (ffmpeg убивается), задача возвращается в очередь без расхода попытки.

## Удаление данных
- Удаление видео владельцем: `DELETE FROM videos` (каскадом уходят реакции, комментарии, allowlist, элементы плейлистов, просмотры, жалобы) + в той же транзакции задача `delete_media` с префиксом `v/{id}/` и `raw_key`.
- Удаление пользователя в объём задания не входит. Бан — `is_banned = true` + удаление всех сессий.
