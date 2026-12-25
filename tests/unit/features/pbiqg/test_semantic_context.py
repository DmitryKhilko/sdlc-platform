"""Проверки состава контекста, границ чтения и совместимости с STR-003."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg import structural_checks as checks
from sdlc_platform.features.pbiqg.semantic_context import SemanticContextError, prepare_semantic_context
from sdlc_platform.features.pbiqg.structural_runner import run_structural_checks


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

BRIEF = "docs/requirements/business-context/business-brief.md"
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
    """Ссылки без локального пути и ссылки в метаданных не становятся источниками."""
    body = ("[веб](https://example.org/file.md) ![сеть](//example.org/a.png) "
            "[якорь](#top) [запрос](?a) [почта](mailto:x@example.org)\n\n"
            "## 15. Свободные заметки сотрудника\n\n  Текст   \n\n")
    text = HEADER + body
    (product / BRIEF).write_bytes((HEADER.replace("\n", "\r\n") + body.replace("\n", "\r")).encode())
    assert prepare_semantic_context(product) == {
        "brief": {"source_path": BRIEF, "kind": "MARKDOWN", "content": text},
        "materials": [],
    }


def test_unique_sources(product, monkeypatch):
    """Сверяет порядок, типы и число чтений при алиасах, повторах и смене рабочего каталога."""
    monkeypatch.chdir(product.parent)
    document = product / "план 1.MD"
    original = "\ufeff---\r\nx: 1\r---\n\n[вложение](absent.md)  \n"
    document.write_bytes(original.encode())
    (product / "alias.md").symlink_to(document)
    (product / "self.md").symlink_to(product / BRIEF)
    image = product / "image.PNG"
    image.write_bytes(b"\xff\x00\r\n")
    (product / "copy.png").write_bytes(b"\xff\x00\r\n")
    (product / "unused.md").write_bytes(b"\xff")
    text = write_brief(product, f"""[а](alias.md) [б](alias.md) ![в](image.PNG)
[г](план%201.MD?q#x) [д](<план 1.MD>) [е](./image.PNG#y)
[ж](self.md) [з]({BRIEF}) [и](copy.png) [к](%69mage.PNG)
""")
    reads = []
    read = Path.read_bytes

    def tracked(path):
        """Регистрирует каждое чтение независимо от написания пути."""
        reads.append(path.resolve())
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    result = prepare_semantic_context(product)
    assert reads == [product / BRIEF, document, image, product / "copy.png"]
    assert result == {
        "brief": {"source_path": BRIEF, "kind": "MARKDOWN", "content": text},
        "materials": [
            {"source_path": "план 1.MD", "kind": "MARKDOWN",
             "content": "\ufeff---\nx: 1\n---\n\n[вложение](absent.md)  \n"},
            {"source_path": "image.PNG", "kind": "PNG", "content": b"\xff\x00\r\n"},
            {"source_path": "copy.png", "kind": "PNG", "content": b"\xff\x00\r\n"},
        ],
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


def test_parser_error(product, monkeypatch):
    """Ошибка парсера сохраняется как причина отказа."""
    write_brief(product, "")
    monkeypatch.setattr(checks, "MarkdownIt", Mock(side_effect=RuntimeError("сбой парсера")))
    with pytest.raises(SemanticContextError, match="бриф .*сбой парсера"):
        prepare_semantic_context(product)


@pytest.mark.parametrize("link", ["absent.md", "folder.md", "data.pdf"])
def test_unavailable(product, link):
    """Отсутствующий файл, каталог и неподдерживаемый формат не пропускаются молча."""
    (product / "folder.md").mkdir()
    (product / "data.pdf").touch()
    write_brief(product, f"[файл]({link})")
    with pytest.raises(SemanticContextError, match="материал " + link):
        prepare_semantic_context(product)


@pytest.mark.parametrize("link", ["../outside.md", "alias.md", BRIEF])
def test_escape_before_read(product, link, monkeypatch):
    """Фиксирует попытки чтения за границей корня, включая подмену самого брифа."""
    outside = product.parent / "outside.md"
    outside.write_text(HEADER, encoding="utf-8")
    if link != BRIEF:
        write_brief(product, f"[файл]({link})")
    if link != "../outside.md":
        (product / link).symlink_to(outside)
    read = Path.read_bytes
    reads = []

    def tracked(path):
        """Запоминает разрешённый путь до обращения к файлу."""
        reads.append(path.resolve())
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", tracked)
    with pytest.raises(SemanticContextError) as caught:
        prepare_semantic_context(product)
    assert link in str(caught.value)
    assert reads == ([] if link == BRIEF else [product / BRIEF])


def test_encoding_differs_from_availability(product):
    """Доступность байтов для STR-003 не гарантирует декодирование текста."""
    write_brief(product, "[файл](bad.md)")
    (product / "bad.md").write_bytes(b"\xff")
    assert checks.check_supplementary_materials(product)["status"] == "PASS"
    with pytest.raises(SemanticContextError, match="материал bad.md"):
        prepare_semantic_context(product)


def test_conflicting_alias(product):
    """Один источник нельзя включить одновременно как текст и изображение."""
    write_brief(product, "[текст](a.md) ![рисунок](a.png)")
    (product / "a.md").touch()
    (product / "a.png").symlink_to("a.md")
    with pytest.raises(SemanticContextError, match="a.png.*Несовместимые"):
        prepare_semantic_context(product)


def test_second_read_fails(product, monkeypatch):
    """Ошибка после успешного чтения первого материала исключает частичный результат."""
    write_brief(product, "[1](a.md) [2](b.md)")
    for name in ("a.md", "b.md"):
        (product / name).touch()
    read = Path.read_bytes
    reads = []

    def fail_second(path):
        """Имитирует потерю доступа после проверки существования второго файла."""
        reads.append(path.name)
        if path.name == "b.md":
            raise PermissionError("отказ")
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", fail_second)
    with pytest.raises(SemanticContextError, match="b.md.*отказ"):
        prepare_semantic_context(product)
    assert reads == ["business-brief.md", "a.md", "b.md"]


def test_structural_diagnostics(product):
    """STR-003 по-прежнему различает исходные ссылки на одинаковый недоступный путь."""
    write_brief(product, "[1](x.md#b) [2](y.pdf) [3](x.md?a) [4](x.md#b)")
    result = checks.check_supplementary_materials(product)
    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["x.md#b", "y.pdf", "x.md?a"]


def test_after_structural_pass(product):
    """Восемь реальных проверок и подготовка контекста сохраняют байты и состав файлов."""
    body = "**Статус:** KNOWN\n\n### Содержание\n\nТекст.\n\n### Источники\n\n- [Источник](note.md)\n\n"
    text = write_brief(product, "".join(f"## {title}\n\n{body}" for title in checks.REQUIRED_SECTIONS))
    (product / "note.md").write_bytes(b"source")
    before = {path: path.read_bytes() for path in product.rglob("*") if path.is_file()}
    result = run_structural_checks(product)
    assert result["status"] == "PASS"
    assert [entry["status"] for entry in result["checks"]] == ["PASS"] * 8
    assert prepare_semantic_context(product) == {
        "brief": {"source_path": BRIEF, "kind": "MARKDOWN", "content": text},
        "materials": [{"source_path": "note.md", "kind": "MARKDOWN", "content": "source"}],
    }
    assert {path: path.read_bytes() for path in product.rglob("*") if path.is_file()} == before
