"""Модульные тесты структурных проверок PBIQG (STR-001–STR-008)."""

from codecs import BOM_UTF8
from pathlib import Path
from textwrap import dedent

import pytest

from sdlc_platform.features.pbiqg.structural_checks import (
    check_primary_document,
    check_primary_document_markdown_parse,
    check_primary_document_readable,
    check_primary_document_sections,
    check_primary_document_section_statuses,
    check_primary_document_section_structure,
    check_primary_document_title,
    check_supplementary_materials,
)


# Эталонный путь и метаданные заданы независимо от констант реализации.
BRIEF_PATH = "docs/requirements/business-context/business-brief.md"
VALID_YAML = (
    "id: 01a2aa00-1234-7abc-8def-1234567890ab\n"
    'title: "Бизнес-бриф продукта"\n'
    "type: product-brief\n"
    "status: draft\n"
    'summary: "Описание контрольного продукта."'
)
VALID_H1 = "# Бизнес-бриф продукта"


def write_primary_document(project_root, content):
    """Записывает точные тестовые данные без нормализации пробелов."""

    brief = project_root / BRIEF_PATH
    brief.parent.mkdir(parents=True, exist_ok=True)
    brief.write_text(content, encoding="utf-8")
    return brief


def create_primary_document(project_root, content, yaml_text=VALID_YAML):
    """Создаёт бриф с корректными по умолчанию метаданными и Markdown."""

    body = dedent(content).strip()
    return write_primary_document(project_root, f"---\n{yaml_text}\n---\n\n{body}\n")


def assert_result(result, check_id, status, *, material_check=False):
    """Проверяет неизменность контракта результата и наличие диагностики."""

    additional_field = "unavailable" if material_check else "path"
    assert set(result) == {"check_id", "status", "message", additional_field}
    assert result["check_id"] == check_id
    assert result["status"] == status
    assert isinstance(result["message"], str) and result["message"].strip()
    if not material_check:
        assert result["path"] == BRIEF_PATH


class FailingMarkdownParser:
    """Имитирует технический отказ Markdown-парсера."""

    def parse(self, markdown_text):
        """Всегда возбуждает исключение для проверки диагностики."""

        raise RuntimeError("Simulated parser failure")


def mock_markdown_parser_failure(monkeypatch):
    """Подменяет парсер в модуле структурных проверок."""

    monkeypatch.setattr(
        "sdlc_platform.features.pbiqg.structural_checks.MarkdownIt",
        FailingMarkdownParser,
    )


# ---------------------------------------------------------------------------
# PBIQG-STR-001 — Тесты проверки наличия основного бизнес-брифа
# ---------------------------------------------------------------------------

def test_primary_document_exists(tmp_path):
    """Подтверждает PASS при наличии основного файла."""

    write_primary_document(tmp_path, VALID_H1)

    result = check_primary_document(tmp_path)

    assert_result(result, "PBIQG-STR-001", "PASS")


def test_primary_document_missing(tmp_path):
    """Подтверждает FAIL при отсутствии основного файла."""

    result = check_primary_document(tmp_path)

    assert_result(result, "PBIQG-STR-001", "FAIL")


def test_primary_document_old_path_not_used(tmp_path):
    """Наличие брифа только по старому пути не считается успехом."""

    old_path = tmp_path / "docs/common/business-brief.md"
    old_path.parent.mkdir(parents=True)
    old_path.write_text(VALID_H1, encoding="utf-8")

    assert_result(check_primary_document(tmp_path), "PBIQG-STR-001", "FAIL")


def test_primary_document_is_directory(tmp_path):
    """Каталог по установленному пути не считается обычным файлом."""

    (tmp_path / BRIEF_PATH).mkdir(parents=True)
    assert_result(check_primary_document(tmp_path), "PBIQG-STR-001", "FAIL")


# ---------------------------------------------------------------------------
# PBIQG-STR-002 — Тесты проверки читаемости основного бизнес-брифа
# ---------------------------------------------------------------------------

def test_primary_document_readable(tmp_path):
    """Подтверждает PASS для читаемого UTF-8."""

    write_primary_document(tmp_path, VALID_H1)

    result = check_primary_document_readable(tmp_path)

    assert_result(result, "PBIQG-STR-002", "PASS")


def test_primary_document_invalid_encoding(tmp_path):
    """Ожидает FAIL при недопустимой последовательности байтов UTF-8."""

    brief = tmp_path / BRIEF_PATH
    brief.parent.mkdir(parents=True)
    brief.write_bytes(b"\xff\xfe\xfa")

    result = check_primary_document_readable(tmp_path)

    assert_result(result, "PBIQG-STR-002", "FAIL")


def test_primary_document_utf8_bom(tmp_path):
    """Даже корректный UTF-8 с начальным BOM отклоняется."""

    brief = create_primary_document(tmp_path, VALID_H1)
    brief.write_bytes(BOM_UTF8 + brief.read_bytes())

    result = check_primary_document_readable(tmp_path)
    assert_result(result, "PBIQG-STR-002", "FAIL")
    assert "BOM" in result["message"]


def test_primary_document_read_error(tmp_path, monkeypatch):
    """Ошибка ввода-вывода возвращает FAIL с диагностикой."""

    create_primary_document(tmp_path, VALID_H1)

    def fail_read(_path):
        """Имитирует отказ в чтении независимо от прав текущего процесса."""

        raise PermissionError("Simulated read failure")

    monkeypatch.setattr(Path, "read_bytes", fail_read)
    result = check_primary_document_readable(tmp_path)
    assert_result(result, "PBIQG-STR-002", "FAIL")
    assert "Simulated read failure" in result["message"]


def test_primary_document_readable_missing(tmp_path):
    """Чтение отсутствующего файла завершается контролируемым FAIL."""

    assert_result(check_primary_document_readable(tmp_path), "PBIQG-STR-002", "FAIL")


# ---------------------------------------------------------------------------
# PBIQG-STR-003 — Тесты проверки доступности дополнительных материалов
# ---------------------------------------------------------------------------

def test_supplementary_markdown_and_image_available(tmp_path):
    """Проверяет допуск существующих локальных файлов Markdown и PNG."""

    # Создаём основной бриф со ссылками на два дополнительных материала.
    create_primary_document(
        tmp_path,
        """
        [Дополнительный документ](docs/requirements/business-context/concept.md)

        ![Схема](docs/requirements/business-context/architecture.png)
        """,
    )

    # Создаём материалы, на которые ссылается бриф.
    materials_dir = tmp_path / "docs/requirements/business-context"
    materials_dir.mkdir(parents=True, exist_ok=True)

    (materials_dir / "concept.md").write_text(
        "# Концепция",
        encoding="utf-8",
    )
    (materials_dir / "architecture.png").write_bytes(b"PNG test data")

    result = check_supplementary_materials(tmp_path)

    assert_result(result, "PBIQG-STR-003", "PASS", material_check=True)
    assert result["unavailable"] == []


def test_supplementary_material_missing(tmp_path):
    """Проверяет диагностику отсутствующего локального материала."""

    create_primary_document(
        tmp_path,
        "[Дополнительный документ](docs/requirements/business-context/concept.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/requirements/business-context/concept.md"]


