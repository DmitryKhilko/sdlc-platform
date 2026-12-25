"""Проверка ответа модели в памяти без повторного чтения брифа."""

import json
import re

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------


class SemanticResponseError(Exception):
    """Ответ LLM нарушает контракт PBIQG-SEM-001."""


class SemanticResponseSchemaError(Exception):
    """Платформа передала некорректную схему ответа."""


def _unique_object(pairs: list) -> dict:
    """Отклоняет повтор ключа до потери первого значения."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise SemanticResponseError("В объекте JSON повторяется ключ.")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    """Запрещает нестандартные числовые константы декодера Python."""
    raise SemanticResponseError("В JSON недопустимая числовая константа.")


def _parse(content: str) -> object:
    """Разбирает один документ без передачи текста исключения декодера."""
    try:
        return json.loads(content, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        pass
    # Вне обработчика исходное исключение не попадёт даже в __context__.
    raise SemanticResponseError("Ответ не удалось разобрать как единый документ JSON.")


def _check_utf8(data: object) -> None:
    """Проверяет строки и ключи после декодирования JSON без изменения ответа."""
    pending = [data]
    try:
        while pending:
            value = pending.pop()
            if isinstance(value, str):
                value.encode("utf-8")
            elif isinstance(value, dict):
                pending.extend(value)
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
    except UnicodeEncodeError:
        pass
    else:
        return
    raise SemanticResponseError("Ответ содержит символы, недопустимые в UTF-8.")


def parse_response_schema(content: str) -> dict:
    """Проверяет доверенный JSON и верхний уровень контракта до создания клиента."""
    try:
        schema = _parse(content)
        _check_utf8(schema)
    except SemanticResponseError:
        raise SemanticResponseSchemaError("Ошибка JSON схемы ответа.") from None
    if not isinstance(schema, dict):
        raise SemanticResponseSchemaError("Ожидается объект схемы.")
    _schema_validator(schema)
    properties = schema.get("properties", {})
    findings = properties.get("findings")
    if not (
        schema.get("$schema") == Draft202012Validator.META_SCHEMA["$id"]
        and schema.get("type") == "object"
        and schema.get("additionalProperties") is False
        and schema.get("required") == ["findings"]
        and set(properties) == {"findings"}
        and isinstance(findings, dict)
        and findings.get("type") == "array"
        and isinstance(findings.get("items"), dict)
    ):
        raise SemanticResponseSchemaError("Нарушен контракт массива findings.")
    return schema


def _schema_validator(schema: dict) -> Draft202012Validator:
    """Проверяет и неиспользованные ссылки схемы без внешнего загрузчика."""
    try:
        Draft202012Validator.check_schema(schema)
        registry = Registry()
        root = DRAFT202012.create_resource(schema)
        resolver = registry.resolver_with_root(root)
        pending = [root]
        while pending:
            resource = pending.pop()
            node = resource.contents
            if isinstance(node, dict) and "$dynamicRef" in node:
                raise SemanticResponseSchemaError("Динамические ссылки не предусмотрены.")
            if isinstance(node, dict) and "$ref" in node:
                ref = node["$ref"]
                if not ref.startswith("#/"):
                    raise SemanticResponseSchemaError("Схема требует недопустимую ссылку.")
                target = resolver.lookup(ref).contents
                if not isinstance(target, (dict, bool)):
                    raise SemanticResponseSchemaError("Ссылка не указывает на схему.")
            pending.extend(resource.subresources())
        return Draft202012Validator(schema, registry=registry)
    except (SchemaError, Unresolvable, re.PatternError, RecursionError):
        pass
    raise SemanticResponseSchemaError("Ошибка схемы ответа или её внутренних ссылок.")


def _matches_schema(data: object, schema: dict) -> bool:
    """Отделяет ошибки применения схемы от нарушений контракта ответа."""
    try:
        return _schema_validator(schema).is_valid(data)
    except (SchemaError, Unresolvable, re.PatternError, RecursionError):
        pass
    raise SemanticResponseSchemaError("Ошибка схемы ответа или её внутренних ссылок.")


def validate_semantic_response(
    content: str,
    brief_content: str,
    response_schema: dict,
) -> dict:
    """Проверяет исходный ответ LLM по схеме и тексту переданного брифа."""
    data = _parse(content)
    _check_utf8(data)
    if not _matches_schema(data, response_schema):
        raise SemanticResponseError("Ответ не соответствует схеме.")

    for finding in data["findings"]:
        quotes = set()
        for evidence in finding["evidence"]:
            if evidence["kind"] == "TEXT":
                quote = evidence["content"]
                if quote not in brief_content:
                    raise SemanticResponseError("Цитата отсутствует в тексте брифа.")
                quotes.add(quote)
        if finding["criterion"] == "CONTRADICTION" and len(quotes) < 2:
            raise SemanticResponseError("Для противоречия нужны две различные цитаты.")
    return data
