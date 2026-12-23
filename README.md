# Antifraud Service

Сервис антифрода маркетплейса. Слушает события объявлений в Kafka, получает
актуальные данные объявления из Ad Service, оценивает риск по пяти категориям
через Jev и применяет решение через внутренние API Ad/Auth. Решения и аудит
хранятся в собственной БД сервиса.

## Как работает

1. Kafka consumer читает топик `KAFKA_TOPIC_ADS` (consumer group
   `antifraud-service`). Обрабатываются `ad.created` и `ad.updated`.
   `ad.deleted` и `ad.blocked` игнорируются; некорректные сообщения уходят в
   error-топик.
2. Для активного объявления считается `content_hash` по заголовку, описанию,
   цене, категории и городу. Повторное событие с тем же `(ad_id, content_hash)`
   не вызывает Jev повторно и не блокирует объявление дважды.
3. Jev вызывается через `POST JEV_API_URL` (`https://llm.python-labs.ru/v1/answers`)
   с заголовком `x-api-key`; поле `model` не передаётся. Используется политика
   `policy-a-five-noul-ru-v1` и датасет `jev-antifraud-dataset-v1`.
4. Порог блокировки: `fraud` — 0.85, остальные категории — 0.70. «Серая зона»
   (watch): `fraud` — 0.50, остальные — 0.30. Категории выше порога
   перечисляются в `reason` детерминированным шаблоном.
5. `allow` фиксируется как применённое решение. `block` вызывает
   `POST /internal/ads/{ad_id}/block` с `reason`; если Ad недоступен, решение
   остаётся неприменённым и повторяется фоновым воркером.
6. Если у пользователя за 7 дней применено 3 и более fraud-блокировки,
   вызывается `DELETE /internal/users/{user_id}` в Auth (soft delete аккаунта).
   При недоступности Auth блок остаётся неприменённым до повтора.
7. Ошибка/таймаут/некорректный ответ Jev не блокирует объявление: сохраняется
   решение `error`, а фоновый retry worker раз в минуту повторяет проверку
   (с задержкой `RETRY_DELAY_SECONDS`). Если объявление изменилось или стало
   неактивным, повтор помечает решение `skipped`.

Применение решения идемпотентно по `decision_id`: если блок уже применён в Ad
(повторный вызов возвращает 409/404), это фиксируется в аудите без повторного
удаления аккаунта.

## Стек

- Python 3.13, FastAPI, SQLAlchemy (async), PostgreSQL
- Kafka (`aiokafka`) — consumer событий объявлений, producer error-топика
- httpx — Jev, Ad Service, Auth Service
- Alembic — миграции
- uv — управление зависимостями

## Запуск локально

```bash
cp .env.example .env
# заполните LMS_LLM_API_KEY

uv sync --frozen --python 3.13
uv run alembic upgrade head

# API (health и internal-решения)
uv run python -m bin.api

# В соседнем терминале — consumer + retry worker
uv run python -m bin.consumer
```

В Docker/кластере `run.sh` применяет миграции и запускает API и consumer;
остановка любого процесса завершает контейнер, SIGTERM останавливает дочерние.

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| `LMS_LLM_API_KEY` | — (обязательна) | Ключ Jev |
| `JEV_API_URL` | `https://llm.python-labs.ru/v1/answers` | Endpoint Jev |
| `JEV_TIMEOUT_SECONDS` | `30` | Таймаут запроса к Jev |
| `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DATABASE_NAME` / `POSTGRES_USERNAME` / `POSTGRES_PASSWORD` | `localhost` / `5436` / `antifraud_db` / `postgres` / `postgres` | Подключение к PostgreSQL (`asyncpg`) |
| `KAFKA_BOOTSTRAP_SERVERS` (`KAFKA_BROKERS`) | `localhost:9092` | Kafka-брокеры |
| `KAFKA_TOPIC_ADS` (`KAFKA_TOPIC_MARKETPLACE_ADS`) | `ads` | Топик событий объявлений |
| `KAFKA_TOPIC_ADS_ERRORS` (`KAFKA_TOPIC_ERRORS`) | `<KAFKA_TOPIC_ADS>.errors` | Error-топик некорректных/необработанных сообщений |
| `AD_SERVICE_URL` | `http://localhost:8002` | Базовый URL Ad Service |
| `AUTH_SERVICE_URL` | `http://localhost:8000` | Базовый URL Auth Service |
| `KAFKA_MAX_ATTEMPTS` / `KAFKA_RETRY_BACKOFF_SECONDS` | `3` / `0.5` | Повторы обработки сообщения |
| Пороговые переменные `*_BLOCK_THRESHOLD` / `*_WATCH_THRESHOLD` | см. выше | Пороги категорий |
| `FRAUD_WINDOW_DAYS` / `FRAUD_BLOCK_LIMIT` | `7` / `3` | Окно и порог soft delete |
| `RETRY_DELAY_SECONDS` / `RETRY_POLL_SECONDS` / `RETRY_BATCH_SIZE` | `300` / `60` / `20` | Повтор ошибок Jev и неприменённых решений |

## Error-топик и валидация Kafka-сообщений

Ожидается конверт `{"event": "<тип>", "payload": {"ad_id": <int>}}`.
Валидные события: `ad.created`, `ad.updated`, `ad.deleted`, `ad.blocked`;
`ad_id` — положительное целое.

В error-топик (с сохранением `X-Trace-Id` в Kafka header) попадают:

- невалидный JSON, не объект, неизвестный `event`, отсутствующий/неверный
  `payload.ad_id` — `error_type=validation_error`;
- сообщение, для которого после `KAFKA_MAX_ATTEMPTS` не удалось получить
  объявление из Ad (`AdServiceUnavailableError`), или неожиданная ошибка
  обработчика — `error_type=processing_error`.

Payload ошибки содержит `error_type`, `reason`, `source_topic`,
`source_partition`, `source_offset`, `original_value`, `failed_at`. Offset
коммитится только после успешной публикации в error-топик; если error-топик
недоступен, consumer не коммитит сообщение.

## API

| Метод | Путь | Описание |
|---|---|---|
| `GET` | `/health` | Проверка живости (`{"status": "ok"}`) |
| `GET` | `/internal/decisions/{ad_id}` | История решений по объявлению (без `raw_response`) |

## Эксперименты Jev

Материалы датасета, политик, baseline, живых прогонов и сравнения лежат в
[experiments/antifraud-jev/README.md](experiments/antifraud-jev/README.md).

## Проверки

```bash
uv run ruff check src/ bin/ tests/
uv run ruff format --check src/ bin/ tests/
uv run pytest tests/ -q
```
