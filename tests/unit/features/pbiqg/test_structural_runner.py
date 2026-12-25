"""Проверка зависимостей и сквозной запуск структурного этапа."""

import pytest

from sdlc_platform.features.pbiqg import structural_checks
from sdlc_platform.features.pbiqg.structural_runner import run_structural_checks


BRIEF = "docs/requirements/business-context/business-brief.md"
IDS = {i: f"PBIQG-STR-{i:03}" for i in range(1, 9)}
DEPENDENCY = {2: 1, 3: 4, 4: 2, 5: 4, 6: 4, 7: 6, 8: 7}
FUNCTIONS = (
    "check_primary_document",
    "check_primary_document_readable",
    "check_supplementary_materials",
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
            **({"unavailable": []} if i == 3 else {"path": BRIEF}),
        }
        monkeypatch.setattr(structural_checks, name, lambda root, number=i: invoke(root, number))
    return calls, answers


@pytest.mark.parametrize(("failures", "order"), [
    ((), "12435678"),
    ((1,), "1"),
    ((2,), "12"),
    ((3,), "12435678"),
    ((4,), "124"),
    ((5,), "12435678"),
    ((6,), "124356"),
    ((7,), "1243567"),
    ((8,), "12435678"),
    ((3, 5, 6), "124356"),
])
def test_schedule(tmp_path, simulated, failures, order):
    """Сверяет вызовы, непосредственные блокировки, порядок выдачи и сохранность диагностики."""
    calls, answers = simulated
    for number in failures:
        answers[number]["status"] = "FAIL"
        if number == 3:
            answers[number]["unavailable"] = ["missing.md"]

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
    """Сбой STR-006 блокирует только STR-007 и STR-008."""
    calls, answers = simulated
    answers[6] = answers[6] | bad if isinstance(bad, dict) and bad else bad
    result = run_structural_checks(tmp_path)
    assert result["status"] == "FAIL"
    assert [i for i, _ in calls] == [1, 2, 4, 3, 5, 6]
    failed, seventh, eighth = result["checks"][5:]
    assert set(failed) == {"check_id", "status", "path", "message"}
    assert failed["status"] == "FAIL" and failed["check_id"] == IDS[6]
    assert failed["path"] == BRIEF
    assert "Техническая ошибка" in failed["message"]
    assert seventh["blocked_by"] == IDS[6] and eighth["blocked_by"] == IDS[7]


@pytest.mark.parametrize("bad", [ValueError("сбой"), "file", [42], ["file.md"]])
def test_material_failure(tmp_path, simulated, bad):
    """Техническая ошибка STR-003 сохраняет доступность независимых проверок."""
    calls, answers = simulated
    if isinstance(bad, Exception):
        answers[3] = bad
    else:
        answers[3]["unavailable"] = bad
    result = run_structural_checks(tmp_path)
    assert result["status"] == "FAIL"
    assert [i for i, _ in calls] == [1, 2, 4, 3, 5, 6, 7, 8]
    failed = result["checks"][2]
    assert set(failed) == {"check_id", "status", "message", "unavailable"}
    assert failed["status"] == "FAIL" and failed["check_id"] == IDS[3]
    assert failed["unavailable"] == []
    assert "Техническая ошибка" in failed["message"]


def test_real_brief(tmp_path):
    """Все восемь функций проходят на реальном брифе и не меняют файлы продукта."""
    brief = tmp_path / BRIEF
    brief.parent.mkdir(parents=True)
    material = tmp_path / "source.md"
    material.write_bytes(b"Source")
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
    originals = {path: path.read_bytes() for path in (brief, material)}
    result = run_structural_checks(tmp_path)
    assert result["status"] == "PASS"
    assert [item["check_id"] for item in result["checks"]] == list(IDS.values())
    assert all(item["status"] == "PASS" for item in result["checks"])
    assert {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()} == originals
