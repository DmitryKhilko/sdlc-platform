"""Модульные тесты структурных проверок PBIQG (STR-001–STR-006)."""

from textwrap import dedent

import pytest

from sdlc_platform.features.pbiqg.structural_checks import (
    check_primary_document,
    check_primary_document_markdown_parse,
    check_primary_document_readable,
    check_primary_document_sections,
    check_primary_document_title,
    check_supplementary_materials,
)


def create_primary_document(project_root, content):
    """Создаёт тестовый бриф по установленному пути и возвращает путь к файлу."""

    brief = project_root / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True, exist_ok=True)

    # Удаляем общие отступы многострочной строки,
    # чтобы Markdown-парсер получал корректный Markdown.
    brief.write_text(dedent(content).strip(), encoding="utf-8")

    return brief


# ---------------------------------------------------------------------------
# PBIQG-STR-001 — Тесты проверки наличия основного бизнес-брифа
# ---------------------------------------------------------------------------

def test_primary_document_exists(tmp_path):
    """Подтверждает PASS при наличии основного файла."""

    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    result = check_primary_document(tmp_path)

    assert result["check_id"] == "PBIQG-STR-001"
    assert result["status"] == "PASS"


def test_primary_document_missing(tmp_path):
    """Подтверждает FAIL при отсутствии основного файла."""

    result = check_primary_document(tmp_path)

    assert result["check_id"] == "PBIQG-STR-001"
    assert result["status"] == "FAIL"


# ---------------------------------------------------------------------------
# PBIQG-STR-002 — Тесты проверки читаемости основного бизнес-брифа
# ---------------------------------------------------------------------------

def test_primary_document_readable(tmp_path):
    """Подтверждает PASS для читаемого UTF-8."""

    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    result = check_primary_document_readable(tmp_path)

    assert result["check_id"] == "PBIQG-STR-002"
    assert result["status"] == "PASS"


def test_primary_document_invalid_encoding(tmp_path):
    """Ожидает FAIL при недопустимой последовательности байтов UTF-8."""

    brief = tmp_path / "docs" / "common" / "business-brief.md"
    brief.parent.mkdir(parents=True)
    brief.write_bytes(b"\xff\xfe\xfa")

    result = check_primary_document_readable(tmp_path)

    assert result["check_id"] == "PBIQG-STR-002"
    assert result["status"] == "FAIL"


# ---------------------------------------------------------------------------
# PBIQG-STR-003 — Тесты проверки доступности дополнительных материалов
# ---------------------------------------------------------------------------

def test_supplementary_markdown_and_image_available(tmp_path):
    """Проверяет допуск существующих локальных файлов Markdown и PNG."""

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
    """Проверяет диагностику отсутствующего локального материала."""

    create_primary_document(
        tmp_path,
        "[Дополнительный документ](docs/common/concept.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.md"]


def test_unsupported_supplementary_material_format(tmp_path):
    """Проверяет отказ для неподдерживаемого расширения файла."""

    create_primary_document(
        tmp_path,
        "[Документ](docs/common/concept.pdf)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.pdf"]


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
        [Документ](docs/common/concept.md)
        [Повторная ссылка](docs/common/concept.md)
        """,
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["docs/common/concept.md"]


def test_material_outside_project_is_not_accessed(tmp_path):
    """Проверяет результат FAIL для ссылки за пределы репозитория."""

    create_primary_document(
        tmp_path,
        "[Внешний файл](../external.md)",
    )

    result = check_supplementary_materials(tmp_path)

    assert result["status"] == "FAIL"
    assert result["unavailable"] == ["../external.md"]


# ---------------------------------------------------------------------------
# PBIQG-STR-004 — Тесты проверки возможности разбора Markdown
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

    assert result["check_id"] == "PBIQG-STR-004"
    assert result["status"] == "PASS"


def test_primary_document_markdown_parse_error(tmp_path, monkeypatch):
    """Проверяет возврат FAIL и диагностики при исключении парсера."""

    create_primary_document(tmp_path, "# Бизнес-бриф продукта")

    # Имитируем критический сбой Markdown-парсера.
    class FailingMarkdownParser:
        def parse(self, markdown_text):
            """Имитирует технический отказ Markdown-парсера."""

            raise RuntimeError("Simulated parser failure")

    monkeypatch.setattr(
        "sdlc_platform.features.pbiqg.structural_checks.MarkdownIt",
        FailingMarkdownParser,
    )

    result = check_primary_document_markdown_parse(tmp_path)

    assert result["check_id"] == "PBIQG-STR-004"
    assert result["status"] == "FAIL"
    assert "Simulated parser failure" in result["message"]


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

    assert result["check_id"] == "PBIQG-STR-005"
    assert result["status"] == "PASS"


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

    assert result["check_id"] == "PBIQG-STR-006"
    assert result["status"] == status
    assert result["path"] == "docs/common/business-brief.md"
    if "> ## 5. Критерии успеха" in headings:
        assert "Nested H2" in result["message"]
        assert "5. Критерии успеха" in result["message"]
    elif status == "FAIL":
        assert "Optional final H2: 15. Свободные заметки сотрудника" in result["message"]
        assert f"Found: {[heading[3:] for heading in headings]}" in result["message"]
