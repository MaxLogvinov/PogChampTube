# Эксплуатация

Короткий справочник для того, кто держит стенд: логи, бэкап и восстановление, обновление, типичные проблемы. Все команды запускаются из корня репозитория на хосте стенда.

## Сервисы

| Сервис | Что делает | Постоянный |
|---|---|---|
| `nginx` | TLS, статика SPA, `/api` → api, `/media` → Garage после `auth_request`, `/upload/raw` → Garage | да, единственный с портами 80/443 |
| `api` | FastAPI | да |
| `worker` | очередь задач: транскодирование, картинки, уборка | да |
| `postgres` | данные и очередь `jobs` | да, том `pgdata` |
| `garage` | S3-хранилище: бакеты `raw` и `media` | да, том `garage` |
| `migrate`, `storage-init`, `bootstrap-admin` | миграции, бакеты и ключи, первый admin | одноразовые, при каждом `up` |
| `seed` | демо-данные (профиль `seed`, запускает `deploy.sh`) | одноразовый |

Тома: `pgdata` (БД), `garage` (файлы) — их бэкапить; `worker-scratch` — временные файлы транскодирования, бэкап не нужен.

`docker compose ps` — все постоянные сервисы должны быть `healthy`.

## Логи

```bash
docker compose logs -f --tail 100 api worker nginx   # вживую
docker compose logs --since 1h worker                # за последний час
```

- nginx пишет access-лог в stdout: адрес, метод, путь **без query string** (presigned-подписи и курсоры в лог не попадают), статус, время.
- api и worker пишут свои логи сами. Пароли, токены сессий и ключи хранилища в логи не выводятся; ошибки ffmpeg — только хвост stderr, пользователю показывается общий текст.
- Логи постоянных контейнеров ротируются: 5 файлов по 10 МБ на сервис (`docker-compose.yml`, `x-logging`).

Проверки: `https://<host>/healthz` — процесс api жив (доступно снаружи). Готовность (есть ли связь с БД и хранилищем) — только изнутри, снаружи `/readyz` не отдаётся:

```bash
docker compose exec api python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/readyz').read().decode())"
```

## Бэкап

Данные живут в двух местах: PostgreSQL (всё, кроме файлов) и Garage (исходники и HLS). Бэкапить нужно оба, **в один момент времени**.

Бэкап так же секретен, как `.env`: в дампе БД — email и хэши паролей, в снимке Garage — секреты S3-ключей `api` и `worker`. Права на файлы — только владельцу; за пределы хоста — только в зашифрованном виде. Файл `.env` тоже нужен: без него ключи хранилища и пароли ролей БД не совпадут с данными. Храните `.env` отдельно от бэкапа данных и так же надёжно, как пароли.

```bash
# Вне репозитория: дамп с данными не должен оказаться рядом с git.
umask 077
B=${BACKUP_DIR:-$HOME/pogchamptube-backups}; mkdir -p "$B" && chmod 700 "$B"
stamp=$(date -u +%Y%m%dT%H%M%SZ)

# 1. Остановить запись: api и worker. Сайт будет недоступен на время бэкапа.
docker compose stop api worker

# 2. PostgreSQL: логический дамп в custom-формате.
docker compose exec -T postgres sh -c 'pg_dump -U postgres -Fc "$POSTGRES_DB"' > "$B/db-$stamp.dump"

# 3. Garage: снимок тома при остановленном сервисе (метаданные SQLite + блоки данных).
docker compose stop garage
docker run --rm -v pogchamptube_garage:/data:ro -v "$B:/backup" alpine:3.22 \
    tar -czf "/backup/garage-$stamp.tar.gz" -C /data .

sudo chown "$(id -u):$(id -g)" "$B/garage-$stamp.tar.gz"; chmod 600 "$B"/*-"$stamp".*

# 4. Запустить обратно.
docker compose up -d --wait nginx api worker
```

Остановка нужна для согласованности: иначе в дамп БД попадёт видео, чьих сегментов ещё нет в снимке Garage, или наоборот. Для стенда тестового задания минута простоя — разумная цена за простоту; бэкап без простоя и по расписанию — в [backlog](backlog.md).

## Восстановление

На том же хосте или на новом, с тем же `.env` (`B` — каталог бэкапов, как выше):

