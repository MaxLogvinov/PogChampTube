# 0007. Загрузка видео и картинок напрямую в MinIO по presigned POST

- Статус: принято
- Дата: 2026-11-28

## Контекст
Файлы до 2 ГБ. Если гнать их через FastAPI, это занимает воркеры uvicorn, память и диск API, плюс таймауты. Нужен прогресс загрузки в UI.

## Решение
- `POST /api/v1/videos` создаёт видео в статусе `uploading`, генерирует ключ `{uuid}` в бакете `raw` и возвращает presigned **POST**-политику на 1 час с условиями:
  `{"bucket": "raw"}`, `["eq", "$key", "<uuid>"]`, `["content-length-range", 1, 2147483648]`, `["starts-with", "$Content-Type", "video/"]`.
- Браузер отправляет multipart-форму на `https://<host>/upload/raw/` (тот же origin), nginx проксирует в MinIO `/raw/`. Подпись POST-политики не зависит от Host, CORS не нужен. Прогресс — `XMLHttpRequest.upload.onprogress`.
- `POST /videos/{id}/complete`: API делает `HEAD` объекта, проверяет, что объект существует и размер в лимите, затем атомарно `uploading → queued` + задача ([ADR-0003](0003-postgres-job-queue.md)).
- Content-Type в политике — только грубый фильтр. Реальную проверку делает ffprobe в worker.
- Картинки (аватар, баннер, своё превью) идут тем же путём, но с лимитом 5 МБ и `image/`. Worker перекодирует их через Pillow в WebP. Аватар и баннер получают новый ключ `i/{uuid}.webp`, своё превью — `v/{video_id}/thumb_{uuid}.webp`, чтобы подчиняться правам видео. Защита Pillow:
  - `Image.open(f, formats=["JPEG", "PNG", "WEBP"])` — никаких EPS (Ghostscript), PSD и прочих форматов;
  - `MAX_IMAGE_PIXELS = 40_000_000`, а `DecompressionBombWarning` превращается в ошибку: без этого Pillow бросает исключение только выше 2× лимита;
  - проверка `im.size` до `load()`;
  - вывод без EXIF. Ghostscript в образе worker отсутствует.
- nginx на `/upload/raw/` пропускает только `POST` и вырезает `Cookie`/`Authorization`.

## Последствия
- (+) API не трогает байты, nginx стримит тело в MinIO (`proxy_request_buffering off`, `client_max_body_size 2100m` только на этом location).
- (+) Пользователь физически не может записать по чужому ключу или превысить размер: это проверяет MinIO по подписи.
- (−) Загрузка не возобновляется после обрыва (presigned POST — один запрос). Для 2 ГБ по локальной сети или нормальному каналу это приемлемо. Multipart upload (S3 MPU) — возможное улучшение.
- (−) Брошенные загрузки (`uploading` без `complete`) остаются в `raw`. Решение — lifecycle-правило MinIO на бакет `raw` (удаление объектов старше 2 дней).

## Отвергнуто
- **Загрузка через API** (`UploadFile`) — нарушает требование «байты не идут через API», хуже масштабируется.
- **Presigned PUT** — не умеет ограничивать размер (`content-length-range`), а это ключевое ограничение.
- **tus/resumable** — отдельный сервер и протокол, избыточно.
