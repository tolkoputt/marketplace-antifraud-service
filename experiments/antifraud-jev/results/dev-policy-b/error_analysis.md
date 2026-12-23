# Разбор ошибок policy B на dev

Политика `policy-b-five-noul-en-v1`, модель `jev-1.14.0`, split `dev`
(30 примеров): решения совпали 30/30, полное совпадение категорий — 24/30.

Ошибки (все — лишние категории):

- `jev-017` (ожидается `fraud`): дополнительно `spam` (`spam=0.86`).
- `jev-019` (ожидается `spam`): дополнительно `unwanted_advertising`
  (`unwanted_advertising=0.76`).
- `jev-020` (ожидается `spam`): дополнительно `unwanted_advertising`
  (`unwanted_advertising=0.79`).
- `jev-022` (ожидается `spam`): дополнительно `fraud` (`0.93`) и
  `unwanted_advertising` (`0.81`).
- `jev-023` (ожидается `spam`): дополнительно `unwanted_advertising`
  (`0.77`), серая зона по `fraud` (`0.81`).
- `jev-029` (ожидается `threats`): дополнительно `violence` (`0.79`).

Итог: решения 30/30, как и у policy A, но категорий меньше (24/30 против
26/30), в первую очередь из-за более частого ложного
`unwanted_advertising` (precision 0.5 против 0.8). Для дальнейшей проверки
выбрана policy A.
