# API

Полное описание с схемами запросов и ответов — Swagger на стенде: `https://<host>/docs/`, схема OpenAPI — `https://<host>/openapi.json`. Здесь — соглашения и карта эндпоинтов.

## Соглашения

- **Префикс** `/api/v1`. JSON в UTF-8, время — UTC в ISO 8601, идентификаторы — UUID.
- **Аутентификация** — сессионная cookie (httpOnly, Secure, SameSite=Lax), выдаётся при регистрации и входе. Токенов в заголовках нет ([ADR-0006](adr/0006-server-side-sessions.md)).
- **CSRF**: каждый изменяющий запрос (`POST`, `PUT`, `PATCH`, `DELETE`) должен прийти с `Origin`, равным адресу стенда, и заголовком `X-Requested-With: XMLHttpRequest`. Иначе — 403 `csrf_failed`. GET-запросы ничего не меняют.
- **Ошибки** в одном формате:
  ```json
  {"error": {"code": "video_not_found", "message": "Not found", "details": [...]}}
  ```
  `details` — только у 422 (что не прошло валидацию). Стектрейсы, SQL и вывод ffmpeg наружу не уходят.
- **Коды ответа**:
  - `401` — нужен вход;
  - `403` — объект вам виден, но действие запрещено (например, модератор меняет роль) или не прошла CSRF-проверка;
  - `404` — объекта нет **или он вам не виден** (чужое приватное, скрытое модерацией, необработанное видео). Факт существования не раскрывается ([ADR-0011](adr/0011-centralized-policies-404.md));
  - `409` — конфликт состояния (повторная жалоба, занятый handle, видео не в том статусе);
  - `422` — невалидный запрос, в том числе неизвестные поля (защита от mass assignment);
  - `429` — превышен лимит частоты (nginx).
- **Пагинация** курсорная: `?cursor=<next_cursor из прошлого ответа>&limit=<1…50>`, ответ `{"items": [...], "next_cursor": "..." | null}`.
- **Медиа** через API не проходят. Загрузка — presigned POST прямо в хранилище (`/upload/raw/`), раздача — `/media/...` через nginx после проверки прав ([ADR-0007](adr/0007-direct-upload-presigned-post.md), [ADR-0008](adr/0008-media-delivery-auth-request.md)).

## Загрузка видео: последовательность

1. `POST /api/v1/videos` с `{title, description?, visibility?}` → видео в статусе `uploading` и билет загрузки `{url, fields, max_bytes, expires_in_s}`.
2. Браузер шлёт `multipart/form-data` на `url`: сначала все `fields`, затем `Content-Type` (`video/...`) и сам файл. Ключ объекта выдал сервер, подменить его нельзя.
3. `POST /api/v1/videos/{id}/complete` → статус `queued`, задача в очереди.
4. Worker: `processing` → `ready` (или `failed` с причиной). Клиент опрашивает `GET /api/v1/videos/{id}`; когда видео готово, в ответе есть `hls_url` и `thumbnail_url`.
5. Плеер начал воспроизведение → `POST /api/v1/videos/{id}/view` (просмотр считается один раз в сутки на зрителя).

## Эндпоинты

**Аутентификация** — `auth`

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/auth/register` | Регистрация: аккаунт + канал, сразу вход |
| POST | `/auth/login` | Вход по email и паролю |
| POST | `/auth/logout` | Выход (удаляет текущую сессию) |
| GET | `/auth/me` | Текущий пользователь (401 для анонима) |

**Видео** — `videos`

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/videos` | Создать видео и получить билет загрузки |
| POST | `/videos/{id}/complete` | Завершить загрузку, поставить в очередь обработки |
| GET | `/videos/{id}` | Метаданные (404, если видео вам не видно) |
| PATCH | `/videos/{id}` | Изменить название, описание, доступ (владелец) |
| DELETE | `/videos/{id}` | Удалить видео и его медиа (владелец) |
| POST | `/videos/{id}/view` | Засчитать просмотр |
| GET | `/videos/{id}/access` | Кому открыто приватное видео (владелец) |
| PUT / DELETE | `/videos/{id}/access/{handle}` | Открыть / закрыть доступ каналу (владелец) |

**Лента, поиск, студия** — `feed`

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/feed` | Главная: новые публичные видео |
| GET | `/search?q=` | Поиск по названию |
| GET | `/videos/{id}/recommendations` | Видео рядом с плеером |
| GET | `/me/videos` | «Мои видео»: все свои видео во всех статусах |

**Реакции, комментарии** — `reactions`, `comments`

| Метод | Путь | Что делает |
|---|---|---|
| PUT / DELETE | `/videos/{id}/reaction` | Лайк или дизлайк / снять оценку |
| GET / POST | `/videos/{id}/comments` | Комментарии верхнего уровня / написать комментарий или ответ |
| GET | `/comments/{id}/replies` | Ответы на комментарий |
| DELETE | `/comments/{id}` | Удалить (автор, владелец видео или модератор) |

**Каналы и подписки** — `channels`

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/channels/{handle}` | Шапка канала |
| GET | `/channels/{handle}/videos`, `/playlists` | Вкладки канала |
| PUT / DELETE | `/channels/{handle}/subscription` | Подписаться / отписаться |
| GET | `/me/subscriptions` | Мои подписки |
| PATCH | `/me/channel` | Название и описание своего канала (handle не меняется) |

**Плейлисты** — `playlists`

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/playlists` | Создать |
| GET | `/me/playlists` | Мои плейлисты (с отметкой, есть ли в них видео) |
| GET / PATCH / DELETE | `/playlists/{id}` | Плейлист (только видимые вам видео) / изменить / удалить |
| PUT / DELETE | `/playlists/{id}/videos/{video_id}` | Добавить / убрать видео |
| PUT | `/playlists/{id}/order` | Новый порядок видео |

**Картинки** (аватар, баннер, своя обложка) — `images`

| Метод | Путь | Что делает |
|---|---|---|
| POST | `/images` | Билет загрузки картинки |
| POST | `/images/{id}/complete` | Завершить загрузку, поставить в обработку (перекодирование в WebP) |
| GET | `/images/{id}` | Статус обработки |

**Модерация и администрирование** — `moderation`

| Метод | Путь | Кому | Что делает |
|---|---|---|---|
| POST | `/videos/{id}/reports` | все вошедшие | Пожаловаться на видео |
| GET | `/moderation/queue` | mod, admin | Очередь жалоб, сгруппированная по видео |
| GET | `/moderation/hidden` | mod, admin | Скрытые видео |
| POST | `/moderation/videos/{id}/hide`, `/restore`, `/reject-reports` | mod, admin | Скрыть / восстановить / отклонить жалобы |
| GET | `/moderation/users/{handle}` | mod, admin | Аккаунт глазами модератора (роль, бан; без email) |
| POST | `/moderation/users/{handle}/ban`, `/unban` | mod, admin | Бан (завершает все сессии) / разбан |
| PUT | `/admin/users/{handle}/role` | admin | Назначить или снять роль модератора |
| GET | `/admin/audit` | admin | Журнал действий модерации |

**Служебные**: `GET /healthz` (процесс жив). `/readyz` (доступны БД и хранилище) и `/internal/media-auth` (проверка прав для nginx) снаружи недоступны.