def test_unsupported_supplementary_material_format(tmp_path):
    """Проверяет отказ для неподдерживаемого расширения файла."""

    create_primary_document(
        tmp_path,
        "[Документ](docs/requirements/business-context/concept.pdf)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/requirements/business-context/concept.pdf"]


def test_external_links_are_ignored(tmp_path):
    """Подтверждает, что внешние ссылки не влияют на результат."""

    create_primary_document(
        tmp_path,
        """
        [Внешний сайт](https://example.com)
        [Внешний документ](https://example.com/document.pdf)
        """,
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "PASS"
    assert result["unavailable"] == []


def test_duplicate_material_links_are_checked_once(tmp_path):
    """Проверяет удаление повторов в списке недоступных ссылок."""

    create_primary_document(
        tmp_path,
        """
        [Документ](docs/requirements/business-context/concept.md)
        [Повторная ссылка](docs/requirements/business-context/concept.md)
        """,
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/requirements/business-context/concept.md"]


def test_material_outside_project_is_not_accessed(tmp_path):
    """Проверяет результат FAIL для ссылки за пределы репозитория."""

    create_primary_document(
        tmp_path,
        "[Внешний файл](../external.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["../external.md"]


@pytest.mark.parametrize(
    ("body", "status", "unavailable"),
    [
        pytest.param(VALID_H1, "PASS", [], id="yaml-link-ignored"),
        pytest.param(
            f"{VALID_H1}\n\n[Материал](missing.md)", "FAIL", ["missing.md"], id="markdown-link-checked"
        ),
    ],
)
def test_supplementary_materials_only_markdown(tmp_path, body, status, unavailable):
    """Ссылки в summary никогда не анализируются как Markdown-материалы."""

    metadata = VALID_YAML.replace(
        'summary: "Описание контрольного продукта."',
        "summary: |-\n  [Материал](missing.md)",
    )
    create_primary_document(tmp_path, body, metadata)

    result = check_supplementary_materials(tmp_path)
    assert_result(result, "PBIQG-STR-003", status, material_check=True)
    assert result["unavailable"] == unavailable


def test_supplementary_materials_url_path(tmp_path):
    """Декодирует URL, игнорирует якоря и query, учитывает регистр расширения."""

    (tmp_path / "a b.PNG").write_bytes(b"test")
    create_primary_document(
        tmp_path, f"{VALID_H1}\n\n![Изображение](a%20b.PNG?x=1#id)\n\n[Якорь](#id)"
    )
    result = check_supplementary_materials(tmp_path)
    assert_result(result, "PBIQG-STR-003", "PASS", material_check=True)
    assert result["unavailable"] == []


def test_supplementary_materials_symlink_outside(tmp_path, monkeypatch):
    """Не читает материал, на который ведёт ссылка за пределы корня."""

    project = tmp_path / "project"
    project.mkdir()
    external = tmp_path / "external.md"
    external.write_text("external", encoding="utf-8")
    (project / "external.md").symlink_to(external)
    create_primary_document(project, "[Материал](external.md)")

    original_read = Path.read_bytes

    def reject_external_read(path):
        """Подтверждает отсутствие попытки чтения внешнего файла."""

        assert path.resolve() != external.resolve()
        return original_read(path)

    monkeypatch.setattr(Path, "read_bytes", reject_external_read)
    result = check_supplementary_materials(project)
    assert_result(result, "PBIQG-STR-003", "FAIL", material_check=True)
    assert result["unavailable"] == ["external.md"]


def test_supplementary_materials_unreadable_file(tmp_path, monkeypatch):
    """Ошибка чтения материала попадает в unavailable."""

    material = tmp_path / "material.md"
    material.write_text("material", encoding="utf-8")
    create_primary_document(tmp_path, "[Материал](material.md)")
    original_read = Path.read_bytes

    def fail_material_read(path):
        """Имитирует ошибку только при чтении дополнительного файла."""

        if path == material:
            raise PermissionError("Simulated material read failure")
        return original_read(path)

    monkeypatch.setattr(Path, "read_bytes", fail_material_read)
    result = check_supplementary_materials(tmp_path)
    assert_result(result, "PBIQG-STR-003", "FAIL", material_check=True)
    assert result["unavailable"] == ["material.md"]


def test_supplementary_materials_missing_front_matter(tmp_path):
    """При невозможности выделения Markdown результат FAIL без списка ссылок."""

    write_primary_document(tmp_path, "[Материал](missing.md)")
    result = check_supplementary_materials(tmp_path)
    assert_result(result, "PBIQG-STR-003", "FAIL", material_check=True)
    assert result["unavailable"] == []


def test_supplementary_materials_parser_error(tmp_path, monkeypatch):
    """Исключение парсера не выходит за границы проверки."""

    create_primary_document(tmp_path, VALID_H1)
    mock_markdown_parser_failure(monkeypatch)
    result = check_supplementary_materials(tmp_path)
    assert_result(result, "PBIQG-STR-003", "FAIL", material_check=True)
    assert result["unavailable"] == []
    assert "Simulated parser failure" in result["message"]


# ---------------------------------------------------------------------------
# PBIQG-STR-004 — Тесты корректности YAML front matter и разбора Markdown
# ---------------------------------------------------------------------------

def test_primary_document_markdown_parse(tmp_path):
    """Проверяет технический разбор документа с разными конструкциями Markdown."""

    create_primary_document(
        tmp_path,
        """
        # Бизнес-бриф продукта

        Обычный текст.

        - Первый пункт
        - Второй пункт

        | Параметр | Значение |
        | --- | --- |
        | Операция | Сложение |
        """,
    )

    result = check_primary_document_markdown_parse(tmp_path)

    assert_result(result, "PBIQG-STR-004", "PASS")


def test_primary_document_markdown_parse_error(tmp_path, monkeypatch):
    """Проверяет возврат FAIL и диагностики при исключении парсера."""

    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    mock_markdown_parser_failure(monkeypatch)

    result = check_primary_document_markdown_parse(tmp_path)

    assert_result(result, "PBIQG-STR-004", "FAIL")
    assert "Simulated parser failure" in result["message"]


def test_primary_document_yaml_active_reordered(tmp_path):
    """Допускает active, многострочный summary и произвольный порядок полей."""

    metadata = (
        "summary: >-\n  Первая строка\n  вторая строка\n"
        "status: active\n"
        "type: product-brief\n"
        'title: "Бизнес-бриф продукта"\n'
        "id: 01a2aa00-1234-7abc-8def-1234567890ab"
    )
    create_primary_document(tmp_path, VALID_H1, metadata)
    assert_result(check_primary_document_markdown_parse(tmp_path), "PBIQG-STR-004", "PASS")


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(VALID_H1, id="no-front-matter"),
        pytest.param(f"\n---\n{VALID_YAML}\n---\n{VALID_H1}", id="leading-blank"),
        pytest.param(f"--- \n{VALID_YAML}\n---\n{VALID_H1}", id="invalid-opening"),
        pytest.param(f"---\n{VALID_YAML}\n{VALID_H1}", id="missing-closing"),
        pytest.param(f"---\n{VALID_YAML}\n--- \n{VALID_H1}", id="invalid-closing"),
    ],
)
def test_primary_document_yaml_boundaries(tmp_path, content):
    """Открывающий и закрывающий разделители должны занимать отдельные строки."""

    write_primary_document(tmp_path, content)
    result = check_primary_document_markdown_parse(tmp_path)
    assert_result(result, "PBIQG-STR-004", "FAIL")
    assert "Заголовок YAML" in result["message"]


@pytest.mark.parametrize(
    "metadata",
    [
        pytest.param("", id="empty"),
        pytest.param("[invalid, yaml", id="syntax"),
        pytest.param("- id\n- title", id="sequence"),
        pytest.param("текст", id="scalar"),
        pytest.param("!!python/object/apply:builtins.str [x]", id="unsafe-tag"),
        pytest.param(f"{VALID_YAML}\nsummary: другое описание", id="duplicate-different"),
        pytest.param(f'{VALID_YAML}\nsummary: "Описание контрольного продукта."', id="duplicate-identical"),
        pytest.param(f'{VALID_YAML}\n"summary": "Описание контрольного продукта."', id="duplicate-quoted"),
        pytest.param(f"{VALID_YAML}\ntags: []", id="unknown-key"),
        pytest.param(f"{VALID_YAML}\n<<: {{}}", id="merge-key"),
        pytest.param(f"{VALID_YAML}\n? [a, b]\n: value", id="non-hashable-key"),
    ],
)
def test_primary_document_yaml_invalid_structure(tmp_path, metadata):
    """Отклоняет неверную схему, небезопасные теги, дубли и неизвестные ключи."""

    create_primary_document(tmp_path, VALID_H1, metadata)
    result = check_primary_document_markdown_parse(tmp_path)
    assert_result(result, "PBIQG-STR-004", "FAIL")
    if metadata.count("summary") == 2:
        assert "Повторяющийся ключ YAML" in result["message"]


@pytest.mark.parametrize("field", ["id", "title", "type", "status", "summary"])
def test_primary_document_yaml_missing_field(tmp_path, field):
    """Каждое из пяти полей обязательно."""

    metadata = "\n".join(line for line in VALID_YAML.splitlines() if not line.startswith(f"{field}:"))
    create_primary_document(tmp_path, VALID_H1, metadata)
    result = check_primary_document_markdown_parse(tmp_path)
    assert_result(result, "PBIQG-STR-004", "FAIL")
    assert field in result["message"]


@pytest.mark.parametrize("field", ["id", "title", "type", "status", "summary"])
@pytest.mark.parametrize("value", ["42", "null", "[a]", "{a: b}", "true"])
def test_primary_document_yaml_nonstring_field(tmp_path, field, value):
    """Для каждого поля отклоняются нестроковые значения всех основных типов."""

    metadata = "\n".join(
        f"{field}: {value}" if line.startswith(f"{field}:") else line
        for line in VALID_YAML.splitlines()
    )
    create_primary_document(tmp_path, VALID_H1, metadata)
    result = check_primary_document_markdown_parse(tmp_path)
    assert_result(result, "PBIQG-STR-004", "FAIL")
    assert field in result["message"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("id", "abc", id="invalid-uuid"),
        pytest.param("id", "01A2AA00-1234-7ABC-8DEF-1234567890AB", id="uppercase-uuid"),
        pytest.param("id", "01a2aa00-1234-4abc-8def-1234567890ab", id="uuid-v4"),
        pytest.param("id", "01a2aa00-1234-7abc-0def-1234567890ab", id="non-rfc-uuid"),
        pytest.param("id", "01a2aa0012347abc8def1234567890ab", id="uuid-without-hyphens"),
        pytest.param("title", '"Иной заголовок"', id="title"),
        pytest.param("type", "feature-brief", id="type"),
        pytest.param("type", "Product-brief", id="type-case"),
        pytest.param("status", "deprecated", id="deprecated"),
        pytest.param("status", '""', id="empty-status"),
        pytest.param("status", "approved", id="unknown-status"),
        pytest.param("status", "Active", id="status-case"),
        pytest.param("summary", '""', id="empty-summary"),
        pytest.param("summary", '"   "', id="blank-summary"),
    ],
)
def test_primary_document_yaml_invalid_value(tmp_path, field, value):
    """Проверяет формальные ограничения каждого строкового поля."""

    metadata = "\n".join(
        f"{field}: {value}" if line.startswith(f"{field}:") else line
        for line in VALID_YAML.splitlines()
    )
    create_primary_document(tmp_path, VALID_H1, metadata)
    result = check_primary_document_markdown_parse(tmp_path)
    assert_result(result, "PBIQG-STR-004", "FAIL")
    assert field in result["message"]


