# PogChampTube

Видеохостинг в стиле YouTube — тестовое задание. Код написан ИИ (Claude Code) под архитектурным контролем и ревью инженера: как была устроена работа, описано в [docs/ai-workflow.md](docs/ai-workflow.md).

Стек: FastAPI · PostgreSQL · Garage (S3) · ffmpeg/HLS · React + Vite · nginx · Docker Compose.

## Что умеет

- **Аккаунты и каналы**: регистрация, вход, у каждого аккаунта свой канал `/@handle` с аватаром, баннером, вкладками «Видео» и «Плейлисты».
- **Загрузка**: файл до 2 ГБ уходит из браузера прямо в хранилище с прогрессом; статусы «загрузка → в очереди → обработка → готово» обновляются без перезагрузки.
- **Обработка**: worker проверяет файл (ffprobe), перекодирует в HLS 360p и 720p, делает обложку. Битый или подозрительный файл получает понятную ошибку, а не зависает.
- **Просмотр**: плеер hls.js с выбором качества, рекомендации рядом, счётчик просмотров (один на зрителя в сутки).
- **Доступ**: открытый, по ссылке, ограниченный — со списком каналов, которым видео открыто. Чужое приватное видео и все его файлы отдают 404.
- **Социальное**: лайки и дизлайки, комментарии с ответами, подписки, плейлисты, поиск по названию, лента, история просмотров.
- **Shorts**: вертикальные ролики до 3 минут определяются автоматически — полка на главной и вертикальная лента `/shorts`.
- **Модерация**: жалобы, очередь для модераторов, скрытие видео, баны; роли назначает только admin; все действия — в журнале.
- **UI**: шапка, сайдбар и карточки как у YouTube, адаптив от 360 px до 2560 px, светлая и тёмная тема.

## Быстрый старт

Чистая Ubuntu 24.04 / 22.04, минимум 2 vCPU и 4 ГБ RAM, открытые порты 80 и 443:

```bash
git clone <repo> pogchamptube && cd pogchamptube
./deploy.sh                       # или: ./deploy.sh --host <публичный IP или имя>
```

Скрипт:
1. ставит Docker из официального apt-репозитория, если его нет;
2. генерирует секреты в `.env` (права 600) и self-signed сертификат;
3. собирает и запускает стек, применяет миграции, создаёт первого admin;
4. загружает демо-данные (несколько минут: ролики проходят настоящую обработку);
5. печатает адрес, логин admin и демо-учётки — **пароли показываются один раз**, потом они только в `.env`.

Повторный запуск безопасен: секреты, сертификат и данные сохраняются. Без демо-данных: `./deploy.sh --no-seed`.

Сертификат self-signed: браузер один раз покажет предупреждение ([ADR-0005](docs/adr/0005-self-signed-tls.md)).

Локально на Windows/macOS с Docker Desktop: `./deploy.sh --skip-os-check --host 127.0.0.1`.

### Учётные записи

| Кто | Логин | Пароль (в `.env`) |
|---|---|---|
| Администратор | `admin@pogchamptube.local` | `ADMIN_PASSWORD` |
| Демо-пользователи: anna, boris, vera, gleb, dina | `<имя>@demo.pogchamptube.local` | `DEMO_PASSWORD` |
| Демо-модератор | `moderator@demo.pogchamptube.local` | `DEMO_MODERATOR_PASSWORD` |

В демо-данных 21 ролик и 8 Shorts с лайками, комментариями, подписками и плейлистами; приватное видео boris открыто только vera; в очереди модерации две жалобы, одно спам-видео уже скрыто.

## Проверки

