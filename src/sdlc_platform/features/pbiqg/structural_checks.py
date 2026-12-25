"""Детерминированные структурные проверки продуктового бизнес-брифа (PBIQG).

Каждая функция принимает корень продуктового репозитория (project_root)
и возвращает результат со статусом, идентификатором и диагностикой.
Дополнительные поля результата определены паспортом конкретной проверки.
"""

from codecs import BOM_UTF8
from pathlib import Path
from urllib.parse import unquote, urlsplit
from uuid import UUID

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

# Постоянные идентификаторы проверок Product Brief Input Quality Gate.
STR_001 = "PBIQG-STR-001"
STR_002 = "PBIQG-STR-002"
STR_003 = "PBIQG-STR-003"
STR_004 = "PBIQG-STR-004"
STR_005 = "PBIQG-STR-005"
STR_006 = "PBIQG-STR-006"
STR_007 = "PBIQG-STR-007"
STR_008 = "PBIQG-STR-008"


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
PRIMARY_DOCUMENT_PATH = Path("docs/requirements/business-context/business-brief.md")


# Допустимые форматы дополнительных материалов в MVP.
SUPPORTED_MATERIAL_FORMATS = {".md", ".png"}

# Обязательные ключи YAML front matter продуктового брифа.
REQUIRED_METADATA_FIELDS = {"id", "title", "type", "status", "summary"}


# ---------------------------------------------------------------------------
# Общий механизм чтения и разбора бизнес-брифа
# ---------------------------------------------------------------------------

def _read_primary_document(project_root: Path) -> str:
    """Читает бриф строго в UTF-8 без BOM и приводит переводы строк к LF."""

    return _decode_markdown((project_root / PRIMARY_DOCUMENT_PATH).read_bytes(), primary=True)


def _decode_markdown(data: bytes, *, primary: bool = False) -> str:
    """Нормализует только переводы строк. Запрет BOM относится к основному брифу."""
    if primary and data.startswith(BOM_UTF8):
        raise ValueError("Основной бизнес-бриф содержит метку BOM в UTF-8.")
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def _read_brief_parts(project_root: Path) -> tuple[str, str]:
    """Читает бриф и выделяет его части для структурных проверок."""
    return _split_brief(_read_primary_document(project_root))


def _split_brief(text: str) -> tuple[str, str]:
    """Возвращает исходные YAML и Markdown без разделителей front matter.

    Проверяет только физические границы блока; валидность полей проверяет
    STR-004. Строки Markdown сохраняются без удаления пробелов.
    """

    lines = text.split("\n")
    if lines[0] != "---":
        raise ValueError("Заголовок YAML должен начинаться с '---' в первой строке.")
    try:
        closing_index = lines.index("---", 1)
    except ValueError:
        raise ValueError("Заголовок YAML не содержит закрывающий разделитель '---'.") from None
    return "\n".join(lines[1:closing_index]), "\n".join(lines[closing_index + 1:])


def _material_links(markdown: str) -> list[str]:
    """Извлекает уникальные адреса в порядке появления в Markdown брифа."""
    tokens = MarkdownIt().parse(markdown)
    # Из inline-токенов парсера извлекаются адреса ссылок и изображений.
    material_links = []

    for token in tokens:
        if token.type != "inline":
            continue

        for child in token.children or []:
            if child.type == "link_open":
                material_links.append(child.attrs.get("href", ""))

            elif child.type == "image":
                material_links.append(child.attrs.get("src", ""))

    # Убираем пустые и повторяющиеся ссылки, сохраняя исходный порядок.
    return list(dict.fromkeys(link for link in material_links if link))


def _resolve_source(project_root: Path, path: Path) -> Path:
    """Проверяет границу проекта после раскрытия ссылок и до чтения файла."""
    resolved = (project_root / path).resolve()
    if not resolved.is_relative_to(project_root.resolve()):
        raise ValueError("Источник находится за пределами репозитория")
    if not resolved.is_file():
        raise ValueError("Источник отсутствует или не является обычным файлом")
    return resolved