def test_primary_document_yaml_only_markdown_to_parser(tmp_path, monkeypatch):
    """Парсер получает Markdown без YAML, не изменяя содержимое тела."""

    brief = create_primary_document(tmp_path, VALID_H1)
    original = brief.read_bytes()

    class RecordingParser:
        """Регистрирует точный текст, переданный Markdown-парсеру."""

        def parse(self, markdown_text):
            """Проверяет исходную Markdown-часть вместе с пустой строкой."""

            assert markdown_text == f"\n{VALID_H1}\n"
            return []

    monkeypatch.setattr("sdlc_platform.features.pbiqg.structural_checks.MarkdownIt", RecordingParser)
    assert_result(check_primary_document_markdown_parse(tmp_path), "PBIQG-STR-004", "PASS")
    assert brief.read_bytes() == original


def test_primary_document_yaml_crlf(tmp_path):
    """Физические разделители распознаются и при переводах строк CRLF."""

    brief = create_primary_document(tmp_path, VALID_H1)
    brief.write_bytes(brief.read_bytes().replace(b"\n", b"\r\n"))
    assert_result(check_primary_document_markdown_parse(tmp_path), "PBIQG-STR-004", "PASS")


# ---------------------------------------------------------------------------
# PBIQG-STR-005 — Тесты проверки обязательного заголовка H1
# ---------------------------------------------------------------------------

def test_primary_document_title_valid(tmp_path):
    """Подтверждает PASS для единственного обязательного H1."""

    create_primary_document(
        tmp_path,
        """\
        # Бизнес-бриф продукта

        ## 1. Общая информация о продукте

        Текст раздела.
        """,
    )

    result = check_primary_document_title(tmp_path)

    assert_result(result, "PBIQG-STR-005", "PASS")


