"""Полный Gate на временных данных без сетевых вызовов."""

import json
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg import gate_runner as gate, report, semantic_runner, structural_checks
from sdlc_platform.llm import LLMResponse
from sdlc_platform.llm.ollama_client import OllamaClient

ROOT = Path(__file__).resolve().parents[4]
SOURCE = "docs/requirements/business-context/product-brief.md"
OUTPUT = Path("artifacts/product-brief-input-gate/report-product-brief.json")
MODEL = "qwen3.5:4b"


@pytest.fixture
def case(tmp_path, monkeypatch):
    """Создаёт независимые корни и ведёт журнал реальных вызовов до границы генерации."""
    product, platform = tmp_path / "product", tmp_path / "platform"
    brief = product / SOURCE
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
    for name in ("configs/llm.yaml", "configs/pbiqg.yaml", "prompts/pbiqg/semantic-check.md",
                 "prompts/pbiqg/semantic-response.schema.json"):
        path = platform / name
        path.parent.mkdir(parents=True, exist_ok=True)
        copyfile(ROOT / name, path)
    monkeypatch.chdir(tmp_path)
    events = Mock()
    events.structure = Mock(wraps=gate.run_structural_checks)
    events.semantic = Mock(wraps=gate.run_semantic_check)
    events.generate.return_value = LLMResponse("ollama", MODEL, '{"findings":[]}', 12, 3, 1.0)
    events.save = Mock(wraps=report._save_report)
    monkeypatch.setattr(gate, "run_structural_checks", events.structure)
    monkeypatch.setattr(gate, "run_semantic_check", events.semantic)
    monkeypatch.setattr(OllamaClient, "generate", events.generate)
    monkeypatch.setattr(report, "_save_report", events.save)
    return SimpleNamespace(product=product, platform=platform, brief=brief, output=product / OUTPUT,
                           events=events, run=lambda: gate.run_product_brief_gate(product, platform))


def snapshot(root):
    """Фиксирует дерево и содержимое файлов вне каталога отчёта."""
    return {p: p.read_bytes() if p.is_file() else None for p in root.rglob("*")
            if "artifacts" not in p.parts}