def _local_material(project_root: Path, link: str) -> tuple[Path, str] | None:
    """Для файловой ссылки возвращает разрешённый путь и расширение исходной ссылки."""
    parsed = urlsplit(link)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    path = Path(unquote(parsed.path))
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_MATERIAL_FORMATS:
        raise ValueError("Неподдерживаемый формат материала")
    return _resolve_source(project_root, path), suffix


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """Безопасный загрузчик PyYAML, запрещающий перезапись повторных ключей."""

    def construct_mapping(self, node, deep=False):
        """Создаёт mapping, отклоняя дубли до присвоения значения ключу."""

        if not isinstance(node, yaml.MappingNode):
            return super().construct_mapping(node, deep=deep)

        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ValueError(f"Повторяющийся ключ YAML: {key!r}")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _load_front_matter(yaml_text: str) -> dict:
    """Безопасно разбирает YAML и требует корневой mapping без повторов."""

    metadata = yaml.load(yaml_text, Loader=_UniqueKeySafeLoader)
    if not isinstance(metadata, dict):
        raise ValueError("Заголовок YAML должен быть отображением.")
    return metadata


def _validate_metadata(metadata: dict) -> None:
    """Проверяет ровно пять строковых полей и их формальные значения."""

    missing = REQUIRED_METADATA_FIELDS - metadata.keys()
    unknown = metadata.keys() - REQUIRED_METADATA_FIELDS
    if missing or unknown:
        raise ValueError(
            f"Некорректные поля YAML. Отсутствуют: {sorted(missing)}. "
            f"Неизвестные поля: {sorted(map(repr, unknown))}."
        )

    for field, value in metadata.items():
        if not isinstance(value, str):
            raise ValueError(f"Поле YAML '{field}' должно быть строкой.")

    try:
        identifier = UUID(metadata["id"])
    except ValueError:
        raise ValueError("Поле YAML 'id' должно содержать канонический UUIDv7 в нижнем регистре.") from None
    if identifier.version != 7 or str(identifier) != metadata["id"]:
        raise ValueError("Поле YAML 'id' должно содержать канонический UUIDv7 в нижнем регистре.")

    if metadata["title"] != PRIMARY_DOCUMENT_TITLE:
        raise ValueError(f"Поле YAML 'title' должно иметь значение '{PRIMARY_DOCUMENT_TITLE}'.")
    if metadata["type"] != "product-brief":
        raise ValueError("Поле YAML 'type' должно иметь значение 'product-brief'.")
    if metadata["status"] not in {"draft", "active"}:
        raise ValueError("Поле YAML 'status' должно иметь значение 'draft' или 'active'.")
    if not metadata["summary"].strip():
        raise ValueError("Поле YAML 'summary' не должно быть пустым или состоять из пробелов.")


# ---------------------------------------------------------------------------
# PBIQG-STR-001 — Проверка наличия основного бизнес-брифа
# ---------------------------------------------------------------------------

