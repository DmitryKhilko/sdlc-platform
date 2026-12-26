---
id: 01a2b07d-a43f-720d-bf3e-fce7758c001c
title: "PBIQG-SEM-001 — Отчёт о корректировке Benchmark Runner 7.2"
type: codex-report
status: draft
summary: >-
  Проверены повторный допуск модели и заголовки Markdown. Регрессия прошла с имитацией Ollama.
---

# PBIQG-SEM-001 — Отчёт о корректировке Benchmark Runner 7.2

[Задание](../../tasks/pbiqg/PBIQG-SEM-001-increment-07-benchmark-runner-correction-task.md)
выполнено в ветке `feature/pbiqg-benchmark-runner` для [PR № 20](https://github.com/DmitryKhilko/sdlc-platform/pull/20).
Исходная ревизия 7.2 — `53266bfa79dbf47b739dbd8a86bbb9fcb01ad606`.
База коррекции с заданием — `4849453d00bf5f636fa5888938b510d8353a210c`.
Проверенный коммит реализации — `278cc0dc3beaa946d73b68db8f2ab31f11db4079`.

## Изменения и результаты

- C01. В `benchmarks/pbiqg/run_benchmark.py` повторный допуск вне замера Gate сверяет версию Ollama,
  digest, manifest_runner, runner и evidence с исходной записью. При отказе исполнитель сохраняет
  доступные сведения в observed_identity. Выгрузку проверяет отдельно.
- В `tests/unit/benchmarks/pbiqg/test_run_benchmark.py` штатная серия сохранила 30 отчётов при 27 генерациях.
  В восьми сценариях смена digest на другой зарегистрированный, смена версии, смена manifest_runner
  или ошибка API после первого Gate либо перед вторым дали STOPPED и код 1. Пара получила ERROR,
  остальные пары остались NOT_STARTED. Единственный отчёт совпал побайтно, статусы Gate и SEM сохранены.
  До второго Gate дело не дошло. Дополнительный профиль существовал только во временной копии теста.
- C02. В [исходном отчёте](PBIQG-SEM-001-increment-07-benchmark-runner-report.md) изменён только H1.
  В summary.md исполнитель формирует title и H1 из одной строки. Тест сверяет их и UUIDv7
  при выполнении и после завершения серии.
- В `benchmarks/pbiqg/README.md` описаны ограничения наблюдений. Остановленная серия непригодна
  для сравнения. Кратковременная подмена между проверками возможна. Оператор выделяет Ollama
  одной серии и сохраняет версию и модели неизменными.

## Повторная проверка в Ubuntu VM

Из корня ветки PR при актуальной ссылке origin/main выполните команды ниже.

```bash
uv sync --locked --group dev
.venv/bin/python -m pytest -q
.venv/bin/python benchmarks/pbiqg/run_benchmark.py --help
git diff --check origin/main...HEAD
git status --short
```

В Debian 13 с Python 3.14.11 синхронизация прошла с доступным для записи кешем uv в /tmp/uv.
Результат pytest — 878 passed, 1 deselected, включая 54 успешных теста исполнителя.
Справка и проверка diff прошли, рабочее дерево после коммита реализации чистое.
Реальную Ollama не запускали. Совместимость, скорость и качество моделей не проверяли.
Расхождений с заданием не выявлено. Приёмка в Ubuntu VM и решение о слиянии остаются за владельцем.
