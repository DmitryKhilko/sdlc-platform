"""Проверка зависимостей и сквозной запуск структурного этапа."""

import pytest

from sdlc_platform.features.pbiqg import structural_checks
from sdlc_platform.features.pbiqg.structural_runner import run_structural_checks


BRIEF = "docs/requirements/business-context/product-brief.md"
IDS = {i: f"PBIQG-STR-{i:03}" for i in range(1, 8)}
DEPENDENCY = {2: 1, 3: 2, 4: 3, 5: 3, 6: 5, 7: 6}
FUNCTIONS = (
    "check_primary_document",
    "check_primary_document_readable",
    "check_primary_document_markdown_parse",
    "check_primary_document_title",
    "check_primary_document_sections",
    "check_primary_document_section_statuses",
    "check_primary_document_section_structure",
)


@pytest.fixture
def simulated(monkeypatch):
    """Подменяет функции, сохраняя журнал вызовов и настраиваемые ответы."""
    calls = []
    answers = {}

    def invoke(root, number):
        """Возвращает заданный ответ или воспроизводит исключение."""
        calls.append((number, root))
        answer = answers[number]
        if isinstance(answer, Exception):
            raise answer
        return answer

    for i, name in enumerate(FUNCTIONS, 1):
        answers[i] = {
            "check_id": IDS[i], "message": "Диагностика", "status": "PASS",
            "path": BRIEF,
        }
        monkeypatch.setattr(structural_checks, name, lambda root, number=i: invoke(root, number))
    return calls, answers


@pytest.mark.parametrize(("failures", "order"), [
    ((), "1234567"),
    ((1,), "1"),
    ((2,), "12"),
    ((3,), "123"),
    ((4,), "1234567"),
    ((5,), "12345"),
    ((6,), "123456"),
    ((7,), "1234567"),
    ((4, 5), "12345"),
])
def test_schedule(tmp_path, simulated, failures, order):
    """Сверяет вызовы, непосредственные блокировки, порядок выдачи и сохранность диагностики."""
    calls, answers = simulated
    for number in failures:
        answers[number]["status"] = "FAIL"

    result = run_structural_checks(tmp_path)
    assert calls == [(int(number), tmp_path) for number in order]
    assert set(result) == {"status", "checks"}
    assert result["status"] == ("FAIL" if failures else "PASS")
    assert [item["check_id"] for item in result["checks"]] == list(IDS.values())
    for i, item in enumerate(result["checks"], 1):
        if str(i) in order:
            assert item == answers[i]
        else:
            assert set(item) == {"check_id", "status", "message", "blocked_by"}
            assert item["status"] == "SKIPPED"
            assert item["blocked_by"] == IDS[DEPENDENCY[i]]
            assert "пропущена" in item["message"]


@pytest.mark.parametrize("bad", [
    RuntimeError("сбой"), None, {}, {"status": "SKIPPED"}, {"check_id": IDS[1]},
    {"message": " "}, {"message": 42}, {"path": "other"}, {"extra": True},
])
def test_technical_failure(tmp_path, simulated, bad):
    """Сбой STR-005 блокирует только STR-006 и STR-007."""
    calls, answers = simulated
    answers[5] = answers[5] | bad if isinstance(bad, dict) and bad else bad
    result = run_structural_checks(tmp_path)
    assert result["status"] == "FAIL"
    assert [i for i, _ in calls] == [1, 2, 3, 4, 5]
    failed, sixth, seventh = result["checks"][4:]
    assert set(failed) == {"check_id", "status", "path", "message"}
    assert failed["status"] == "FAIL" and failed["check_id"] == IDS[5]
    assert failed["path"] == BRIEF
    assert "Техническая ошибка" in failed["message"]
    assert sixth["blocked_by"] == IDS[5] and seventh["blocked_by"] == IDS[6]


def test_obsolete_result(tmp_path, simulated):
    """Исторический формат STR-003 нельзя принять вместо результата разбора YAML."""
    calls, answers = simulated
    answers[3].pop("path")
    answers[3]["unavailable"] = []
    result = run_structural_checks(tmp_path)
    assert result["status"] == "FAIL"
    assert [number for number, _ in calls] == [1, 2, 3]
    failed = result["checks"][2]
    assert set(failed) == {"check_id", "status", "message", "path"}
    assert failed["status"] == "FAIL" and failed["path"] == BRIEF
    assert "Техническая ошибка" in failed["message"]


def test_real_brief(tmp_path):
    """Все семь функций проходят на реальном брифе и не меняют файлы продукта."""
    brief = tmp_path / BRIEF
    brief.parent.mkdir(parents=True)
    header = """---
id: 01a2aa00-1234-7abc-8def-1234567890ab
title: Бизнес-бриф продукта
type: product-brief
status: draft
summary: Описание продукта.
---

# Бизнес-бриф продукта
"""
    body = """
**Статус:** KNOWN

### Содержание

Описание области.

### Источники

- [Интервью](source.md)
"""
    sections = "".join(f"\n## {title}\n{body}" for title in structural_checks.REQUIRED_SECTIONS)
    brief.write_text(header + sections, encoding="utf-8")
    originals = {path: path.read_bytes() for path in (brief,)}
    result = run_structural_checks(tmp_path)
    assert result["status"] == "PASS"
    assert [item["check_id"] for item in result["checks"]] == list(IDS.values())
    assert all(item["status"] == "PASS" for item in result["checks"])
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == originals
