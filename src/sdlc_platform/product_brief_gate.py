from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

# Постоянные идентификаторы проверок Product Brief Input Quality Gate.
STR_001 = "PBIQG-STR-001"
STR_002 = "PBIQG-STR-002"
STR_003 = "PBIQG-STR-003"
STR_004 = "PBIQG-STR-004"
STR_005 = "PBIQG-STR-005"
STR_006 = "PBIQG-STR-006"


PRIMARY_DOCUMENT_TITLE = "Бизнес-бриф продукта"


REQUIRED_SECTIONS = (
    "1. Общая информация о продукте",
    "2. Бизнес-проблема / возможность",
    "3. Видение продукта",
    "4. Бизнес-цели",
    "5. Критерии успеха",
    "6. Заинтересованные стороны и пользователи",
    "7. Бизнес-контекст и процессы",
    "8. Возможности продукта",
    "9. Бизнес-правила и терминология",
    "10. Ограничения",
    "11. Предположения и зависимости",
    "12. Риски и опасения",
    "13. Приоритеты и границы первой версии",
    "14. Исходные материалы и дополнительные сведения",
)
OPTIONAL_SECTION = "15. Свободные заметки сотрудника"


# Относительный путь к основному бизнес-брифу внутри проекта.
PRIMARY_DOCUMENT_PATH = Path("docs/common/business-brief.md")


# Допустимые форматы дополнительных материалов в MVP.
SUPPORTED_MATERIAL_FORMATS = {".md", ".png"}


