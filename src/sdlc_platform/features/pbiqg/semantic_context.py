"""Подготовка полного комплекта локальных источников для содержательной проверки."""

from pathlib import Path

from . import structural_checks as checks


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

class SemanticContextError(Exception):
    """Полный комплект источников для содержательной проверки недоступен."""


def prepare_semantic_context(project_root: Path) -> dict:
    """Читает бриф и его прямые локальные ссылки без повторного запуска структурных проверок."""
    brief_path = checks.PRIMARY_DOCUMENT_PATH
    try:
        root = project_root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Корень продукта не является каталогом")
        primary = checks._resolve_source(root, brief_path)
        text = checks._decode_markdown(primary.read_bytes(), primary=True)
        _, markdown = checks._split_brief(text)
        links = checks._material_links(markdown)
    except UnicodeDecodeError as error:
        raise SemanticContextError(f"Некорректная кодировка UTF-8, бриф {brief_path}") from error
    except Exception as error:
        raise SemanticContextError(f"Не удалось прочитать или разобрать бриф {brief_path}: {error}") from error

    brief = {"source_path": brief_path.as_posix(), "kind": "MARKDOWN", "content": text}
    materials = []
    # Расширение ссылки определяет тип даже для алиаса. Сам бриф уже загружен.
    seen = {primary: ".md"}
    for link in links:
        try:
            material = checks._local_material(root, link)
            if material is None:
                continue
            path, suffix = material
            source = path.relative_to(root).as_posix()
            if path in seen:
                if seen[path] != suffix:
                    raise ValueError(f"Несовместимые типы ссылок на источник {source}")
                continue

            data = path.read_bytes()
            kind = "MARKDOWN" if suffix == ".md" else "PNG"
            content = checks._decode_markdown(data) if kind == "MARKDOWN" else data
            materials.append({"source_path": source, "kind": kind, "content": content})
            seen[path] = suffix
        except UnicodeDecodeError as error:
            raise SemanticContextError(f"Некорректная кодировка UTF-8, материал {link}") from error
        except (OSError, ValueError, RuntimeError) as error:
            raise SemanticContextError(f"Не удалось подготовить материал {link}: {error}") from error

    return {"brief": brief, "materials": materials}