def test_primary_document_title_missing(tmp_path):
    """Проверяет FAIL при отсутствии заголовка H1."""

    create_primary_document(
        tmp_path,
        "## 1. Общая информация о продукте",
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_title_wrong(tmp_path):
    """Проверяет FAIL при несовпадении текста H1 с эталоном."""

    create_primary_document(
        tmp_path,
        "# Неверное название",
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_title_duplicate(tmp_path):
    """Проверяет FAIL при повторе обязательного H1."""

    create_primary_document(
        tmp_path,
        """\
        # Бизнес-бриф продукта

        # Бизнес-бриф продукта
        """,
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_title_additional_h1(tmp_path):
    """Проверяет FAIL при наличии дополнительного H1."""

    create_primary_document(
        tmp_path,
        """\
        # Бизнес-бриф продукта

        # Дополнительный заголовок
        """,
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        pytest.param(VALID_H1, "PASS", id="no-blank-lines"),
        pytest.param(f"\n\n{VALID_H1}", "PASS", id="multiple-blank-lines"),
        pytest.param(f"Текст\n\n{VALID_H1}", "FAIL", id="preceding-text"),
        pytest.param("Бизнес-бриф продукта\n===================", "FAIL", id="setext"),
        pytest.param(f"> {VALID_H1}", "FAIL", id="nested-only"),
        pytest.param(f"{VALID_H1}\n\n> {VALID_H1}", "FAIL", id="nested-additional"),
        pytest.param(f" {VALID_H1}", "FAIL", id="leading-space"),
        pytest.param(f"{VALID_H1} ", "FAIL", id="trailing-space"),
        pytest.param(f"{VALID_H1} #", "FAIL", id="closing-hash"),
    ],
)
def test_primary_document_title_first_nonempty_line(tmp_path, body, status):
    """Сравнивает исходную первую непустую строку и учитывает все H1."""

    write_primary_document(tmp_path, f"---\n{VALID_YAML}\n---\n{body}\n")
    assert_result(check_primary_document_title(tmp_path), "PBIQG-STR-005", status)


def test_primary_document_title_metadata_mismatch(tmp_path):
    """При прямом вызове STR-005 сравнивает H1 с YAML title."""

    metadata = VALID_YAML.replace('title: "Бизнес-бриф продукта"', 'title: "Другой текст"')
    create_primary_document(tmp_path, VALID_H1, metadata)
    result = check_primary_document_title(tmp_path)
    assert_result(result, "PBIQG-STR-005", "FAIL")
    assert "title" in result["message"]


def test_primary_document_title_ignores_yaml_heading(tmp_path):
    """H1-подобная строка в summary не считается заголовком Markdown."""

    metadata = VALID_YAML.replace('summary: "Описание контрольного продукта."', "summary: |-\n  # Другой H1")
    create_primary_document(tmp_path, VALID_H1, metadata)
    assert_result(check_primary_document_title(tmp_path), "PBIQG-STR-005", "PASS")


def test_primary_document_title_parser_error(tmp_path, monkeypatch):
    """При исключении парсера возвращает FAIL с диагностикой."""

    create_primary_document(tmp_path, VALID_H1)
    mock_markdown_parser_failure(monkeypatch)
    result = check_primary_document_title(tmp_path)
    assert_result(result, "PBIQG-STR-005", "FAIL")
    assert "Simulated parser failure" in result["message"]


# ---------------------------------------------------------------------------
# PBIQG-STR-006 — Тесты проверки состава и порядка разделов H2
# ---------------------------------------------------------------------------

REQUIRED_H2 = [
    "## 1. Общая информация о продукте",
    "## 2. Бизнес-проблема / возможность",
    "## 3. Видение продукта",
    "## 4. Бизнес-цели",
    "## 5. Критерии успеха",
    "## 6. Заинтересованные стороны и пользователи",
    "## 7. Бизнес-контекст и процессы",
    "## 8. Возможности продукта",
    "## 9. Бизнес-правила и терминология",
    "## 10. Ограничения",
    "## 11. Предположения и зависимости",
    "## 12. Риски и опасения",
    "## 13. Приоритеты и границы первой версии",
    "## 14. Исходные материалы и дополнительные сведения",
]
NOTES_H2 = "## 15. Свободные заметки сотрудника"


@pytest.mark.parametrize(
    ("headings", "status"),
    [
        pytest.param(REQUIRED_H2, "PASS", id="required"),
        pytest.param(REQUIRED_H2 + [NOTES_H2], "PASS", id="with-notes"),
        pytest.param(REQUIRED_H2[:4] + REQUIRED_H2[5:], "FAIL", id="missing"),
        pytest.param(
            REQUIRED_H2[:4] + ["## 5. Показатели успеха"] + REQUIRED_H2[5:], "FAIL", id="wrong-title"
        ),
        pytest.param(REQUIRED_H2 + ["## Приложение"], "FAIL", id="extra"),
        pytest.param(REQUIRED_H2[:5] + REQUIRED_H2[4:], "FAIL", id="duplicate"),
        pytest.param(
            REQUIRED_H2[:4] + REQUIRED_H2[4:6][::-1] + REQUIRED_H2[6:], "FAIL", id="swapped"
        ),
        pytest.param(
            REQUIRED_H2[:4] + ["## 16. Критерии успеха"] + REQUIRED_H2[5:], "FAIL", id="wrong-number"
        ),
        pytest.param(REQUIRED_H2[:-1] + [NOTES_H2, REQUIRED_H2[-1]], "FAIL", id="misplaced-notes"),
        pytest.param(REQUIRED_H2 + [NOTES_H2, NOTES_H2], "FAIL", id="duplicate-notes"),
        pytest.param(
            REQUIRED_H2[:4] + ["> ## 5. Критерии успеха"] + REQUIRED_H2[5:], "FAIL", id="nested"
        ),
    ],
)
def test_primary_document_sections(tmp_path, headings, status):
    """Проверяет два допустимых и девять недопустимых вариантов H2."""

    create_primary_document(tmp_path, "\n\n".join(["# Бизнес-бриф продукта", *headings]))

    result = check_primary_document_sections(tmp_path)

    assert_result(result, "PBIQG-STR-006", status)
    if "> ## 5. Критерии успеха" in headings:
        assert "Вложенный H2" in result["message"]
        assert "5. Критерии успеха" in result["message"]
    elif status == "FAIL":
        assert "Необязательный последний H2: 15. Свободные заметки сотрудника" in result["message"]
        assert f"Найдено: {[heading[3:] for heading in headings]}" in result["message"]


def test_primary_document_sections_ignores_yaml_heading(tmp_path):
    """H2-подобный текст в summary не влияет на последовательность H2."""

    metadata = VALID_YAML.replace(
        'summary: "Описание контрольного продукта."', "summary: |-\n  ## Посторонний раздел"
    )
    create_primary_document(tmp_path, "\n\n".join([VALID_H1, *REQUIRED_H2]), metadata)
    assert_result(check_primary_document_sections(tmp_path), "PBIQG-STR-006", "PASS")


def test_primary_document_sections_parser_error(tmp_path, monkeypatch):
    """При исключении парсера возвращает FAIL с диагностикой."""

    create_primary_document(tmp_path, "\n\n".join([VALID_H1, *REQUIRED_H2]))
    mock_markdown_parser_failure(monkeypatch)
    result = check_primary_document_sections(tmp_path)
    assert_result(result, "PBIQG-STR-006", "FAIL")
    assert "Simulated parser failure" in result["message"]


# ---------------------------------------------------------------------------
# PBIQG-STR-007 — Тесты проверки статусов тематических областей
# ---------------------------------------------------------------------------

VALID_SECTION_STATUS_LINE = "**Статус:** KNOWN"


def create_brief_with_section_statuses(
    project_root, *, section_bodies=None, notes=None, yaml_text=VALID_YAML, separator="\n\n"
):
    """Создаёт 14 областей со статусами; заменяет только заданные тестом тела.

    Сохраняет исходные пробелы и переводы строк, чтобы проверять точный формат.
    Нумерация ключей section_bodies соответствует номеру обязательного H2.
    """

    replacements = section_bodies or {}
    sections = [
        heading + separator + replacements.get(number, VALID_SECTION_STATUS_LINE)
        for number, heading in enumerate(REQUIRED_H2, 1)
    ]
    if notes is not None:
        sections.append(NOTES_H2 + separator + notes)
    body = "\n\n".join([VALID_H1, *sections])
    return write_primary_document(project_root, f"---\n{yaml_text}\n---\n\n{body}\n")


@pytest.mark.parametrize("status", ["KNOWN", "PARTIALLY_KNOWN", "UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"])
def test_section_statuses_all_allowed_values(tmp_path, status):
    """Каждое допустимое значение может присутствовать во всех 14 областях."""

    create_brief_with_section_statuses(
        tmp_path, section_bodies={number: f"**Статус:** {status}" for number in range(1, 15)}
    )
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


def test_section_statuses_mixed_values(tmp_path):
    """Разные области могут иметь разные допустимые статусы."""

    statuses = ["KNOWN", "PARTIALLY_KNOWN", "UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"]
    create_brief_with_section_statuses(
        tmp_path, section_bodies={number: f"**Статус:** {value}" for number, value in enumerate(statuses, 1)}
    )
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


@pytest.mark.parametrize(
    "notes",
    [
        pytest.param("", id="empty-notes"),
        pytest.param("Свободный текст", id="notes-without-status"),
        pytest.param("**Статус:** INVALID\n\n**Статус:** KNOWN", id="notes-status-ignored"),
    ],
)
def test_section_statuses_optional_notes_ignored(tmp_path, notes):
    """Необязательный раздел 15 исключён из контроля статусов."""

    create_brief_with_section_statuses(tmp_path, notes=notes)
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


@pytest.mark.parametrize("separator", ["\n", "\n\n", "\n\n\n", "\n  \n"], ids=["zero", "one", "two", "spaces"])
def test_section_statuses_blank_lines(tmp_path, separator):
    """Количество пустых строк между H2 и статусом не проверяется."""

    create_brief_with_section_statuses(tmp_path, separator=separator)
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


def test_section_statuses_text_mention_ignored(tmp_path):
    """Упоминания статуса внутри текста не считаются отдельными записями."""

    create_brief_with_section_statuses(
        tmp_path,
        section_bodies={4: VALID_SECTION_STATUS_LINE + "\n\nСотрудник упомянул **Статус:** UNKNOWN."},
    )
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


def test_section_statuses_code_block_ignored(tmp_path):
    """Не трактует пример в блоке кода как ещё одну запись статуса."""

    create_brief_with_section_statuses(
        tmp_path,
        section_bodies={4: VALID_SECTION_STATUS_LINE + "\n\n```text\n**Статус:** UNKNOWN\n```"},
    )
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


def test_section_statuses_ignore_yaml(tmp_path):
    """Статусоподобные строки метаданных не влияют на статусы H2."""

    metadata = VALID_YAML.replace(
        'summary: "Описание контрольного продукта."',
        "summary: |-\n  ## 4. Бизнес-цели\n  **Статус:** INVALID",
    )
    create_brief_with_section_statuses(tmp_path, yaml_text=metadata)
    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "PASS")


@pytest.mark.parametrize(
    "section_body",
    [
        pytest.param("", id="empty-section"),
        pytest.param("Обычный текст без статуса.", id="missing"),
        pytest.param("Статус: KNOWN", id="unbolded"),
        pytest.param("**Статус**: KNOWN", id="wrong-colon"),
        pytest.param("**статус:** KNOWN", id="label-case"),
        pytest.param("**Статус:**", id="empty-value"),
        pytest.param("**Статус:** INVALID", id="invalid-value"),
        pytest.param("**Статус:** known", id="value-case"),
        pytest.param("**Статус:**KNOWN", id="no-space"),
        pytest.param("**Статус:**  KNOWN", id="double-space"),
        pytest.param("**Статус:**\tKNOWN", id="tab"),
        pytest.param(" **Статус:** KNOWN", id="leading-space"),
        pytest.param("**Статус:** KNOWN ", id="trailing-space"),
        pytest.param("**Статус:** KNOWN UNKNOWN", id="two-values"),
        pytest.param("Текст\n\n**Статус:** KNOWN", id="late"),
        pytest.param("Текст\n**Статус:** KNOWN", id="late-in-paragraph"),
        pytest.param("```text\n**Статус:** KNOWN\n```", id="code-block-only"),
        pytest.param("### Содержание\n\n**Статус:** KNOWN", id="under-h3"),
        pytest.param("- **Статус:** KNOWN", id="list"),
        pytest.param("> **Статус:** KNOWN", id="quote"),
        pytest.param("**Статус:** KNOWN\n\n**Статус:** KNOWN", id="duplicate-identical"),
        pytest.param("**Статус:** KNOWN\n**Статус:** UNKNOWN", id="duplicate-adjacent"),
        pytest.param("**Статус:** KNOWN\n\n### Содержание\n\n**Статус:** UNKNOWN", id="duplicate-subsection"),
        pytest.param("**Статус:** KNOWN\n\n> **Статус:** UNKNOWN", id="duplicate-quote"),
        pytest.param("**Статус:** KNOWN\n\n- **Статус:** UNKNOWN", id="duplicate-list"),
        pytest.param("**Статус:** KNOWN\n\n**Статус:** INVALID", id="duplicate-invalid-value"),
        pytest.param("**Статус:** KNOWN\n---", id="setext-h2-not-valid-status"),
    ],
)
def test_section_statuses_invalid_record(tmp_path, section_body):
    """Нарушение одной области даёт FAIL с её номером и названием."""

    create_brief_with_section_statuses(tmp_path, section_bodies={4: section_body})
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    if section_body.endswith("\n---"):
        # Setext H2 изменяет последовательность H2, поэтому STR-006 не может пройти.
        assert "STR-006" in result["message"]
    else:
        assert "Раздел 4. Бизнес-цели:" in result["message"]
        assert "Раздел 5." not in result["message"]


def test_section_statuses_aggregate_all_violations(tmp_path):
    """Не останавливается на первой ошибке, включая последний обязательный H2."""

    create_brief_with_section_statuses(
        tmp_path,
        section_bodies={
            1: "",
            4: "Текст\n\n**Статус:** KNOWN",
            7: "**Статус:** INVALID",
            14: VALID_SECTION_STATUS_LINE + "\n\n**Статус:** UNKNOWN",
        },
        notes="**Статус:** INVALID",
    )
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    message = result["message"]
    expected = ["Раздел 1.", "Раздел 4.", "Раздел 7.", "Раздел 14."]
    assert all(section in message for section in expected)
    assert [message.index(section) for section in expected] == sorted(message.index(section) for section in expected)
    assert "нет статуса" in message
    assert "первую непустую строку" in message
    assert "некорректный статус" in message
    assert "повторные записи" in message
    assert "Раздел 15." not in message


def test_section_statuses_all_missing(tmp_path):
    """Отсутствие статусов во всех областях диагностируется полностью."""

    create_brief_with_section_statuses(tmp_path, section_bodies={number: "" for number in range(1, 15)})
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    assert all(f"Раздел {number}." in result["message"] for number in range(1, 15))


def test_section_statuses_missing_brief(tmp_path):
    """Непосредственный вызов без файла возвращает контролируемый FAIL."""

    assert_result(check_primary_document_section_statuses(tmp_path), "PBIQG-STR-007", "FAIL")


def test_section_statuses_missing_front_matter(tmp_path):
    """Невозможно выделить Markdown, если обязательный front matter отсутствует."""

    write_primary_document(tmp_path, VALID_H1)
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    assert "Заголовок YAML" in result["message"]


def test_section_statuses_parser_error(tmp_path, monkeypatch):
    """Исключение Markdown-парсера возвращается в диагностике."""

    create_brief_with_section_statuses(tmp_path)
    mock_markdown_parser_failure(monkeypatch)
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    assert "Simulated parser failure" in result["message"]


def test_section_statuses_unidentifiable_sections(tmp_path):
    """Отсутствие обязательных H2 не маскируется под PASS при прямом вызове."""

    create_primary_document(tmp_path, "\n\n".join([VALID_H1, REQUIRED_H2[0], VALID_SECTION_STATUS_LINE]))
    result = check_primary_document_section_statuses(tmp_path)
    assert_result(result, "PBIQG-STR-007", "FAIL")
    assert "STR-006" in result["message"]


def test_all_seven_checks_on_one_brief(tmp_path):
    """Подтверждает совместимость STR-007 с шестью ранее реализованными проверками."""

    material = tmp_path / "concept.md"
    material.write_text("# Концепция", encoding="utf-8")
    brief = create_brief_with_section_statuses(
        tmp_path, section_bodies={14: VALID_SECTION_STATUS_LINE + "\n\n[Материал](concept.md)"}
    )
    original = brief.read_bytes()
    checks = [
        (check_primary_document, "PBIQG-STR-001"),
        (check_primary_document_readable, "PBIQG-STR-002"),
        (check_primary_document_markdown_parse, "PBIQG-STR-004"),
        (check_supplementary_materials, "PBIQG-STR-003"),
        (check_primary_document_title, "PBIQG-STR-005"),
        (check_primary_document_sections, "PBIQG-STR-006"),
        (check_primary_document_section_statuses, "PBIQG-STR-007"),
    ]
    for check, check_id in checks:
        material_check = check_id == "PBIQG-STR-003"
        result = check(tmp_path)
        assert_result(result, check_id, "PASS", material_check=material_check)
        if material_check:
            assert result["unavailable"] == []
    assert brief.read_bytes() == original


# ---------------------------------------------------------------------------
# PBIQG-STR-008 — Тесты проверки внутренней структуры тематических областей
# ---------------------------------------------------------------------------

def valid_area_body(status="KNOWN", *, content="Текст области.", questions=None):
    """Формирует структуру области по независимому тестовому эталону."""

    parts = [
        f"**Статус:** {status}",
        f"### Содержание\n\n{content}",
        "### Источники\n\n- Интервью с сотрудником",
    ]
    if status == "UNKNOWN":
        parts.append("### Обоснование UNKNOWN\n\nСведения предстоит собрать.")
    elif status == "NOT_APPLICABLE":
        parts.append("### Обоснование NOT_APPLICABLE\n\nОбласть неприменима.")
    if questions is not None:
        parts.append(f"### Открытые вопросы\n\n{questions}")
    return "\n\n".join(parts)


def create_brief_with_subsections(project_root, *, section_bodies=None, notes=None, yaml_text=VALID_YAML):
    """Создаёт 14 корректных областей и заменяет только указанные тестом тела."""

    bodies = {number: valid_area_body() for number in range(1, 15)}
    bodies.update(section_bodies or {})
    return create_brief_with_section_statuses(
        project_root, section_bodies=bodies, notes=notes, yaml_text=yaml_text
    )


@pytest.mark.parametrize("status", ["KNOWN", "PARTIALLY_KNOWN", "UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"])
@pytest.mark.parametrize("questions", [None, "- Что уточнить?"], ids=["without-questions", "with-questions"])
def test_section_structure_all_statuses(tmp_path, status, questions):
    """Все пять статусов имеют допустимую структуру с вопросами или без них."""

    create_brief_with_subsections(
        tmp_path, section_bodies={number: valid_area_body(status, questions=questions) for number in range(1, 15)}
    )
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


@pytest.mark.parametrize("status", ["UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"])
def test_section_structure_empty_content_allowed(tmp_path, status):
    """Для трёх согласованных статусов Содержание может быть пустым."""

    create_brief_with_subsections(tmp_path, section_bodies={4: valid_area_body(status, content="")})
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("Обычный абзац.", id="paragraph"),
        pytest.param("- Сведения", id="bullet-list"),
        pytest.param("[Материал](concept.md)", id="link"),
        pytest.param("![Схема](concept.png)", id="image"),
        pytest.param("[](concept.md)", id="link-address-only"),
        pytest.param("![](concept.png)", id="image-address-only"),
        pytest.param("#### Подробности\n\n##### Деталь\n\n###### Уточнение\n\nТекст.", id="deep-headings"),
    ],
)
def test_section_structure_formal_content(tmp_path, content):
    """Текст, списки, ссылки и изображения в свободном подразделе допустимы."""

    create_brief_with_subsections(tmp_path, section_bodies={4: valid_area_body(content=content)})
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


