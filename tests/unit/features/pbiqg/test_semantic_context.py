"""Проверки единственного источника контекста и границ чтения."""

import json
import socket
from pathlib import Path
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg import structural_checks as checks
from sdlc_platform.features.pbiqg.report import run_structural_report
from sdlc_platform.features.pbiqg.semantic_context import SemanticContextError, prepare_semantic_context
from sdlc_platform.features.pbiqg.structural_runner import run_structural_checks


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

BRIEF = "docs/requirements/business-context/product-brief.md"
HEADER = """---
id: 01a2aa00-1234-7abc-8def-1234567890ab
title: Бизнес-бриф продукта
type: product-brief
status: draft
summary: "Описание [ссылка в YAML](missing.md)"
---

# Бизнес-бриф продукта

"""


@pytest.fixture
def product(tmp_path):
    """Создаёт независимый каталог продукта с местом для основного брифа."""
    root = tmp_path / "product"
    (root / BRIEF).parent.mkdir(parents=True)
    return root


def write_brief(root, body):
    """Записывает бриф с известными метаданными и возвращает исходный текст."""
    text = HEADER + body
    (root / BRIEF).write_bytes(text.encode())
    return text


def test_full_text_only(product):
    """Сохраняет ссылки в полном тексте и нормализует только переводы строк."""
    body = ("[веб](https://example.org/file.md) ![сеть](//example.org/a.png) "
            "[якорь](#top) [запрос](?a) [почта](mailto:x@example.org)\n\n"
            "## 15. Свободные заметки сотрудника\n\n  Текст   \n\n")
    text = HEADER + body
    (product / BRIEF).write_bytes((HEADER.replace("\n", "\r\n") + body.replace("\n", "\r")).encode())
    assert prepare_semantic_context(product) == {
        "brief": {"source_path": BRIEF, "kind": "MARKDOWN", "content": text},
    }

@pytest.mark.parametrize("data", [None, b"\xef\xbb\xbf---\n---", b"---\n---\n\xff", b"text", b"---\nx"])
def test_bad_brief(product, data):
    """Отсутствие брифа, неверная кодировка и повреждённые границы YAML блокируют подготовку."""
    if data is not None:
        (product / BRIEF).write_bytes(data)
    with pytest.raises(SemanticContextError, match="бриф " + BRIEF):
        prepare_semantic_context(product)


@pytest.mark.parametrize("file", [True, False])
def test_invalid_root(tmp_path, file):
    """Отсутствующий корень и файл вместо каталога недопустимы."""
    root = tmp_path / "invalid"
    if file:
        root.touch()
    with pytest.raises(SemanticContextError, match="бриф"):
        prepare_semantic_context(root)


def test_read_failure(product, monkeypatch):
    """При отказе чтения контекст не возвращается."""
    write_brief(product, "")
    monkeypatch.setattr(Path, "read_bytes", Mock(side_effect=PermissionError("отказ чтения")))
    with pytest.raises(SemanticContextError, match="бриф .*отказ чтения"):
        prepare_semantic_context(product)


@pytest.mark.parametrize("target", ["outside", "broken", "loop"])
def test_rejected_path(product, monkeypatch, target):
    """Каждая проверка самостоятельно отклоняет недопустимую ссылку до чтения."""
    brief = product / BRIEF
    outside = product.parent / "outside.md"
    if target == "outside":
        outside.write_text("Секретный текст", encoding="utf-8")
    brief.symlink_to(brief if target == "loop" else outside)
    read = Mock(side_effect=AssertionError("Недопустимое чтение"))
    monkeypatch.setattr(Path, "read_bytes", read)
    functions = (
        checks.check_primary_document,
        checks.check_primary_document_readable,
        checks.check_primary_document_markdown_parse,
        checks.check_primary_document_title,
        checks.check_primary_document_sections,
        checks.check_primary_document_section_statuses,
        checks.check_primary_document_section_structure,
    )
    for number, check in enumerate(functions, 1):
        result = check(product)
        assert set(result) == {"check_id", "status", "message", "path"}
        assert result["check_id"] == f"PBIQG-STR-{number:03}"
        assert result["status"] == "FAIL" and result["path"] == BRIEF
        assert result["message"].strip() and "Секретный текст" not in result["message"]
    with pytest.raises(SemanticContextError, match="бриф") as error:
        prepare_semantic_context(product)
    assert "Секретный текст" not in str(error.value)
    read.assert_not_called()


@pytest.mark.parametrize("alias", [False, True])
def test_single_input_pipeline(product, monkeypatch, alias):
    """Проверяет семь функций, отчёт и контекст без чтения ссылок, включая внутренний алиас брифа."""
    monkeypatch.chdir(product.parent)
    links = (
        "[файл](other.md) ![схема](missing.png) [документ](missing.pdf) "
        "[сеть](https://example.org/) [путь](../outside.md) "
        f"[бриф]({BRIEF}#x) [якорь](#y) [файл](other.md?q#f)"
    )
    body = "**Статус:** KNOWN\n\n### Содержание\n\nТекст.\n\n### Источники\n\n- Интервью с заказчиком\n\n"
    text = write_brief(product, "".join(f"## {title}\n\n{body}" for title in checks.REQUIRED_SECTIONS)
                       + "## 15. Свободные заметки сотрудника\n\n" + links + "  \n")
    brief = product / BRIEF
    if alias:
        brief.rename(product / "actual.md")
        brief.symlink_to(product / "actual.md")
    (product / "other.md").write_bytes(b"\xff")
    (product.parent / "outside.md").write_bytes(b"outside")
    report_path = product / "artifacts/product-brief-input-gate/report-product-brief.json"
    before = {p: p.read_bytes() for p in product.parent.rglob("*") if p.is_file()}
    read = Path.read_bytes
    reads = []

    def tracked(path):
        """Регистрирует каждую попытку чтения документа."""
        reads.append(path.resolve())
        return read(path)

    connect = Mock(side_effect=AssertionError("Сетевое обращение"))
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", tracked)
        patch.setattr(socket.socket, "connect", connect)
        patch.setattr(socket, "getaddrinfo", connect)
        assert checks.check_primary_document(product)["status"] == "PASS"
        assert not reads
        structural = run_structural_checks(product)
        assert structural["status"] == "PASS"
        assert [item["status"] for item in structural["checks"]] == ["PASS"] * 7
        for i, item in enumerate(structural["checks"], 1):
            assert set(item) == {"check_id", "status", "message", "path"}
            assert item["check_id"] == f"PBIQG-STR-{i:03}" and item["path"] == BRIEF
        report = run_structural_report(product)
        assert report["schema_version"] == "2.0" and report["brief_path"] == BRIEF
        assert report["structural"] == structural and report["status"] is None
        assert report["semantic"] == {"status": None, "message": "Содержательная проверка ещё не выполнена"}
        assert set(reads) == {brief.resolve()}
        reads.clear()
        patch.setattr(checks, "MarkdownIt", Mock(side_effect=AssertionError("Повторный разбор Markdown")))
        assert prepare_semantic_context(product) == {
            "brief": {"source_path": BRIEF, "kind": "MARKDOWN", "content": text}
        }
        assert reads == [brief.resolve()]
        connect.assert_not_called()
    assert json.loads(report_path.read_bytes()) == report
    after = {p: p.read_bytes() for p in product.parent.rglob("*") if p.is_file()}
    assert after == {**before, report_path: report_path.read_bytes()}
    assert brief.is_symlink() == alias
