# PogChampTube

Видеохостинг в стиле YouTube — тестовое задание. Код написан ИИ (Claude Code) под архитектурным контролем и ревью инженера.

> 🚧 В разработке. План — [docs/plan.md](docs/plan.md), архитектура — [docs/architecture.md](docs/architecture.md).

Стек: FastAPI · PostgreSQL · Garage (S3) · ffmpeg/HLS · React + Vite · nginx · Docker Compose.

## Быстрый старт

Чистая Ubuntu 24.04 / 22.04, минимум 2 vCPU и 4 ГБ RAM, открытые порты 80 и 443:

```bash
git clone <repo> pogchamptube && cd pogchamptube
./deploy.sh                 # или: ./deploy.sh --host <публичный IP или имя>
```

Скрипт сам ставит Docker (официальный apt-репозиторий), генерирует секреты в `.env` (права 600) и self-signed сертификат. Потом собирает и запускает стек и печатает адрес. Повторный запуск безопасен: секреты, сертификат и данные сохраняются.

Сертификат self-signed: браузер один раз покажет предупреждение ([ADR-0005](docs/adr/0005-self-signed-tls.md)).

Локально (Windows/macOS с Docker Desktop): `./deploy.sh --skip-os-check --host 127.0.0.1`.

## Проверка

```bash
docker compose --profile test run --rm --build tests   # тесты бэкенда на реальных Postgres и Garage
infra/scripts/smoke.sh https://<host>                  # smoke инфраструктуры через nginx
```