def test_section_structure_additional_subsections(tmp_path):
    """Свободные H3 допустимы после стандартных; H4–H6 — внутри свободной части."""

    body = valid_area_body("UNKNOWN", questions="- Что известно?")
    body += "\n\n### Дополнительно\n\n#### Деталь\n\nТекст.\n\n### Дополнительно"
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


@pytest.mark.parametrize(
    "notes",
    [pytest.param("", id="empty"), pytest.param("Свободный текст\n\n- Заметка", id="free-text")],
)
def test_section_structure_notes_allowed(tmp_path, notes):
    """Раздел 15 не требует статуса и стандартных подразделов."""

    create_brief_with_subsections(tmp_path, notes=notes)
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


def test_section_structure_metadata_ignored(tmp_path):
    """Посторонние H3 и статусы в summary не анализируются."""

    metadata = VALID_YAML.replace(
        'summary: "Описание контрольного продукта."',
        "summary: |-\n  ### Источники\n  ### Обоснование UNKNOWN\n  **Статус:** INVALID",
    )
    create_brief_with_subsections(tmp_path, yaml_text=metadata)
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


def test_section_structure_nested_bullet_lists(tmp_path):
    """Маркированные списки допускают вложенные непустые пункты."""

    body = valid_area_body(questions="- Вопрос\n    - Уточнение")
    body = body.replace("- Интервью с сотрудником", "- [Источник](concept.md)\n    + ![Схема](concept.png)")
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "PASS")


