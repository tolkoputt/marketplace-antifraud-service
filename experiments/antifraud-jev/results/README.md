# Результаты экспериментов

Сводное сравнение Jev и baseline — в `comparison.md`.

## Baseline без модели

- `baseline-dev/` — `baseline-lexical-ru-v1` на `dev` (30 примеров):
  решения 30/30, категории 24/30, разбор в `error_analysis.md`.
- `baseline-holdout/` — `baseline-lexical-ru-v1` на `holdout` (10 примеров):
  решения 10/10, категории 7/10, разбор в `error_analysis.md`.

## Jev

Модель во всех прогонах — `jev-1.14.0`.

- `dev-policy-a/` — политика A (`policy-a-five-noul-ru-v1`) на `dev`:
  решения 30/30, категории 26/30, 150 списанных запросов.
- `dev-policy-b/` — политика B (`policy-b-five-noul-en-v1`) на `dev`:
  решения 30/30, категории 24/30, 150 списанных запросов.
- `holdout-policy-a/` — итоговая проверка выбранной политики A на `holdout`:
  решения 10/10, категории 9/10, 50 списанных запросов.
- `live-smoke-check.json` — отдельный реальный вызов `bin/check_jev.py`
  (5 списанных запросов).

В каждом каталоге прогона: `run.json`, `results.jsonl`, `summary.json` и
разбор ошибок `error_analysis.md`. Ключи и секреты в результаты не
записываются.
