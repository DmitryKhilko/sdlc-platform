"""Контракт JSON-отчёта, сохранность входных данных и обработка ошибок записи."""

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg import report, structural_checks


OUTPUT = Path("artifacts/product-brief-input-gate/report-product-brief.json")
BRIEF = Path("docs/requirements/business-context/product-brief.md")


@pytest.mark.parametrize("failed", [False, True])
def test_contract(tmp_path, monkeypatch, failed):
    """Проверяет однократный вызов, все поля, временную метку и точное представление JSON."""
    checks = [
        {"check_id": f"PBIQG-STR-{i:03}", "status": "PASS", "message": "Успешно", "path": str(BRIEF)}
        for i in range(1, 8)
    ]
    if failed:
        checks[6].update(status="FAIL", message="Нарушен порядок подразделов")
    structural = {"status": "FAIL" if failed else "PASS", "checks": checks}
    runner = Mock(return_value=json.loads(json.dumps(structural)))
    monkeypatch.setattr(report, "run_structural_checks", runner)
    start = datetime.now(UTC)
    result = report.run_structural_report(tmp_path)
    end = datetime.now(UTC)
    runner.assert_called_once_with(tmp_path)
    stamp = result["created_at"]
    assert stamp.endswith("Z") and start <= datetime.fromisoformat(stamp) <= end
    assert result == {
        "schema_version": "2.0", "feature_id": "F-SDLC-PBIQG", "created_at": stamp,
        "brief_path": str(BRIEF), "structural": structural, "status": "FAIL" if failed else None,
        "semantic": {
            "status": "SKIPPED" if failed else None,
            "message": ("Содержательная проверка пропущена из-за ошибки структурного этапа"
                        if failed else "Содержательная проверка ещё не выполнена"),
        },
    }
    raw = (tmp_path / OUTPUT).read_bytes()
    assert raw == (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    assert json.loads(raw) == result


def test_missing_brief_and_replacement(tmp_path):
    """Отсутствие брифа даёт отчёт с шестью пропусками, повторный запуск заменяет его."""
    path = tmp_path / OUTPUT
    first = report.run_structural_report(tmp_path)
    assert json.loads(path.read_bytes()) == first
    assert first["schema_version"] == "2.0" and first["semantic"]["status"] == "SKIPPED"
    assert first["status"] == first["structural"]["status"] == "FAIL"
    assert first["brief_path"] == str(BRIEF)
    assert [item["check_id"] for item in first["structural"]["checks"]] == [
        f"PBIQG-STR-{number:03}" for number in range(1, 8)
    ]
    failed, *skipped = first["structural"]["checks"]
    assert failed["status"] == "FAIL"
    assert [item["status"] for item in skipped] == ["SKIPPED"] * 6
    assert [item["blocked_by"] for item in skipped] == [
        f"PBIQG-STR-{i:03}" for i in (1, 2, 3, 3, 5, 6)
    ]
    brief = tmp_path / BRIEF
    brief.parent.mkdir(parents=True)
    brief.write_bytes(b"invalid")
    with path.open("rb") as previous:
        second = report.run_structural_report(tmp_path)
        assert json.load(previous) == first
    assert second["structural"]["checks"][0]["status"] == "PASS"
    assert json.loads(path.read_bytes()) == second
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("stage", ["write", "replace"])
def test_failed_save(tmp_path, monkeypatch, stage):
    """При частичной записи и при отказе замены сохраняется только прежняя версия."""
    path = tmp_path / OUTPUT
    path.parent.mkdir(parents=True)
    path.write_bytes(b"{}\n")

    def fail_write(data, stream, **kwargs):
        """Имитирует исчерпание места после начала записи."""
        stream.write("{")
        raise OSError("Нет места")

    if stage == "write":
        monkeypatch.setattr(report.json, "dump", fail_write)
    else:
        monkeypatch.setattr(report.os, "replace", Mock(side_effect=PermissionError("Нет доступа")))
    with pytest.raises(OSError, match="Не удалось сохранить отчёт.*Нет"):
        report.run_structural_report(tmp_path)
    assert path.read_bytes() == b"{}\n"
    assert list(path.parent.iterdir()) == [path]


def test_missing_repository(tmp_path):
    """Каталоги отчёта создаются только внутри существующего корня."""
    root = tmp_path / "missing"
    with pytest.raises(OSError, match="Не удалось сохранить отчёт"):
        report.run_structural_report(root)
    assert not root.exists()


@pytest.mark.parametrize("depth", [1, 2, 3])
def test_external_symlink(tmp_path, depth):
    """Подмена любого компонента пути ссылкой не должна приводить к внешней записи."""
    root = tmp_path / "product"
    link = root.joinpath(*OUTPUT.parts[:depth])
    link.parent.mkdir(parents=True)
    outside = tmp_path / "outside"
    if depth == 3:
        outside.write_bytes(b"original")
    else:
        outside.mkdir()
    link.symlink_to(outside)
    with pytest.raises(OSError, match="Не удалось сохранить отчёт"):
        report.run_structural_report(root)
    assert link.is_symlink()
    if depth == 3:
        assert outside.read_bytes() == b"original"
    else:
        assert not list(outside.iterdir())


def test_real_report(tmp_path):
    """Выполняет семь проверок на корректном брифе со ссылкой и сверяет исходные байты."""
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
    result = report.run_structural_report(tmp_path)
    assert json.loads((tmp_path / OUTPUT).read_bytes()) == result
    assert result["status"] is None and result["semantic"]["status"] is None
    assert result["structural"]["status"] == "PASS"
    checks = result["structural"]["checks"]
    assert [item["check_id"] for item in checks] == [f"PBIQG-STR-{i:03}" for i in range(1, 8)]
    assert all(item["status"] == "PASS" for item in checks)
    assert {path: path.read_bytes() for path in originals} == originals