@pytest.mark.parametrize("status", ["KNOWN", "PARTIALLY_KNOWN"])
@pytest.mark.parametrize(
    "content", ["", "#### Заголовок без текста", "#### Раздел\n\n##### Деталь", "[]()", "![]()", "&#32;"]
)
def test_section_structure_required_content_empty(tmp_path, status, content):
    """Пустая область или одни заголовки не считаются заполненным Содержанием."""

    create_brief_with_subsections(tmp_path, section_bodies={4: valid_area_body(status, content=content)})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Раздел 4. Бизнес-цели:" in result["message"]
    assert "пустой обязательный H3 'Содержание'" in result["message"]


@pytest.mark.parametrize("heading", ["Содержание", "Источники"])
@pytest.mark.parametrize("status", ["KNOWN", "PARTIALLY_KNOWN", "UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"])
def test_section_structure_missing_mandatory_heading(tmp_path, heading, status):
    """Содержание и Источники обязательны независимо от статуса."""

    body = valid_area_body(status).replace(f"### {heading}\n", f"### Иной {heading}\n")
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert f"отсутствует обязательный H3 '{heading}'" in result["message"]


@pytest.mark.parametrize(
    ("status", "justification", "text"),
    [
        ("UNKNOWN", "Обоснование UNKNOWN", "Сведения предстоит собрать."),
        ("NOT_APPLICABLE", "Обоснование NOT_APPLICABLE", "Область неприменима."),
    ],
)
@pytest.mark.parametrize("change", ["missing", "empty", "heading-only", "duplicate", "misplaced"])
def test_section_structure_required_justification(tmp_path, status, justification, text, change):
    """Условное обоснование обязательно, непусто, уникально и стоит после Источников."""

    body = valid_area_body(status, questions="- Вопрос?")
    original = f"### {justification}\n\n{text}"
    if change == "missing":
        body = body.replace(original, "")
    elif change == "empty":
        body = body.replace(original, f"### {justification}")
    elif change == "heading-only":
        body = body.replace(original, f"### {justification}\n\n#### Пустая деталь")
    elif change == "duplicate":
        body = body.replace(original, original + "\n\n" + original)
    else:
        body = body.replace(original, "").rstrip() + "\n\n" + original
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Раздел 4. Бизнес-цели:" in result["message"]
    if change != "misplaced":
        assert justification in result["message"]
    else:
        assert "нарушен порядок" in result["message"]


