# База данных

PostgreSQL 16. Схема меняется только миграциями Alembic (скилл `db-migration`). Расширения: `citext` (регистронезависимые email и handle), `pg_trgm` (поиск).

Общие правила:
- PK — `uuid` (генерирует приложение, `uuid4`). Исключение: связующие таблицы с составным PK.
- Время — `timestamptz`, `created_at DEFAULT now()`.
- Перечисления — PostgreSQL `ENUM` (через `sqlalchemy.Enum(..., name=...)`). Значение добавляется миграцией.
- Денормализованные счётчики — `integer NOT NULL DEFAULT 0 CHECK (x >= 0)`. Меняются только выражением `x = x ± 1` в той же транзакции, что и действие (инвариант 8).
- Байты не хранятся в БД, только ключи объектов MinIO.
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
        citext handle UK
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
    image_uploads {
        uuid id PK
        uuid user_id FK
        image_purpose purpose
        uuid target_id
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
| failed_login_count | integer | NOT NULL DEFAULT 0 |
| login_locked_until | timestamptz | NULL — временная блокировка после серии неудачных входов |
| created_at, updated_at | timestamptz | NOT NULL |

Публичного имени у `users` нет: публичная идентичность пользователя — его канал (`@handle`, `title`). Это убирает дублирование `username`/`handle` (см. вопрос к ревью).

### channels
Создаётся в той же транзакции, что и пользователь. **PK совпадает с `users.id`** (общий ключ 1:1), поэтому «нельзя подписаться на себя» выражается простым `CHECK`.

| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK, FK → users.id ON DELETE CASCADE |
| handle | citext | NOT NULL, UNIQUE, `CHECK (handle ~ '^[a-z0-9_]{3,30}$')` |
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

Просроченные сессии удаляются периодической задачей worker (`purge_sessions`, раз в сутки).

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
| thumbnail_key | text | NULL до `ready`. Автоматическое `v/{id}/thumb.jpg` или своё `i/{uuid}.webp` |
| duration_s, width, height | integer | NULL до `ready` |
| views_count, likes_count, dislikes_count, comments_count | integer | NOT NULL DEFAULT 0, ≥ 0 |
| published_at | timestamptz | NULL до первого `ready` |
| created_at, updated_at | timestamptz | NOT NULL |

`CHECK (status <> 'ready' OR (hls_prefix IS NOT NULL AND published_at IS NOT NULL))`.

Индексы:
- `ix_videos_feed` — `(published_at DESC, id DESC) WHERE status='ready' AND visibility='public' AND moderation_state='ok'` (частичный: главная лента и рекомендации).
- `ix_videos_channel` — `(channel_id, published_at DESC)` (вкладка канала, «Мои видео»).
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
    ready --> [*]
    failed --> [*]
```

### video_access
Allowlist приватного видео. PK `(video_id, user_id)`, оба FK ON DELETE CASCADE. Записи имеют смысл только при `visibility='private'`. При смене видимости они не удаляются, чтобы список сохранился при возврате в private.

### video_reactions
PK `(user_id, video_id)`, `value smallint CHECK (value IN (-1, 1))`, `created_at`. Поставить реакцию — `INSERT … ON CONFLICT (user_id, video_id) DO UPDATE` с возвратом старого значения, после чего `likes_count` и `dislikes_count` корректируются по разнице в той же транзакции. Снять реакцию — `DELETE … RETURNING value`.

### comments
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| video_id | uuid | FK → videos.id ON DELETE CASCADE |
| user_id | uuid | FK → users.id ON DELETE CASCADE |
| parent_id | uuid | NULL, FK → comments.id ON DELETE CASCADE. Только корневой комментарий того же видео (проверяется в сервисе) |
| body | text | NOT NULL, 1–2000 |
| created_at | timestamptz | NOT NULL |
| deleted_at | timestamptz | NULL — мягкое удаление. Если у комментария есть ответы, показывается «Комментарий удалён» |

Индексы: `(video_id, created_at DESC) WHERE parent_id IS NULL`, `(parent_id, created_at)`.

### subscriptions
PK `(subscriber_id, channel_id)`, FK → users / channels ON DELETE CASCADE, `CHECK (subscriber_id <> channel_id)`, индекс `(channel_id)`. Подписка — `INSERT … ON CONFLICT DO NOTHING RETURNING`, и `subscribers_count + 1` только если строка вставлена.

### playlists / playlist_items
- `playlists`: id PK, `channel_id` FK CASCADE, `title` 1–150, `description` ≤ 1000, `visibility` (`public`, `unlisted`, `private`), `created_at`, `updated_at`.
- `playlist_items`: PK `(playlist_id, video_id)` (видео в плейлисте один раз), `position integer NOT NULL`, `added_at`. Индекс `(playlist_id, position)`. Порядок: `position, added_at`. Видео, невидимые текущему зрителю, отфильтровываются при выдаче той же `visible_videos_clause`.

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

`UNIQUE (video_id, reporter_id) WHERE status = 'open'` (частичный уникальный индекс): одна открытая жалоба от пользователя на видео. Индекс очереди: `(status, created_at)`.

### moderation_actions (аудит-лог, только INSERT)
id PK, `actor_id` FK → users ON DELETE SET NULL, `action` (`hide_video`, `restore_video`, `ban_user`, `unban_user`, `change_role`, `resolve_report`, `reject_report`, `delete_comment`), `target_type` (`video`, `user`, `comment`, `report`), `target_id uuid`, `reason text ≤ 1000`, `details jsonb` (например, `{"from": "user", "to": "moderator"}`), `created_at`. Индекс `(created_at DESC)`. Записывается в той же транзакции, что и само действие.

### jobs
| Колонка | Тип | Ограничения |
|---|---|---|
| id | uuid | PK |
| type | `job_type` (`transcode_video`, `process_image`, `delete_media`, `purge_sessions`) | NOT NULL |
| payload | jsonb | NOT NULL (например, `{"video_id": "…"}`) |
| status | `job_status` (`queued`, `running`, `done`, `failed`) | NOT NULL DEFAULT `queued` |
| attempts / max_attempts | integer | NOT NULL DEFAULT 0 / 3 |
| run_after | timestamptz | NOT NULL DEFAULT now() |
| locked_until | timestamptz | NULL |
| last_error | text | NULL, обрезается до 2000 |
| created_at, updated_at | timestamptz | NOT NULL |

Индекс захвата: `(run_after) WHERE status IN ('queued', 'running')`. Выполненные задачи старше 7 дней удаляет `purge_sessions` (та же суточная уборка).

### video_views
PK `(video_id, viewer_key, day)`, `video_id` FK CASCADE. `viewer_key bytea` = `sha256(user_id)` для вошедшего или `sha256(ip ‖ user_agent ‖ day ‖ secret)` для анонима (IP в открытом виде не хранится). `INSERT … ON CONFLICT DO NOTHING`, и `views_count + 1` только если строка вставлена: один просмотр на зрителя в сутки. Строки старше 30 дней удаляет суточная уборка.

### image_uploads
Нужна, чтобы `complete` картинки принимал только ключ, который сервер выдал этому пользователю для этой цели.
id PK, `user_id` FK CASCADE, `purpose` (`avatar`, `banner`, `thumbnail`), `target_id uuid NULL` (video_id для `thumbnail`), `raw_key text NOT NULL`, `status` (`pending`, `processing`, `done`, `failed`), `created_at`.

## Удаление данных
- Удаление видео владельцем: `DELETE FROM videos` (каскадом уходят реакции, комментарии, allowlist, элементы плейлистов, просмотры, жалобы) + в той же транзакции задача `delete_media` с префиксом `v/{id}/` и `raw_key`.
- Удаление пользователя в объём задания не входит. Бан — `is_banned = true` + удаление всех сессий.
