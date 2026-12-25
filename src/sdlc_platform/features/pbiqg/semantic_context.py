"""Подготовка полного текста брифа для содержательной проверки."""

from pathlib import Path

from . import structural_checks as checks


# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

class SemanticContextError(Exception):
    """Бриф для содержательной проверки недоступен."""


def prepare_semantic_context(project_root: Path) -> dict:
    """Читает единственный бриф с метаданными без перехода по ссылкам в тексте."""
    source = checks.PRIMARY_DOCUMENT_PATH.as_posix()
    try:
        text = checks._read_primary_document(project_root)
        checks._split_brief(text)
    except UnicodeDecodeError as error:
        raise SemanticContextError(f"Некорректная кодировка UTF-8, бриф {source}") from error
    except (OSError, ValueError, RuntimeError) as error:
        raise SemanticContextError(f"Не удалось подготовить бриф {source}: {error}") from error

    return {"brief": {"source_path": source, "kind": "MARKDOWN", "content": text}}