def check_primary_document(project_root: Path) -> dict:
    """Проверяет наличие основного бизнес-брифа."""

    # Формируем полный путь к основному документу.
    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    if not brief_path.is_file():
        return {
            "check_id": STR_001,
            "status": "FAIL",
            "message": "Primary business brief does not exist.",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_001,
        "status": "PASS",
        "message": "Primary business brief exists.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }

def check_primary_document_readable(project_root: Path) -> dict:
    """Проверяет возможность чтения основного бизнес-брифа в UTF-8."""

    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    try:
        # Читаем документ в UTF-8, чтобы обнаружить ошибки кодировки.
        brief_path.read_text(encoding="utf-8")

    except UnicodeDecodeError:
        return {
            "check_id": STR_002,
            "status": "FAIL",
            "message": "Primary business brief is not valid UTF-8.",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    except OSError as error:
        return {
            "check_id": STR_002,
            "status": "FAIL",
            "message": f"Primary business brief cannot be read: {error}",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_002,
        "status": "PASS",
        "message": "Primary business brief is readable as UTF-8.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }

def check_primary_document_markdown_parse(project_root: Path) -> dict:
    """Проверяет возможность разбора основного бизнес-брифа как Markdown."""

    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    try:
        # Читаем документ и передаём его Markdown-парсеру.
        markdown_text = brief_path.read_text(encoding="utf-8")
        MarkdownIt().parse(markdown_text)

    except Exception as error:
        return {
            "check_id": STR_004,
            "status": "FAIL",
            "message": f"Primary business brief cannot be parsed as Markdown: {error}",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_004,
        "status": "PASS",
        "message": "Primary business brief was parsed successfully as Markdown.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }

def check_primary_document_title(project_root: Path) -> dict:
    """Проверяет наличие единственного обязательного заголовка H1."""

    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    try:
        # Читаем документ и разбираем его как Markdown.
        markdown_text = brief_path.read_text(encoding="utf-8")
        tokens = MarkdownIt().parse(markdown_text)

    except Exception as error:
        return {
            "check_id": STR_005,
            "status": "FAIL",
            "message": f"Primary business brief title cannot be checked: {error}",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    # Собираем текст всех заголовков первого уровня.
    h1_titles = []

    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h1":
            inline_token = tokens[index + 1]

            if inline_token.type == "inline":
                h1_titles.append(inline_token.content)

    # Проверяем, что H1 ровно один и его текст соответствует эталону.
    if h1_titles != [PRIMARY_DOCUMENT_TITLE]:
        return {
            "check_id": STR_005,
            "status": "FAIL",
            "message": (
                "Primary business brief must contain exactly one H1 "
                f"with the title '{PRIMARY_DOCUMENT_TITLE}'. "
                f"Found: {h1_titles}"
            ),
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_005,
        "status": "PASS",
        "message": "Primary business brief has the required H1 title.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }


def check_primary_document_sections(project_root: Path) -> dict:
    """Проверяет состав, порядок и уровень вложенности разделов H2."""

    brief_path = project_root / PRIMARY_DOCUMENT_PATH
    result = {
        "check_id": STR_006,
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL",
    }

    try:
        tokens = MarkdownIt().parse(brief_path.read_text(encoding="utf-8"))
    except Exception as error:
        return {**result, "message": f"Primary business brief sections cannot be checked: {error}"}

    sections = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.tag != "h2":
            continue

        title = tokens[index + 1].content
        if token.level != 0:
            return {**result, "message": f"Nested H2 is not allowed: {title}"}
        sections.append(title)

    # Сравнение всей последовательности сохраняет порядок и выявляет повторы.
    if tuple(sections) not in (REQUIRED_SECTIONS, REQUIRED_SECTIONS + (OPTIONAL_SECTION,)):
        return {
            **result,
            "message": (
                f"Expected H2 sections: {list(REQUIRED_SECTIONS)}. "
                f"Optional final H2: {OPTIONAL_SECTION}. Found: {sections}"
            ),
        }

    return {**result, "status": "PASS", "message": "Primary business brief has the required H2 sections."}


def check_supplementary_materials(project_root: Path) -> dict:
    """Проверяет доступность локальных дополнительных материалов."""

    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    # Читаем основной бриф: именно из него извлекаются ссылки
    # на дополнительные материалы.
    try:
        markdown_text = brief_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return {
            "check_id": STR_003,
            "status": "FAIL",
            "message": f"Cannot read primary business brief: {error}",
            "unavailable": [],
        }

    # MarkdownIt распознаёт ссылки и изображения, не затрагивая
    # текст внутри блоков кода и другие обычные конструкции Markdown.
    tokens = MarkdownIt().parse(markdown_text)

    material_links = []

    for token in tokens:
        if token.type != "inline":
            continue

        for child in token.children or []:
            # Обычная ссылка: [текст](path/to/file.md).
            if child.type == "link_open":
                material_links.append(child.attrs.get("href", ""))

            # Изображение: ![описание](path/to/image.png).
            elif child.type == "image":
                material_links.append(child.attrs.get("src", ""))

    # Убираем пустые и повторяющиеся ссылки, сохраняя исходный порядок.
    material_links = list(dict.fromkeys(link for link in material_links if link))

    unavailable = []

    for link in material_links:
        parsed_link = urlsplit(link)

        # Внешние ссылки не являются материалами проектного репозитория.
        if parsed_link.scheme or parsed_link.netloc:
            continue

        # У ссылки может быть якорь или query-параметры.
        # Для поиска файла используем только путь.
        relative_path = Path(unquote(parsed_link.path))

        # Ссылки без пути, например только на якорь документа,
        # не обозначают отдельный дополнительный материал.
        if not parsed_link.path:
            continue

        # Проверяем, что ссылка ведёт на поддерживаемый формат.
        if relative_path.suffix.lower() not in SUPPORTED_MATERIAL_FORMATS:
            unavailable.append(link)
            continue

        # Относительные ссылки разрешаются от корня проекта.
        material_path = (project_root / relative_path).resolve()

        # Защитная проверка границ проекта.
        # Подробная проверка безопасности путей относится к STR-004.
        try:
            material_path.relative_to(project_root.resolve())
        except ValueError:
            unavailable.append(link)
            continue

        try:
            # Проверяем существование файла и возможность его чтения.
            if not material_path.is_file():
                unavailable.append(link)
                continue

            material_path.read_bytes()

        except OSError:
            unavailable.append(link)

    return {
        "check_id": STR_003,
        "status": "FAIL" if unavailable else "PASS",
        "message": (
            "Some supplementary materials are unavailable."
            if unavailable
            else "All supplementary materials are available."
        ),
        "unavailable": unavailable,
    }
