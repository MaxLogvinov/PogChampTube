# 0003. Очередь задач в PostgreSQL (`FOR UPDATE SKIP LOCKED`)

- Статус: принято
- Дата: 2026-11-28

## Контекст
Транскодирование длится минуты и должно идти в фоне. Задача обязана появиться **тогда и только тогда**, когда видео перешло в `queued`. Если видео обновлено, а сообщение в брокер не ушло (или наоборот), получаем «потерянное» или «фантомное» видео (dual-write).

## Решение
Таблица `jobs` в той же БД ([database.md](../database.md#jobs)). Задача вставляется **в той же транзакции**, что и смена статуса видео. Worker захватывает задачу одним запросом:

```sql
UPDATE jobs SET status = 'running', attempts = attempts + 1,
       locked_until = now() + :timeout, updated_at = now()
WHERE id = (
  SELECT id FROM jobs
  WHERE (status = 'queued' AND run_after <= now())
     OR (status = 'running' AND locked_until < now())
  ORDER BY run_after
  FOR UPDATE SKIP LOCKED
  LIMIT 1)
RETURNING *;
```

- Ретраи с экспоненциальным backoff через `run_after`, предел `max_attempts` (по умолчанию 3).
- Зависшие задачи (процесс worker умер) снова доступны после `locked_until`.
- Ошибки контента (ffprobe отверг файл) не ретраятся, сразу `failed`.
- Опрос раз в 1–2 с. `LISTEN/NOTIFY` не используем: при наших объёмах выигрыша нет, а это лишний код.

## Последствия
- (+) Нет dual-write, атомарность гарантирует Postgres. На один компонент меньше (нет Redis/RabbitMQ).
- (+) Очередь видна SQL-запросом, легко тестировать и отлаживать.
- (−) Пропускная способность ограничена БД. Для сотен задач в час это несущественно.
- (−) Handler должен быть идемпотентен: задача может выполниться повторно после истечения `locked_until`. Поэтому worker пишет в детерминированные ключи `media/v/{video_id}/…` (перезапись безопасна), а финальный `UPDATE videos` условный (`WHERE status='processing'`).

## Отвергнуто
- **Celery/RQ + Redis** — dual-write (нужен outbox), ещё один сервис, неявные ретраи и таймауты.
- **FastAPI BackgroundTasks** — задачи теряются при рестарте, нагрузка ложится на API-процесс.