```bash
docker compose down                       # тома не трогаем
docker compose up -d --wait postgres      # пустая или старая БД

# PostgreSQL: пересоздать базу и залить дамп (роли создаёт init-скрипт на пустом томе).
docker compose exec -T postgres sh -c 'dropdb -U postgres --if-exists "$POSTGRES_DB" && createdb -U postgres -O pct_owner "$POSTGRES_DB"'
# Права на саму базу дамп не переносит: вернуть их, как в infra/postgres/init-roles.sh.
docker compose exec -T postgres sh -c 'psql -U postgres -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -v db="$POSTGRES_DB" <<SQL
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO pct_api, pct_worker;
SQL'
docker compose exec -T postgres sh -c 'pg_restore -U postgres -d "$POSTGRES_DB" --no-owner --role=pct_owner --exit-on-error --single-transaction' < "$B/db-<stamp>.dump"

# Garage: заменить содержимое тома.
docker run --rm -v pogchamptube_garage:/data -v "$B:/backup:ro" alpine:3.22 \
    sh -c 'rm -rf /data/* && tar -xzf /backup/garage-<stamp>.tar.gz -C /data'

./deploy.sh --no-seed                     # поднимет стек, миграции догонят схему
```

Проверка после восстановления: `infra/scripts/smoke.sh https://<host>`, затем открыть пару видео, в том числе приватное.

## Обновление

```bash
git pull
./deploy.sh            # пересоберёт образы, применит новые миграции, перезапустит сервисы
```

- `deploy.sh` идемпотентен: секреты, сертификат и данные сохраняются. Ключи, появившиеся в новых версиях (например, `ADMIN_*`, `DEMO_*`), он сам допишет в существующий `.env`.
- Миграции применяет одноразовый `migrate` до старта api и worker. Откат версии с откатом схемы — вручную: `docker compose run --rm migrate alembic downgrade <revision>`, затем старая версия кода.
- Перед обновлением с миграциями — бэкап.
- **Обновления безопасности ОС в образах.** Образы при сборке ставят свежие исправления пакетов (`apt-get upgrade` / `apk upgrade`), но Docker кэширует этот слой. Чтобы подтянуть новые исправления, раз в месяц (или по сообщению о CVE) пересоберите образы без кэша: `docker compose build --pull --no-cache && ./deploy.sh`.
- Демо-данные при обновлении не пересоздаются. Если демо-handle занят настоящим пользователем, seed пропускается с предупреждением и ничего не меняет.

## Секреты

Все секреты — в `.env` (права 600), генерирует `deploy.sh`, в git не попадают. Шаблон без значений — `.env.example`.

- Пароль первого admin и демо-пароли печатаются один раз, при генерации. Потом их можно посмотреть только в `.env` на хосте.
- Ротация паролей ролей БД и ключей Garage — ручная операция (сменить в БД и хранилище, затем в `.env`, затем `docker compose up -d`); автоматизации нет, см. [backlog](backlog.md).

## Частые проблемы

| Симптом | Причина и что делать |
|---|---|
| Браузер предупреждает о сертификате | Self-signed ([ADR-0005](adr/0005-self-signed-tls.md)). Принять один раз. Для домена — Let's Encrypt, в бэклоге. |
| `deploy.sh`: порт 80/443 занят | Другой веб-сервер на хосте. `sudo ss -ltnp 'sport = :443'`, остановить его. |
| Видео долго в «Обработке» | `docker compose logs worker`. Обработка последовательная; одновременно в очереди у пользователя не больше 3 видео. Задача с истёкшей арендой вернётся в очередь сама. |
| Видео в статусе «Ошибка обработки» | Файл не видео или не прошёл проверки (длительность, разрешение, кодек). Причина видна владельцу в «Мои видео», подробности — в логах worker. |
| Плеер не грузит видео, в консоли 404 на `/media` | Видео приватное/скрытое, а сессия не та, или видео ещё не готово. Если 404 у владельца на готовом видео — `docker compose logs nginx api` и проверка готовности (см. «Логи»). |
| Изменения не сохраняются, ответ 403 `csrf_failed` | Сайт открыт не по тому адресу, с которым развёрнут (`PUBLIC_ORIGIN` в `.env`). Открыть по нему или переразвернуть: `./deploy.sh --host <адрес>`. |
| `bootstrap-admin` завершился с ошибкой, api не стартует | Нет `ADMIN_EMAIL`/`ADMIN_PASSWORD` в `.env` (старый `.env` и запуск через `docker compose up` вместо `deploy.sh`) или `ADMIN_EMAIL` занят обычным пользователем. Запустить `./deploy.sh` или поменять `ADMIN_EMAIL`. |
| Тесты бэкенда: нет базы `pogchamptube_test` | Стенд развёрнут до этапа 3. Создать один раз вручную: SQL в `infra/postgres/init-roles.sh`. |
| e2e падает на регистрации, на странице «Слишком много попыток» | Лимит nginx на вход и регистрацию (5 в минуту, запас 10) — защита от перебора. Каждый прогон регистрирует 3 аккаунта; между частыми прогонами подождите минуту. |
| e2e на Windows/macOS не достучаться до стенда | `infra/scripts/e2e.sh` использует host-сеть Docker: в Docker Desktop включить Settings → Resources → Network → host networking. |
| Кончается место на диске | `docker system df`. Старые образы — `docker image prune`. Исходники видео удаляются после обработки, HLS — при удалении видео. |
