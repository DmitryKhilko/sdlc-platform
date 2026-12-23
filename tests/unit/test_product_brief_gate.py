from textwrap import dedent

import pytest

from sdlc_platform.product_brief_gate import (
    check_primary_document,
    check_primary_document_markdown_parse,
    check_primary_document_readable,
    check_primary_document_sections,
    check_primary_document_title,
    check_supplementary_materials,
)


def create_primary_document(project_root, content):
    """Создаёт основной бизнес-бриф во временном проекте."""

    brief = project_root / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True, exist_ok=True)

    # Удаляем общие отступы многострочной строки,
    # чтобы Markdown-парсер получал корректный Markdown.
    brief.write_text(dedent(content).strip(), encoding="utf-8")

    return brief

# STR-001: проверка наличия основного бизнес-брифа.

def test_primary_document_exists(tmp_path):
    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    result = check_primary_document(tmp_path)

    assert result["check_id"] == "PBIQG-STR-001"
    assert result["status"] == "PASS"


def test_primary_document_missing(tmp_path):
    result = check_primary_document(tmp_path)

    assert result["check_id"] == "PBIQG-STR-001"
    assert result["status"] == "FAIL"


# STR-002: проверка кодировки и возможности чтения основного брифа.

def test_primary_document_readable(tmp_path):
    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    result = check_primary_document_readable(tmp_path)

    assert result["check_id"] == "PBIQG-STR-002"
    assert result["status"] == "PASS"


def test_primary_document_invalid_encoding(tmp_path):
    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_bytes(b"\xff\xfe\xfa")

    result = check_primary_document_readable(tmp_path)

    assert result["check_id"] == "PBIQG-STR-002"
    assert result["status"] == "FAIL"


# STR-003: проверка доступности дополнительных материалов.

def test_supplementary_markdown_and_image_available(tmp_path):
    # Создаём основной бриф со ссылками на два дополнительных материала.
    create_primary_document(
        tmp_path,
        """
        [Дополнительный документ](docs/common/concept.md)

        ![Схема](docs/common/architecture.png)
        """,
    )

    # Создаём материалы, на которые ссылается бриф.
    materials_dir = tmp_path / "docs/common"
    materials_dir.mkdir(exist_ok=True)

    (materials_dir / "concept.md").write_text(
        "# Концепция",
        encoding="utf-8",
    )
    (materials_dir / "architecture.png").write_bytes(b"PNG test data")

    result = check_supplementary_materials(tmp_path)

    assert result["check_id"] == "PBIQG-STR-003"
    assert result["status"] == "PASS"
    assert result["unavailable"] == []


def test_supplementary_material_missing(tmp_path):
    create_primary_document(
        tmp_path,
        "[Дополнительный документ](docs/common/concept.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.md"]


def test_unsupported_supplementary_material_format(tmp_path):
    create_primary_document(
        tmp_path,
        "[Документ](docs/common/concept.pdf)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.pdf"]


def test_external_links_are_ignored(tmp_path):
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
    create_primary_document(
        tmp_path,
        """
        [Документ](docs/common/concept.md)
        [Повторная ссылка](docs/common/concept.md)
        """,
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.md"]


def test_material_outside_project_is_not_accessed(tmp_path):
    create_primary_document(
        tmp_path,
        "[Внешний файл](../external.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["../external.md"]

# STR-004: проверка возможности разбора Markdown.

def test_primary_document_markdown_parse(tmp_path):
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

    assert result["check_id"] == "PBIQG-STR-004"
    assert result["status"] == "PASS"


def test_primary_document_markdown_parse_error(tmp_path, monkeypatch):
    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    # Имитируем критический сбой Markdown-парсера.
    class FailingMarkdownParser:
        def parse(self, markdown_text):
            raise RuntimeError("Simulated parser failure")

    monkeypatch.setattr(
        "sdlc_platform.product_brief_gate.MarkdownIt",
        FailingMarkdownParser,
    )

    result = check_primary_document_markdown_parse(tmp_path)

    assert result["check_id"] == "PBIQG-STR-004"
    assert result["status"] == "FAIL"
    assert "Simulated parser failure" in result["message"]


# STR-005: проверка обязательного заголовка документа.

def test_primary_document_title_valid(tmp_path):
    create_primary_document(
        tmp_path,
        """\
        # Бизнес-бриф продукта

        ## 1. Общая информация о продукте

        Текст раздела.
        """,
    )

    result = check_primary_document_title(tmp_path)

    assert result["check_id"] == "PBIQG-STR-005"
    assert result["status"] == "PASS"


def test_primary_document_title_missing(tmp_path):
    create_primary_document(
        tmp_path,
        "## 1. Общая информация о продукте",
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_title_wrong(tmp_path):
    create_primary_document(
        tmp_path,
        "# Неверное название",
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


def test_primary_document_title_duplicate(tmp_path):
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
    create_primary_document(
        tmp_path,
        """\
        # Бизнес-бриф продукта

        # Дополнительный заголовок
        """,
    )

    result = check_primary_document_title(tmp_path)

    assert result["status"] == "FAIL"


# STR-006: эталонные заголовки из спецификации бизнес-брифа.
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
    create_primary_document(tmp_path, "\n\n".join(["# Бизнес-бриф продукта", *headings]))

    result = check_primary_document_sections(tmp_path)

    assert result["check_id"] == "PBIQG-STR-006"
    assert result["status"] == status
    assert result["path"] == "docs/common/business-brief.md"
    if "> ## 5. Критерии успеха" in headings:
        assert "Nested H2" in result["message"]
        assert "5. Критерии успеха" in result["message"]
    elif status == "FAIL":
        assert "Optional final H2: 15. Свободные заметки сотрудника" in result["message"]
        assert f"Found: {[heading[3:] for heading in headings]}" in result["message"]