@pytest.mark.parametrize(
    ("status", "forbidden"),
    [
        ("KNOWN", "Обоснование UNKNOWN"),
        ("KNOWN", "Обоснование NOT_APPLICABLE"),
        ("PARTIALLY_KNOWN", "Обоснование UNKNOWN"),
        ("PARTIALLY_KNOWN", "Обоснование NOT_APPLICABLE"),
        ("UNANSWERED", "Обоснование UNKNOWN"),
        ("UNANSWERED", "Обоснование NOT_APPLICABLE"),
        ("UNKNOWN", "Обоснование NOT_APPLICABLE"),
        ("NOT_APPLICABLE", "Обоснование UNKNOWN"),
    ],
)
def test_section_structure_forbidden_justifications(tmp_path, status, forbidden):
    """Запрещённые обоснования, включая наличие одновременно обоих видов, отклоняются."""

    body = valid_area_body(status) + f"\n\n### {forbidden}\n\nЛишнее обоснование."
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert f"H3 '{forbidden}' запрещён" in result["message"]


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ("### Содержание\n\nТекст.", "повторяется зарезервированный H3 'Содержание'"),
        ("### Источники\n\n- Ещё источник", "повторяется зарезервированный H3 'Источники'"),
        ("### Открытые вопросы\n\n- Ещё вопрос?", "повторяется зарезервированный H3 'Открытые вопросы'"),
    ],
)
def test_section_structure_duplicate_reserved(tmp_path, extra, reason):
    """Повторные зарезервированные H3 приводят к FAIL."""

    body = valid_area_body(questions="- Вопрос?") + "\n\n" + extra
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert reason in result["message"]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            "**Статус:** KNOWN\n\n### Источники\n\n- Источник\n\n### Содержание\n\nТекст.",
            "нарушен порядок зарезервированных H3",
        ),
        (
            "**Статус:** KNOWN\n\n### Дополнительно\n\nТекст.\n\n"
            "### Содержание\n\nТекст.\n\n### Источники\n\n- Источник",
            "дополнительный H3 должен идти после",
        ),
        (
            "**Статус:** KNOWN\n\n### Содержание\n\nТекст.\n\n### Дополнительно\n\n"
            "### Источники\n\n- Источник",
            "дополнительный H3 должен идти после",
        ),
        (
            "**Статус:** KNOWN\n\n> ### Содержание\n> Текст.\n\n### Источники\n\n- Источник",
            "отсутствует обязательный H3 'Содержание'",
        ),
        (
            "**Статус:** KNOWN\n\n- ### Содержание\n  Текст.\n\n### Источники\n\n- Источник",
            "отсутствует обязательный H3 'Содержание'",
        ),
        (
            "**Статус:** KNOWN\n\n#### Посторонний заголовок\n\n"
            "### Содержание\n\nТекст.\n\n### Источники\n\n- Источник",
            "H4–H6 допускаются только внутри",
        ),
        ("**Статус:** KNOWN", "отсутствует обязательный H3 'Содержание'"),
    ],
)
def test_section_structure_heading_order_and_level(tmp_path, body, reason):
    """Проверяет порядок, точные зарезервированные H3 и уровень заголовков."""

    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert reason in result["message"]


@pytest.mark.parametrize("subsection", ["Источники", "Открытые вопросы"])
@pytest.mark.parametrize(
    "invalid_list",
    [
        pytest.param("", id="empty"),
        pytest.param("Текст без списка.", id="unstructured"),
        pytest.param("1. Пункт", id="ordered"),
        pytest.param("-", id="empty-item"),
        pytest.param("- []()", id="empty-link"),
        pytest.param("- ![]()", id="empty-image"),
        pytest.param("- &#32;", id="whitespace-entity"),
        pytest.param("- Первый\n-", id="partly-empty"),
        pytest.param("- Первый\n    1. Нумерованный", id="nested-ordered"),
        pytest.param("- Первый\n    -", id="nested-empty"),
        pytest.param("-\n    - Вложенный", id="parent-without-content"),
        pytest.param("- Пункт\n\nПосторонний абзац.", id="text-after"),
        pytest.param("Перед списком текст.\n\n- Пункт", id="text-before"),
        pytest.param("#### Заголовок\n\n- Пункт", id="heading-in-list-subsection"),
        pytest.param("> - Пункт в цитате", id="nested-only"),
    ],
)
def test_section_structure_invalid_bullet_lists(tmp_path, subsection, invalid_list):
    """Источники и вопросы должны содержать только непустые маркированные списки."""

    body = valid_area_body(questions="- Вопрос?")
    if subsection == "Источники":
        body = body.replace("- Интервью с сотрудником", invalid_list)
    else:
        body = body.replace("- Вопрос?", invalid_list)
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert f"H3 '{subsection}' должен содержать только непустые пункты маркированного списка" in result["message"]


