"""Одна содержательная проверка без записи отчёта и повторной генерации."""

from pathlib import Path

from sdlc_platform.llm import LLMError, LLMRequest, LLMResponse, create_client

from .semantic_context import SemanticContextError, prepare_semantic_context
from .semantic_response_validator import (
    SemanticResponseError,
    SemanticResponseSchemaError,
    parse_response_schema,
    validate_semantic_response,
)
from .structural_checks import _split_brief

# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

CHECK_ID = "PBIQG-SEM-001"
CLIENT_ERRORS = {
    "CONTEXT_LIMIT": "Превышен допустимый объём контекста модели.",
    "UNSUPPORTED_MODEL": "Выбранная модель не поддерживается.",
    "LLM_UNAVAILABLE": "Сервис локальной модели недоступен.",
    "TIMEOUT": "Истекло время ожидания операции с моделью.",
    "INVALID_RESPONSE": "Ответ модели нарушает контракт проверки.",
}
CLEANUP_WARNING = (
    " Выгрузка модели или отмена генерации не подтверждена."
    " Перед следующим запуском оператору необходимо проверить состояние службы."
)


def _name(value: object) -> str | None:
    """Сохраняет только определённое имя, представимое в UTF-8."""
    if isinstance(value, str) and value.strip():
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            return None
        return value
    return None


def _failure(code: str, detail: str, client=None, model=None) -> dict:
    """Формирует технический отказ без исходных данных и частичных замечаний."""
    return dict(check_id=CHECK_ID, status="FAIL", client=client, model=model,
                message="Содержательная проверка не завершена из-за технической ошибки.",
                findings=None, error=dict(code=code, message=detail))


def _assessment(findings: list, client: str, model: str) -> dict:
    """Сохраняет все замечания, включая предупреждения при неясном замысле."""
    if not findings:
        status, message = "PASS", "Содержательная проверка пройдена. Существенных замечаний нет."
    elif any(item["criterion"] == "PRODUCT_UNCLEAR" for item in findings):
        status, message = "FAIL", "Замысел продукта неясен."
    else:
        status, message = "PASS WITH WARNINGS", "Проверка пройдена с предупреждениями."
    return dict(check_id=CHECK_ID, status=status, message=message, client=client,
                model=model, findings=findings, error=None)


def run_semantic_check(project_root: Path, platform_root: Path) -> dict:
    """Выполняет содержательную проверку брифа после структурного PASS.

    Вызывающая сторона обеспечивает PASS и указывает доверенный корень платформы.
    """
    client = model = None
    try:
        brief = prepare_semantic_context(project_root)["brief"]["content"]
        prompts = platform_root / "prompts/pbiqg"
        _, prompt = _split_brief((prompts / "semantic-check.md").read_text(encoding="utf-8"))
        if not prompt.strip():
            return _failure("LLM_ERROR", "Системный промпт пуст.")
        schema = parse_response_schema(
            (prompts / "semantic-response.schema.json").read_text(encoding="utf-8")
        )
        configs = platform_root / "configs"
        generator = create_client(configs / "llm.yaml", configs / "pbiqg.yaml")
        response = generator.generate(LLMRequest(
            system_prompt=prompt, user_content=brief, response_schema=schema,
        ))
        if not isinstance(response, LLMResponse):
            return _failure("INVALID_RESPONSE", CLIENT_ERRORS["INVALID_RESPONSE"])
        client, model = _name(response.client), _name(response.model)
        if not client or not model or not isinstance(response.content, str):
            return _failure("INVALID_RESPONSE", CLIENT_ERRORS["INVALID_RESPONSE"], client, model)
        validated = validate_semantic_response(response.content, brief, schema)
        return _assessment(validated["findings"], client, model)
    except SemanticContextError:
        return _failure("INPUT_ERROR", "Не удалось подготовить продуктовый бриф.")
    except LLMError as error:
        code = error.code if error.code in CLIENT_ERRORS else "LLM_ERROR"
        detail = CLIENT_ERRORS.get(code, "Не удалось выполнить операцию с клиентом LLM.")
        if error.cleanup_error is not None or error.code == "UNLOAD_ERROR":
            detail += CLEANUP_WARNING
        return _failure(code, detail, _name(error.client), _name(error.model))
    except SemanticResponseSchemaError:
        return _failure("LLM_ERROR", "Ошибка схемы ответа платформы.", client, model)
    except SemanticResponseError:
        return _failure("INVALID_RESPONSE", CLIENT_ERRORS["INVALID_RESPONSE"], client, model)
    except Exception:
        # На публичной границе текст исключения может содержать весь запрос.
        return _failure("LLM_ERROR", "Технический сбой при выполнении проверки.", client, model)
