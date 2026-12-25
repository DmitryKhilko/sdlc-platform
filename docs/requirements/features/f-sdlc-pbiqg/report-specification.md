---
id: 01a2ab03-429d-7309-862c-ab738ceb7146
title: "JSON-отчёт Product Brief Input Quality Gate"
type: specification
status: active
summary: >-
  Контракт версии 1.0 для F-SDLC-PBIQG. Описывает поля, незавершённую проверку, агрегацию,
  безопасную замену отчёта и ошибки сохранения.
---

# JSON-отчёт Product Brief Input Quality Gate

## Вызов и назначение

Функция `run_structural_report(project_root: Path) -> dict` в `src/sdlc_platform/features/pbiqg/report.py`
принимает существующий корень продуктового репозитория. Она один раз вызывает `run_structural_checks(project_root)`,
формирует отчёт и возвращает словарь только после успешного сохранения. Отсутствие брифа в существующем
репозитории даёт структурный FAIL и сохраняется в отчёте. Входные файлы остаются без изменений.

## Схема 1.0

В корневом объекте обязательны ровно семь полей. В Python значению JSON `null` соответствует `None`.

| Поле | Тип JSON | Содержание |
|---|---|---|
| `schema_version` | string | `"1.0"` |
| `feature_id` | string | `F-SDLC-PBIQG` |
| `created_at` | string | Время формирования в UTC по ISO 8601 с суффиксом Z, например `2026-12-25T10:15:30Z` |
| `brief_path` | string | `docs/requirements/business-context/business-brief.md` |
| `status` | string или null | Итог Gate по правилам ниже |
| `structural` | object | Неизменённый [результат исполнителя, раздел 3.1](product-brief-input-quality-gate.md) |
| `semantic` | object | Только `status` (строка или null) и `message` (строка) |

Объект `structural` содержит `status` (PASS при восьми PASS, иначе FAIL) и массив `checks` из восьми записей
по возрастанию `check_id` от PBIQG-STR-001 до PBIQG-STR-008. Каждая запись включает три строки
`check_id`, `status`, `message` и одно дополнительное поле по [паспортам](quality-gate/) и правилам исполнителя.

| Результат | Дополнительное поле |
|---|---|
| PASS или FAIL у STR-003 | `unavailable` — массив строк недоступных ссылок, при техническом сбое пустой |
| PASS или FAIL у остальных | `path` — строка с тем же путём, что и `brief_path` |
| SKIPPED у любой зависимой проверки | `blocked_by` — полный идентификатор непосредственной блокирующей проверки |

Диагностика на русском языке. Исходный текст ошибки библиотеки допустим после русского пояснения.
Ключи, статусы и идентификаторы сохраняются на английском языке.

## Итог и примеры

При структурном FAIL переход к содержательной проверке заблокирован. Пример полного отчёта без брифа
приведён ниже. При структурном PASS итог ещё неизвестен. Пример фрагмента для этого случая приведён здесь.

```json
{
  "status": null,
  "semantic": {
    "status": null,
    "message": "Содержательная проверка ещё не выполнена"
  }
}
```

Будущая агрегация после структурного PASS и завершения содержательной проверки определяется таблицей.
Текущая функция не вызывает LLM и не присваивает итоговый PASS или PASS WITH WARNINGS.

| Содержательный результат | Итог Gate |
|---|---|
| PASS | PASS |
| PASS WITH WARNINGS | PASS WITH WARNINGS |
| FAIL, включая технический отказ обязательной проверки | FAIL |

## Сохранение и ошибки

Путь относительно корня продукта фиксирован — `artifacts/product-brief-input-gate/report-product-brief.json`.
Каталог остаётся под контролем Git. Функция не создаёт коммитов. Формат файла — UTF-8 без BOM, отступ два пробела,
кириллица без Unicode-экранирования, один завершающий LF.

В Linux функция открывает существующий корень и создаёт недостающие подкаталоги по одному. Операции выполняются
относительно дескрипторов каталогов без перехода по символическим ссылкам. Ссылка вместо корня, каталога
или конечного файла отклоняется. Существующий файл отчёта должен быть обычным файлом.

Функция создаёт уникальный временный файл в каталоге назначения, записывает JSON и закрывает поток.
Затем `os.replace` атомарно заменяет предыдущий отчёт. При ошибке записи или замены временный файл удаляется,
прежний отчёт сохраняется. При невозможности сохранения функция возбуждает `OSError` с русским пояснением
и причиной, без возврата словаря. Ошибка сохранения не меняет результат проверки брифа.

## Полный пример при отсутствии брифа

```json
{
  "schema_version": "1.0",
  "feature_id": "F-SDLC-PBIQG",
  "created_at": "2026-12-25T02:25:49.490865Z",
  "brief_path": "docs/requirements/business-context/business-brief.md",
  "status": "FAIL",
  "structural": {
    "status": "FAIL",
    "checks": [
      {
        "check_id": "PBIQG-STR-001",
        "status": "FAIL",
        "message": "Основной бизнес-бриф отсутствует.",
        "path": "docs/requirements/business-context/business-brief.md"
      },
      {
        "check_id": "PBIQG-STR-002",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-001 не пройдена.",
        "blocked_by": "PBIQG-STR-001"
      },
      {
        "check_id": "PBIQG-STR-003",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-004 не пройдена.",
        "blocked_by": "PBIQG-STR-004"
      },
      {
        "check_id": "PBIQG-STR-004",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-002 не пройдена.",
        "blocked_by": "PBIQG-STR-002"
      },
      {
        "check_id": "PBIQG-STR-005",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-004 не пройдена.",
        "blocked_by": "PBIQG-STR-004"
      },
      {
        "check_id": "PBIQG-STR-006",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-004 не пройдена.",
        "blocked_by": "PBIQG-STR-004"
      },
      {
        "check_id": "PBIQG-STR-007",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-006 не пройдена.",
        "blocked_by": "PBIQG-STR-006"
      },
      {
        "check_id": "PBIQG-STR-008",
        "status": "SKIPPED",
        "message": "Проверка пропущена, поскольку PBIQG-STR-007 не пройдена.",
        "blocked_by": "PBIQG-STR-007"
      }
    ]
  },
  "semantic": {
    "status": "SKIPPED",
    "message": "Содержательная проверка пропущена из-за ошибки структурного этапа"
  }
}
```
