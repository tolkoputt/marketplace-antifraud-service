# Antifraud service

Сервис антифрода маркетплейса. Пока содержит только тестовое подключение к Jev через шлюз LMS.

## Проверка доступа к Jev

1. Впишите ключ в `.env` в корне сервиса:

   ```bash
   LMS_LLM_API_KEY=<ключ>
   JEV_API_URL=https://llm.python-labs.ru/v1/answers
   ```

   Модель привязана к ключу, поле `model` в запросе не передаётся.
   Авторизация — заголовок `x-api-key`.

2. Запустите проверку:

   ```bash
   uv sync --frozen --python 3.13
   uv run python -m bin.check_jev
   ```