@pytest.mark.parametrize("notes", ["### Заголовок", "#### Заголовок", "##### Заголовок", "###### Заголовок", "> ### Вложенный"])
def test_section_structure_notes_forbid_subsections(tmp_path, notes):
    """Любой распознанный H3–H6 в разделе 15 приводит к FAIL."""

    create_brief_with_subsections(tmp_path, notes=notes)
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Раздел 15." in result["message"]


def test_section_structure_aggregate_violations(tmp_path):
    """Диагностика содержит все ошибочные области, включая свободные заметки."""

    create_brief_with_subsections(
        tmp_path,
        section_bodies={
            1: valid_area_body(content=""),
            4: valid_area_body().replace("### Источники", "### Ссылки"),
            7: valid_area_body("UNKNOWN").replace("### Обоснование UNKNOWN", "### Дополнение"),
            14: valid_area_body(questions="Текст без списка"),
        },
        notes="### Запрещённый подраздел",
    )
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    sections = [f"Раздел {number}." for number in (1, 4, 7, 14, 15)]
    assert all(section in result["message"] for section in sections)
    positions = [result["message"].index(section) for section in sections]
    assert positions == sorted(positions)
    assert "Раздел 2." not in result["message"]


def test_section_structure_preamble_not_content(tmp_path):
    """Текст до первого H3 или в соседнем H3 не заполняет пустое Содержание."""

    body = valid_area_body(content="").replace(
        "### Содержание", "Текст вне подраздела.\n\n### Содержание"
    )
    create_brief_with_subsections(tmp_path, section_bodies={4: body})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "пустой обязательный H3 'Содержание'" in result["message"]


def test_section_structure_missing_brief(tmp_path):
    """Отсутствующий документ при прямом вызове возвращает FAIL."""

    assert_result(check_primary_document_section_structure(tmp_path), "PBIQG-STR-008", "FAIL")


def test_section_structure_missing_front_matter(tmp_path):
    """Невозможность выделения Markdown-части возвращает FAIL."""

    write_primary_document(tmp_path, VALID_H1)
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Заголовок YAML" in result["message"]


def test_section_structure_parser_error(tmp_path, monkeypatch):
    """Исключение в Markdown-парсере не выходит из проверки."""

    create_brief_with_subsections(tmp_path)
    mock_markdown_parser_failure(monkeypatch)
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Simulated parser failure" in result["message"]


def test_section_structure_missing_h2(tmp_path):
    """При прямом вызове неполный набор H2 не считается успешной проверкой."""

    create_primary_document(tmp_path, "\n\n".join([VALID_H1, REQUIRED_H2[0], valid_area_body()]))
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "STR-006" in result["message"]


def test_section_structure_invalid_initial_status(tmp_path):
    """Без допустимого статуса невозможно определить условные подразделы."""

    create_brief_with_subsections(tmp_path, section_bodies={4: valid_area_body("INVALID")})
    result = check_primary_document_section_structure(tmp_path)
    assert_result(result, "PBIQG-STR-008", "FAIL")
    assert "Раздел 4." in result["message"]
    assert "STR-007" in result["message"]


def test_all_eight_checks_on_one_brief(tmp_path):
    """Подтверждает совместимость восьми проверок и неизменность исходного брифа."""

    (tmp_path / "concept.md").write_text("# Концепция", encoding="utf-8")
    brief = create_brief_with_subsections(
        tmp_path,
        section_bodies={
            4: valid_area_body("PARTIALLY_KNOWN", questions="- Что уточнить?"),
            7: valid_area_body("UNKNOWN", content=""),
            11: valid_area_body("UNANSWERED", content=""),
            14: valid_area_body("NOT_APPLICABLE").replace(
                "- Интервью с сотрудником", "- [Дополнительный материал](concept.md)"
            ),
        },
        notes="Свободные заметки",
    )
    original = brief.read_bytes()
    checks = [
        (check_primary_document, "PBIQG-STR-001"),
        (check_primary_document_readable, "PBIQG-STR-002"),
        (check_primary_document_markdown_parse, "PBIQG-STR-004"),
        (check_supplementary_materials, "PBIQG-STR-003"),
        (check_primary_document_title, "PBIQG-STR-005"),
        (check_primary_document_sections, "PBIQG-STR-006"),
        (check_primary_document_section_statuses, "PBIQG-STR-007"),
        (check_primary_document_section_structure, "PBIQG-STR-008"),
    ]
    for check, check_id in checks:
        material_check = check_id == "PBIQG-STR-003"
        result = check(tmp_path)
        assert_result(result, check_id, "PASS", material_check=material_check)
        if material_check:
            assert result["unavailable"] == []
    assert brief.read_bytes() == original


# ---------------------------------------------------------------------------
# Общие тесты обработки отсутствующих входных данных
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("check", "check_id", "material_check"),
    [
        (check_supplementary_materials, "PBIQG-STR-003", True),
        (check_primary_document_markdown_parse, "PBIQG-STR-004", False),
        (check_primary_document_title, "PBIQG-STR-005", False),
        (check_primary_document_sections, "PBIQG-STR-006", False),
    ],
)
def test_dependent_checks_missing_brief(tmp_path, check, check_id, material_check):
    """Прямые вызовы проверок не выбрасывают исключение без файла."""

    result = check(tmp_path)
    assert_result(result, check_id, "FAIL", material_check=material_check)
    if material_check:
        assert result["unavailable"] == []


def test_all_six_checks_on_one_brief(tmp_path):
    """Проверяет совместимость шести функций на одном неизменяемом брифе."""

    material = tmp_path / "concept.md"
    material.write_text("# Концепция", encoding="utf-8")
    brief = create_primary_document(
        tmp_path,
        "\n\n".join([VALID_H1, *REQUIRED_H2, "[Дополнительный материал](concept.md)"]),
    )
    original = brief.read_bytes()

    # STR-004 предшествует зависимым от выделения Markdown проверкам.
    checks = [
        (check_primary_document, "PBIQG-STR-001"),
        (check_primary_document_readable, "PBIQG-STR-002"),
        (check_primary_document_markdown_parse, "PBIQG-STR-004"),
        (check_supplementary_materials, "PBIQG-STR-003"),
        (check_primary_document_title, "PBIQG-STR-005"),
        (check_primary_document_sections, "PBIQG-STR-006"),
    ]
    for check, check_id in checks:
        material_check = check_id == "PBIQG-STR-003"
        result = check(tmp_path)
        assert_result(result, check_id, "PASS", material_check=material_check)
        if material_check:
            assert result["unavailable"] == []
    assert brief.read_bytes() == original