```bash
docker compose --profile test run --rm --build tests   # тесты бэкенда на реальных Postgres и Garage
infra/scripts/smoke.sh https://<host>                  # smoke инфраструктуры через nginx
infra/scripts/e2e.sh                                   # Playwright: регистрация → загрузка → просмотр → лайк и комментарий; приватное видео
# фронтенд (зависимости ставятся в Linux-контейнере)
docker run --rm -v "$PWD/frontend:/app" -w /app node:24.22.2-alpine sh -c "npm ci && npm run lint && npm run typecheck && npm test"
```

e2e создаёт на стенде свои аккаунты — запускайте его на тестовом стенде; против не-локального адреса скрипт откажется без `E2E_ALLOW_REMOTE=1`. На Docker Desktop для e2e нужна host-сеть (Settings → Resources → Network). CI — [.github/workflows/ci.yml](.github/workflows/ci.yml): тот же `deploy.sh`, затем линтеры, тесты, seed, e2e и аудит зависимостей.

## Архитектура кратко

```
браузер ──HTTPS──► nginx ─┬─► /            статика React
                          ├─► /api/v1      FastAPI (api) ──► PostgreSQL (данные + очередь jobs)
                          ├─► /upload/raw  Garage S3 (presigned POST: файл идёт мимо API)
                          └─► /media       Garage S3 — только после auth_request в API
                                                     ▲
                       worker (ffmpeg → HLS 360p/720p, обложки, картинки) ──┘
```

- Модульный монолит: один код бэкенда, два процесса — api и worker ([ADR-0001](docs/adr/0001-modular-monolith.md)).
- Очередь задач — таблица в PostgreSQL с `SELECT … FOR UPDATE SKIP LOCKED` ([ADR-0003](docs/adr/0003-postgres-job-queue.md)).
- Права — только в `backend/app/core/policies.py`, а невидимый объект всегда 404 ([ADR-0011](docs/adr/0011-centralized-policies-404.md)).

Подробно: [docs/architecture.md](docs/architecture.md), схема БД — [docs/database.md](docs/database.md), API — [docs/api.md](docs/api.md) и Swagger на `https://<host>/docs/`.

## Безопасность

Модель угроз — [docs/security/threat-model.md](docs/security/threat-model.md). Главное:

- пароли — Argon2id; сессии — httpOnly + Secure + SameSite cookie, в БД только хэш токена; CSRF — проверка Origin и заголовка;
- байты видео не проходят через API; ключи объектов генерирует сервер; бакеты приватные, медиа отдаются по 60-секундным подписям после проверки прав;
- ffmpeg запускается без shell, с белыми списками протоколов, форматов и кодеков, таймаутом и пустым окружением;
- разные роли БД и ключи хранилища у api и worker; журнал модерации для API — только на добавление;
- строгая CSP без inline-скриптов; контейнеры приложения без root, read-only, без capabilities (postgres — с минимальным набором capabilities для своего entrypoint).

## Сдача

Архив и финальная проверка на чистой ВМ — [docs/delivery.md](docs/delivery.md). Логи сессий с ИИ — [ai-sessions/](ai-sessions/).

## Эксплуатация

Логи, бэкап и восстановление, обновление, частые проблемы — [docs/operations.md](docs/operations.md).

## Структура репозитория

```
backend/app/core/        конфиг, БД, безопасность, политики доступа
backend/app/modules/     auth, videos, comments, channels, playlists, moderation, …
backend/app/worker/      очередь задач и обработка видео (обёртка ffmpeg)
backend/migrations/      Alembic
backend/scripts/         storage_init, create_admin, seed
backend/tests/           pytest на реальных Postgres и Garage
frontend/src/            React: pages, components, api, hooks
e2e/                     Playwright
infra/                   nginx, Garage, Postgres init, скрипты
docs/                    план, ADR, архитектура, БД, API, безопасность, эксплуатация, backlog
```

## Что сознательно не сделано

Проект тестовый, поэтому всё желательное, но не обязательное записано в [docs/backlog.md](docs/backlog.md) с источником: подтверждение email, Let's Encrypt, бэкап по расписанию, уведомления, история просмотров и др.