def check_saved(case, result, start, expected):
    """C01–C05, C07–C08. Сравнивает контракт, время, словарь и точные байты."""
    assert result.keys() == set("schema_version feature_id created_at brief_path status structural semantic".split())
    assert result["schema_version"] == "3.0" and result["feature_id"] == "F-SDLC-PBIQG"
    assert result["brief_path"] == SOURCE and result["status"] == expected
    assert result["created_at"].endswith("Z")
    assert start <= datetime.fromisoformat(result["created_at"]) <= datetime.now(UTC)
    assert result["structural"] == report.run_structural_checks(case.product)
    assert result["semantic"].keys() == set("check_id status message client model findings error".split())
    data = case.output.read_bytes()
    assert json.loads(data) == result
    assert data == (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode()
    case.events.save.assert_called_once_with(case.product, result)


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------


def test_complete(case, tmp_path):
    """A01, A03, A06, B02, D01, D04, E04. Проверяет весь путь и неизменность входов."""
    before = snapshot(tmp_path)
    start = datetime.now(UTC)
    result = case.run()
    events = case.events
    assert [c[0] for c in events.mock_calls] == ["structure", "semantic", "generate", "save"]
    events.structure.assert_called_once_with(case.product)
    events.semantic.assert_called_once_with(case.product, case.platform)
    events.generate.assert_called_once()
    assert result["semantic"] == semantic_runner._assessment([], "ollama", MODEL)
    check_saved(case, result, start, "PASS")
    assert snapshot(tmp_path) == before
    assert set(tmp_path.rglob("artifacts")) == {case.product / "artifacts"}
    assert set((case.product / "artifacts").rglob("*")) == {case.output.parent, case.output}


def test_missing(case):
    """A02, A05, B01, C06. Для структурного отказа платформа не нужна."""
    case.brief.unlink()
    case.platform.rename(case.platform.with_name("offline"))
    start = datetime.now(UTC)
    result = case.run()
    check_saved(case, result, start, "FAIL")
    assert [c["status"] for c in result["structural"]["checks"]] == ["FAIL"] + ["SKIPPED"] * 6
    assert result["semantic"] == dict(
        check_id="PBIQG-SEM-001", status="SKIPPED", client=None, model=None, findings=None, error=None,
        message="Содержательная проверка пропущена из-за ошибки структурного этапа.",
    )
    case.events.semantic.assert_not_called()
    case.events.generate.assert_not_called()


@pytest.mark.parametrize("status,codes", [
    ("PASS WITH WARNINGS", ["AMBIGUITY"]),
    ("FAIL", ["AMBIGUITY", "PRODUCT_UNCLEAR"]),
])
def test_findings(case, status, codes):
    """B03–B04. Сохраняет порядок замечаний и цитат при обоих исходах."""
    findings = [dict(criterion=code, message="Замечание", impact="Риск", evidence=[
        dict(source_path=SOURCE, location="Бриф", kind="TEXT", content=text)
        for text in ("Описание области.", "Интервью")
    ]) for code in codes]
    expected = semantic_runner._assessment(findings, "ollama", MODEL)
    case.events.semantic.return_value = json.loads(json.dumps(expected))
    start = datetime.now(UTC)
    result = case.run()
    check_saved(case, result, start, status)
    assert result["semantic"] == expected


@pytest.mark.parametrize("code", ["INPUT_ERROR", "CONTEXT_LIMIT", "UNSUPPORTED_MODEL", "LLM_UNAVAILABLE",
                                  "TIMEOUT", "INVALID_RESPONSE", "LLM_ERROR"])
@pytest.mark.parametrize("client,model", [(None, None), ("ollama", None), (None, MODEL), ("ollama", MODEL)])
def test_failure(case, code, client, model):
    """B05–B06. Сохраняет каждый код, известные имена и предупреждение об очистке."""
    detail = "Ошибка." + (semantic_runner.CLEANUP_WARNING if code == "TIMEOUT" else "")
    expected = semantic_runner._failure(code, detail, client, model)
    case.events.semantic.return_value = json.loads(json.dumps(expected))
    start = datetime.now(UTC)
    result = case.run()
    check_saved(case, result, start, "FAIL")
    assert result["semantic"] == expected


@pytest.mark.parametrize("stage,change", [
    ("structure", None), ("semantic", None),
    ("structure", {"status": "SECRET"}), ("structure", {"checks": []}),
    ("structure", {"extra": True}), ("structure", {"status": "FAIL"}),
    ("structure", "blocked"), ("structure", "mixed"), ("structure", "order"), ("structure", "path"),
    ("semantic", {"status": "SECRET"}), ("semantic", {"status": None}),
    ("semantic", {"status": "SKIPPED"}), ("semantic", {"extra": 1}),
    ("semantic", {"check_id": "wrong"}), ("semantic", {"findings": [{}]}),
    ("semantic", {"findings": None}), ("semantic", {"status": "PASS WITH WARNINGS"}),
    ("semantic", {"status": "FAIL"}), ("semantic", {"client": None}),
    ("semantic", {"message": " "}), ("semantic", {"message": "\ud800"}),
    ("semantic", {"error": {"code": "TIMEOUT", "message": "Ошибка"}}),
    ("semantic", dict(status="FAIL", findings=None, error=dict(code="SECRET", message="Ошибка"))),
    ("semantic", dict(status="FAIL", findings=[{"value": float("nan")}])),
])
def test_internal(case, stage, change):
    """A07–A08, B07–B08. Внутренний сбой останавливает обработку до записи."""
    case.output.parent.mkdir(parents=True)
    case.output.write_bytes(b"old")
    structural = stage == "structure"
    runner = getattr(case.events, stage)
    if change is None:
        runner.side_effect = ValueError("SECRET")
    else:
        value = (report.run_structural_checks(case.product) if structural
                 else semantic_runner._assessment([], "ollama", MODEL))
        if change == "blocked":
            value = report.run_structural_checks(case.platform)
            value["checks"][1]["blocked_by"] = "SECRET"
        elif change == "mixed":
            value["checks"][-1]["status"] = "FAIL"
        elif change == "order":
            value["checks"].reverse()
        elif change == "path":
            value["checks"][0]["path"] = "SECRET"
        else:
            value.update(change)
        runner.return_value = value
    with pytest.raises(RuntimeError, match="структурного" if structural else "содержательного") as exc:
        case.run()
    assert "SECRET" not in str(exc.value)
    assert ("контракт" in str(exc.value)) == (change is not None)
    case.events.structure.assert_called_once()
    assert case.events.semantic.call_count == (0 if structural else 1)
    case.events.generate.assert_not_called()
    case.events.save.assert_not_called()
    assert case.output.read_bytes() == b"old"


@pytest.mark.parametrize("signal", [KeyboardInterrupt, SystemExit])
def test_interrupt(case, signal):
    """Управляющие исключения сохраняют собственный тип."""
    case.events.semantic.side_effect = signal()
    with pytest.raises(signal):
        case.run()
    case.events.save.assert_not_called()


# ---------------------------------------------------------------------------
# Сохранение отчёта и совместимость версий
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_replace(case, version):
    """A04, D02–D03. Открытый файл остаётся историей предыдущей оценки."""
    case.brief.rename(case.product / "old")
    old = report.run_structural_report(case.product) if version == "2.0" else case.run()
    assert old["schema_version"] == version
    (case.product / "old").rename(case.brief)
    case.events.reset_mock()
    with case.output.open() as stream:
        result = case.run()
        assert json.load(stream) == old
    assert result["schema_version"] == "3.0" and result["status"] == "PASS"
    assert json.loads(case.output.read_bytes()) == result
    assert list(case.output.parent.iterdir()) == [case.output]
    case.events.structure.assert_called_once()
    case.events.semantic.assert_called_once()
    case.events.generate.assert_called_once()


@pytest.mark.parametrize("kind", ["missing", "file", "root", "artifacts", "subdir", "target", "directory"])
def test_unsafe(case, tmp_path, kind):
    """D05–D08. Отклоняет неверные корни, ссылки на каждом уровне и каталог вместо файла."""
    root = tmp_path / "root"
    external = tmp_path / "external"
    external.mkdir()
    marker = external / "marker"
    marker.write_bytes(b"safe")
    if kind == "file":
        root.touch()
    elif kind == "root":
        root.symlink_to(external)
    elif kind not in ("missing", "file"):
        path = {"artifacts": root / "artifacts", "subdir": (root / OUTPUT).parent,
                "target": root / OUTPUT, "directory": root / OUTPUT}[kind]
        path.parent.mkdir(parents=True)
        if kind == "directory":
            path.mkdir()
        else:
            path.symlink_to(marker if kind == "target" else external)
    before = set(tmp_path.rglob("*"))
    with pytest.raises(OSError, match="сохранить"):
        gate.run_product_brief_gate(root, case.platform)
    assert set(tmp_path.rglob("*")) == before
    assert marker.read_bytes() == b"safe"


@pytest.mark.parametrize("old", [True, False])
@pytest.mark.parametrize("point", ["start", "partial", "replace"])
def test_write_error(case, monkeypatch, old, point):
    """D09–D10, E05. Реальная временная запись с управляемым отказом без повторов."""
    if old:
        case.output.parent.mkdir(parents=True)
        case.output.write_bytes(b"old\x00")

    def fail(data, stream, **kwargs):
        """Прерывает запись до или после первого фрагмента."""
        if point == "partial":
            stream.write("{")
            stream.flush()
        raise OSError("SECRET")

    if point == "replace":
        monkeypatch.setattr(report.os, "replace", Mock(side_effect=OSError("SECRET")))
    else:
        monkeypatch.setattr(report.json, "dump", fail)
    with pytest.raises(OSError, match="сохранить") as exc:
        case.run()
    assert "SECRET" not in str(exc.value)
    assert list(case.output.parent.iterdir()) == ([case.output] if old else [])
    if old:
        assert case.output.read_bytes() == b"old\x00"
    assert [c[0] for c in case.events.mock_calls] == ["structure", "semantic", "generate", "save"]


@pytest.mark.parametrize("failed", [True, False])
def test_legacy(case, failed):
    """E01–E03. Явный структурный запуск заменяет полный отчёт без обращения к модели."""
    assert case.run()["schema_version"] == "3.0"
    case.events.reset_mock()
    if failed:
        case.brief.unlink()
    result = report.run_structural_report(case.product)
    assert result["schema_version"] == "2.0"
    assert result["status"] == ("FAIL" if failed else None)
    assert result["semantic"] == {
        "status": "SKIPPED" if failed else None,
        "message": ("Содержательная проверка пропущена из-за ошибки структурного этапа"
                    if failed else "Содержательная проверка ещё не выполнена"),
    }
    assert json.loads(case.output.read_bytes()) == result
    case.events.semantic.assert_not_called()
    case.events.generate.assert_not_called()