def check_primary_document(project_root: Path) -> dict:
    """Проверяет наличие основного бизнес-брифа по заданному пути.

    PASS означает, что по этому пути находится обычный файл.
    """

    brief_path = project_root / PRIMARY_DOCUMENT_PATH

    if not brief_path.is_file():
        return {
            "check_id": STR_001,
            "status": "FAIL",
            "message": "Основной бизнес-бриф отсутствует.",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_001,
        "status": "PASS",
        "message": "Основной бизнес-бриф найден.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-002 — Проверка читаемости основного бизнес-брифа
# ---------------------------------------------------------------------------

def check_primary_document_readable(project_root: Path) -> dict:
    """Проверяет успешное чтение и декодирование UTF-8 без начального BOM.

    Наличие и содержание YAML front matter не относятся к STR-002.
    """

    try:
        _read_primary_document(project_root)
    except UnicodeDecodeError:
        return {
            "check_id": STR_002,
            "status": "FAIL",
            "message": "Нарушена кодировка UTF-8 основного бизнес-брифа.",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }
    except (OSError, ValueError) as error:
        return {
            "check_id": STR_002,
            "status": "FAIL",
            "message": f"Не удалось прочитать основной бизнес-бриф: {error}",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_002,
        "status": "PASS",
        "message": "Основной бизнес-бриф прочитан в UTF-8 без BOM.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-003 — Проверка доступности дополнительных материалов
# ---------------------------------------------------------------------------

def check_supplementary_materials(project_root: Path) -> dict:
    """Проверяет доступность локальных материалов, указанных в брифе.

    Учитывает обычные ссылки и изображения только в Markdown-части;
    ссылки в YAML front matter и внешние URL игнорируются.
    Для локальных материалов проверяет формат, границы репозитория,
    наличие и возможность чтения файла. Результат содержит
    список недоступных или неподдерживаемых ссылок.
    """

    # STR-004 проверяет корректность YAML; здесь интересует только Markdown.
    try:
        _, markdown_text = _read_brief_parts(project_root)
        material_links = _material_links(markdown_text)
    except Exception as error:
        return {
            "check_id": STR_003,
            "status": "FAIL",
            "message": f"Не удалось прочитать бриф или разобрать Markdown: {error}",
            "unavailable": [],
        }

    unavailable = []
    for link in material_links:
        try:
            material = _local_material(project_root, link)
            if material is not None:
                path, _ = material
                path.read_bytes()
        except (OSError, ValueError, RuntimeError):
            unavailable.append(link)

    return {
        "check_id": STR_003,
        "status": "FAIL" if unavailable else "PASS",
        "message": (
            "Часть дополнительных материалов недоступна."
            if unavailable
            else "Все дополнительные материалы доступны."
        ),
        "unavailable": unavailable,
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-004 — Корректность разбора YAML front matter и Markdown
# ---------------------------------------------------------------------------

def check_primary_document_markdown_parse(project_root: Path) -> dict:
    """Проверяет обязательный YAML front matter и технический разбор Markdown.

    PASS означает, что метаданные соответствуют пяти полям спецификации,
    а Markdown-парсер завершился без исключения. Смысл брифа не оценивается.
    """

    try:
        yaml_text, markdown_text = _read_brief_parts(project_root)
        _validate_metadata(_load_front_matter(yaml_text))
        MarkdownIt().parse(markdown_text)
    except Exception as error:
        return {
            "check_id": STR_004,
            "status": "FAIL",
            "message": f"Не удалось разобрать YAML и Markdown бизнес-брифа: {error}",
            "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        }

    return {
        "check_id": STR_004,
        "status": "PASS",
        "message": "Заголовок YAML корректен, Markdown успешно разобран.",
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-005 — Проверка обязательного заголовка H1
# ---------------------------------------------------------------------------

def check_primary_document_title(project_root: Path) -> dict:
    """Проверяет точный первый непустой H1 Markdown и соответствие title.

    Учитывает все распознанные H1, включая вложенные, но не текст YAML.
    Остальные поля метаданных относятся к STR-004.
    """

    result = {
        "check_id": STR_005,
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL",
    }
    expected_line = f"# {PRIMARY_DOCUMENT_TITLE}"

    try:
        yaml_text, markdown_text = _read_brief_parts(project_root)
        metadata = _load_front_matter(yaml_text)
        first_line = next((line for line in markdown_text.split("\n") if line.strip()), "")
        tokens = MarkdownIt().parse(markdown_text)
    except Exception as error:
        return {**result, "message": f"Не удалось проверить заголовок брифа: {error}"}

    # Сравниваем исходную строку и токены: иное оформление и вложенные H1
    # не заменяют единственный обязательный заголовок верхнего уровня.
    headings = [
        (tokens[index + 1].content, token.level)
        for index, token in enumerate(tokens)
        if token.type == "heading_open" and token.tag == "h1"
    ]
    titles = [title for title, _ in headings]
    if first_line != expected_line or headings != [(PRIMARY_DOCUMENT_TITLE, 0)]:
        return {
            **result,
            "message": (
                f"Ожидалась первая непустая строка Markdown: '{expected_line}' "
                f"и ровно один H1 верхнего уровня. Первая строка: {first_line!r}; H1: {titles}."
            ),
        }
    if metadata.get("title") != PRIMARY_DOCUMENT_TITLE:
        return {
            **result,
            "message": (
                f"H1 '{PRIMARY_DOCUMENT_TITLE}' не совпадает с полем YAML 'title': "
                f"{metadata.get('title')!r}."
            ),
        }

    return {
        **result,
        "status": "PASS",
        "message": "Обязательный H1 совпадает с полем title в YAML.",
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-006 — Проверка состава и порядка разделов H2
# ---------------------------------------------------------------------------

def check_primary_document_sections(project_root: Path) -> dict:
    """Сравнивает распознанные H2 с обязательной последовательностью разделов.

    Анализирует исключительно Markdown-часть. Допускает необязательный
    раздел 15 только в конце; отклоняет повторы, лишние и вложенные H2.
    """

    result = {
        "check_id": STR_006,
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL",
    }

    try:
        _, markdown_text = _read_brief_parts(project_root)
        tokens = MarkdownIt().parse(markdown_text)
    except Exception as error:
        return {**result, "message": f"Не удалось проверить разделы брифа: {error}"}

    sections = []
    for index, token in enumerate(tokens):
        if token.type != "heading_open" or token.tag != "h2":
            continue

        title = tokens[index + 1].content
        # H2 в цитатах и других вложенных Markdown-конструкциях недопустимы.
        if token.level != 0:
            return {**result, "message": f"Вложенный H2 недопустим: {title}"}
        sections.append(title)

    # Сравнение всей последовательности сохраняет порядок и выявляет повторы.
    if tuple(sections) not in (REQUIRED_SECTIONS, REQUIRED_SECTIONS + (OPTIONAL_SECTION,)):
        return {
            **result,
            "message": (
                f"Ожидаемые разделы H2: {list(REQUIRED_SECTIONS)}. "
                f"Необязательный последний H2: {OPTIONAL_SECTION}. Найдено: {sections}"
            ),
        }

    return {**result, "status": "PASS", "message": "Обязательные разделы H2 присутствуют в верном порядке."}


# ---------------------------------------------------------------------------
# PBIQG-STR-007 — Проверка статусов тематических областей
# ---------------------------------------------------------------------------

SECTION_STATUS_LABEL = "**Статус:**"
ALLOWED_SECTION_STATUSES = frozenset(
    {"KNOWN", "PARTIALLY_KNOWN", "UNKNOWN", "UNANSWERED", "NOT_APPLICABLE"}
)


def check_primary_document_section_statuses(project_root: Path) -> dict:
    """Проверяет один допустимый статус в начале каждого обязательного H2.

    Работает с Markdown-частью после STR-006. Собирает диагностику всех
    14 областей в одном результате; раздел 15 и смысл сведений не оценивает.
    """

    result = {
        "check_id": STR_007,
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL",
    }

    try:
        _, markdown_text = _read_brief_parts(project_root)
        tokens = MarkdownIt().parse(markdown_text)
        lines = markdown_text.split("\n")

        # Карты исходных строк позволяют отделить содержимое H2 от его
        # заголовка и не принять текст внутри цитаты за границу области.
        headings = [
            (tokens[index + 1].content, *token.map)
            for index, token in enumerate(tokens)
            if token.type == "heading_open" and token.tag == "h2" and token.level == 0
        ]
        names = tuple(title for title, _, _ in headings)
        if names not in (REQUIRED_SECTIONS, REQUIRED_SECTIONS + (OPTIONAL_SECTION,)):
            return {
                **result,
                "message": "Не удалось определить обязательные разделы H2. Требуется PASS для STR-006.",
            }

        # Записями статуса считаются строки абзацев с зарезервированной
        # меткой в начале. Вложенные абзацы учитываются при поиске повторов.
        paragraphs = [
            (token.map[0], token.level, tokens[index + 1].content)
            for index, token in enumerate(tokens)
            if token.type == "paragraph_open" and tokens[index + 1].type == "inline"
        ]
        valid_lines = {f"{SECTION_STATUS_LABEL} {status}" for status in ALLOWED_SECTION_STATUSES}
        expected_values = ", ".join(sorted(ALLOWED_SECTION_STATUSES))
        violations = []

        for index, (title, _, heading_end) in enumerate(headings[:len(REQUIRED_SECTIONS)]):
            section_end = headings[index + 1][1] if index + 1 < len(headings) else len(lines)
            first_nonempty = next(
                (line_index for line_index in range(heading_end, section_end) if lines[line_index].strip()),
                None,
            )
            section_paragraphs = [
                (start, level, content)
                for start, level, content in paragraphs
                if heading_end <= start < section_end
            ]
            candidates = [
                line
                for _, _, content in section_paragraphs
                for line in content.split("\n")
                if line.lstrip().startswith(SECTION_STATUS_LABEL)
            ]
            reasons = []
            if not candidates:
                reasons.append("нет статуса или неверен формат статуса")
            if len(candidates) > 1:
                reasons.append("повторные записи статуса")

            if first_nonempty is not None and candidates:
                first_line = lines[first_nonempty]
                top_level = any(
                    start == first_nonempty and level == 0
                    for start, level, _ in section_paragraphs
                )
                if not top_level or not first_line.lstrip().startswith(SECTION_STATUS_LABEL):
                    reasons.append("статус должен занимать первую непустую строку верхнего уровня Markdown")
                elif first_line not in valid_lines:
                    reasons.append(
                        f"некорректный статус или формат: {first_line!r}; "
                        f"ожидается '{SECTION_STATUS_LABEL} ЗНАЧЕНИЕ', допустимые значения: {expected_values}"
                    )

            if reasons:
                violations.append(f"Раздел {title}: {'; '.join(reasons)}.")

    except Exception as error:
        return {**result, "message": f"Не удалось проверить статусы разделов брифа: {error}"}

    if violations:
        return {**result, "message": " ".join(violations)}

    return {
        **result,
        "status": "PASS",
        "message": "В начале каждого из 14 обязательных разделов указан один корректный статус.",
    }


# ---------------------------------------------------------------------------
# PBIQG-STR-008 — Проверка внутренней структуры тематических областей
# ---------------------------------------------------------------------------

CONTENT_SUBSECTION = "Содержание"
SOURCES_SUBSECTION = "Источники"
UNKNOWN_JUSTIFICATION = "Обоснование UNKNOWN"
NOT_APPLICABLE_JUSTIFICATION = "Обоснование NOT_APPLICABLE"
QUESTIONS_SUBSECTION = "Открытые вопросы"

RESERVED_SUBSECTIONS = (
    CONTENT_SUBSECTION,
    SOURCES_SUBSECTION,
    UNKNOWN_JUSTIFICATION,
    NOT_APPLICABLE_JUSTIFICATION,
    QUESTIONS_SUBSECTION,
)
JUSTIFICATION_BY_STATUS = {
    "UNKNOWN": UNKNOWN_JUSTIFICATION,
    "NOT_APPLICABLE": NOT_APPLICABLE_JUSTIFICATION,
}


def _inline_has_content(token: Token) -> bool:
    """Отличает содержимое от пустой разметки без оценки смысла.

    Непустой текст, адрес ссылки или изображения — формальное содержимое;
    пустая ссылка, пустое изображение и пробельные символы сами по себе — нет.
    """

    if token.type != "inline":
        return False
    return any(
        (child.type in {"text", "code_inline", "image"} and child.content.strip())
        or (child.type == "link_open" and (child.attrGet("href") or "").strip())
        or (child.type == "image" and (child.attrGet("src") or "").strip())
        for child in token.children or []
    )


def _has_nonempty_paragraph(tokens: list[Token]) -> bool:
    """Ищет содержимое абзаца, в том числе в пункте списка.

    Заголовок, пустой блок и кодовый блок сами по себе не заполняют подраздел.
    Ссылка и изображение в абзаце учитываются как формальное содержимое.
    """

    return any(
        token.type == "paragraph_open" and _inline_has_content(tokens[index + 1])
        for index, token in enumerate(tokens)
    )


def _is_nonempty_bullet_list(tokens: list[Token]) -> bool:
    """Проверяет, что подраздел состоит из непустых маркированных списков.

    У каждого пункта, включая родительский пункт вложенного списка, должно
    быть собственное содержимое. Текст вне списка и нумерация недопустимы.
    """

    if not any(token.type == "bullet_list_open" and token.level == 0 for token in tokens):
        return False
    if any(
        token.type in {"ordered_list_open", "heading_open"}
        or (
            token.level == 0
            and token.type not in {"bullet_list_open", "bullet_list_close"}
        )
        for token in tokens
    ):
        return False

    # Стек различает собственный текст пункта и текст его вложенных пунктов.
    item_has_content = []
    for index, token in enumerate(tokens):
        if token.type == "list_item_open":
            item_has_content.append(False)
        elif token.type == "paragraph_open" and item_has_content:
            if _inline_has_content(tokens[index + 1]):
                item_has_content[-1] = True
        elif token.type == "list_item_close":
            if not item_has_content.pop():
                return False
    return True


def _check_area_subsections(tokens: list[Token], status: str) -> list[str]:
    """Возвращает структурные нарушения одной обязательной области.

    Границы подразделов определяются H3 верхнего уровня; заголовки в цитатах
    и списках не могут заменять зарезервированные подразделы.
    """

    headings = [
        (index, tokens[index + 1].content)
        for index, token in enumerate(tokens)
        if token.type == "heading_open" and token.tag == "h3" and token.level == 0
    ]
    titles = [title for _, title in headings]
    reasons = []

    required = [CONTENT_SUBSECTION, SOURCES_SUBSECTION]
    justification = JUSTIFICATION_BY_STATUS.get(status)
    if justification:
        required.append(justification)

    if not titles or titles[0] != CONTENT_SUBSECTION:
        reasons.append(f"первым H3 должен быть '{CONTENT_SUBSECTION}'")
    for title in required:
        if title not in titles:
            reasons.append(f"отсутствует обязательный H3 '{title}'")
    for title in RESERVED_SUBSECTIONS:
        if titles.count(title) > 1:
            reasons.append(f"повторяется зарезервированный H3 '{title}'")
        if title in JUSTIFICATION_BY_STATUS.values() and title != justification and title in titles:
            reasons.append(f"H3 '{title}' запрещён для статуса {status}")

    # Сравниваем порядок зарезервированных H3 независимо от наличия
    # необязательных подразделов; дополнительные H3 могут быть только в конце.
    reserved = [title for title in titles if title in RESERVED_SUBSECTIONS]
    if reserved != sorted(reserved, key=RESERVED_SUBSECTIONS.index):
        reasons.append("нарушен порядок зарезервированных H3")
    additional_seen = False
    for title in titles:
        if title not in RESERVED_SUBSECTIONS:
            additional_seen = True
        elif additional_seen:
            reasons.append("дополнительный H3 должен идти после всех обязательных и условных H3")
            break

    before_first = tokens[:headings[0][0]] if headings else tokens
    if any(token.type == "heading_open" and token.tag in {"h4", "h5", "h6"} for token in before_first):
        reasons.append("H4–H6 допускаются только внутри подраздела H3 со свободным содержанием")

    for index, (start, title) in enumerate(headings):
        end = headings[index + 1][0] if index + 1 < len(headings) else len(tokens)
        subsection = tokens[start + 3:end]

        if title in (SOURCES_SUBSECTION, QUESTIONS_SUBSECTION):
            if not _is_nonempty_bullet_list(subsection):
                reasons.append(f"H3 '{title}' должен содержать только непустые пункты маркированного списка")
        elif (
            title in JUSTIFICATION_BY_STATUS.values()
            or (title == CONTENT_SUBSECTION and status in {"KNOWN", "PARTIALLY_KNOWN"})
        ) and not _has_nonempty_paragraph(subsection):
            reasons.append(f"пустой обязательный H3 '{title}'")

    return reasons


def check_primary_document_section_structure(project_root: Path) -> dict:
    """Проверяет подразделы 14 обязательных тематических областей и раздел 15.

    После STR-007 использует статус для определения обязательных, условных
    и запрещённых H3. Собирает все нарушения, не оценивая смысл сведений.
    """

    result = {
        "check_id": STR_008,
        "path": PRIMARY_DOCUMENT_PATH.as_posix(),
        "status": "FAIL",
    }

    try:
        _, markdown_text = _read_brief_parts(project_root)
        tokens = MarkdownIt().parse(markdown_text)
        lines = markdown_text.split("\n")
        headings = [
            (index, tokens[index + 1].content, *token.map)
            for index, token in enumerate(tokens)
            if token.type == "heading_open" and token.tag == "h2" and token.level == 0
        ]
        names = tuple(title for _, title, _, _ in headings)
        if names not in (REQUIRED_SECTIONS, REQUIRED_SECTIONS + (OPTIONAL_SECTION,)):
            return {**result, "message": "Не удалось определить обязательные разделы H2. Требуется PASS для STR-006."}

        valid_status_lines = {
            f"{SECTION_STATUS_LABEL} {status}": status for status in ALLOWED_SECTION_STATUSES
        }
        violations = []

        for index, (start, title, _, heading_end) in enumerate(headings):
            section_end = headings[index + 1][0] if index + 1 < len(headings) else len(tokens)
            section = tokens[start + 3:section_end]
            if title == OPTIONAL_SECTION:
                if any(
                    token.type == "heading_open" and token.tag in {"h3", "h4", "h5", "h6"}
                    for token in section
                ):
                    violations.append(f"Раздел {title}: подразделы H3–H6 запрещены.")
                continue

            # STR-007 уже проверяет формат и уникальность статуса. Здесь
            # получаем его значение для выбора правил конкретной области.
            line_end = headings[index + 1][2] if index + 1 < len(headings) else len(lines)
            first_line = next((line for line in lines[heading_end:line_end] if line.strip()), "")
            status = valid_status_lines.get(first_line)
            if status is None:
                violations.append(f"Раздел {title}: не удалось определить начальный статус. Требуется PASS для STR-007.")
                continue

            reasons = _check_area_subsections(section, status)
            if reasons:
                violations.append(f"Раздел {title}: {'; '.join(reasons)}.")

    except Exception as error:
        return {**result, "message": f"Не удалось проверить структуру разделов брифа: {error}"}

    if violations:
        return {**result, "message": " ".join(violations)}

    return {
        **result,
        "status": "PASS",
        "message": "Структура обязательных разделов корректна, в свободных заметках нет подразделов.",
    }
