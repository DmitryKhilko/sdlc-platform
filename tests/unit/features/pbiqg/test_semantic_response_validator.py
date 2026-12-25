"""Проверки валидатора на синтетическом брифе и утверждённой схеме."""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg.semantic_response_validator import (
    SemanticResponseError,
    SemanticResponseSchemaError,
    validate_semantic_response as validate,
)

# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

SCHEMA = Path(__file__).resolve().parents[4] / "prompts/pbiqg/semantic-response.schema.json"
BRIEF = '---\ntitle: Склад\n---\n## 1. Цель\nУчёт "А".\nБез сети.\n## 15. Заметки\nНужна сеть.'
FIRST = "Без сети."
SECOND = "Нужна сеть."
GAP = "Не указан срок."
EMPTY = '{"findings":[]}'


@pytest.fixture
def schema():
    """Читает схему до установки запретов на ввод-вывод."""
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def finding(*quotes, code="AMBIGUITY"):
    """Формирует свидетельства с разными указателями даже для одинаковых цитат."""
    return dict(criterion=code, message="Пояснение", impact="Риск", evidence=[
        dict(source_path="docs/requirements/business-context/product-brief.md",
             location=f"Фрагмент {i}", kind="MISSING_INFORMATION" if q == GAP else "TEXT", content=q)
        for i, q in enumerate(quotes)
    ])


def encode(*items):
    """Кодирует ответ с экранированием Юникода и кавычек."""
    return json.dumps(dict(findings=items))


VALID = encode(finding(FIRST))


@pytest.mark.parametrize("raw", [VALID, " \r\n\t" + VALID + "\t "], ids=["A01", "A02"])
def test_document(schema, raw):
    """Разрешает стандартные пробелы вокруг документа."""
    assert validate(raw, BRIEF, schema) == json.loads(raw)


@pytest.mark.parametrize("raw", [
    "", " \t\n", '{"findings":,}', EMPTY[:-1], "```json\n" + EMPTY + "\n```",
    "до" + EMPTY, EMPTY + "после", "\ufeff" + EMPTY, "\u00a0" + EMPTY,
    *[VALID.replace(f'"{key}":', f'"{key}": null, "{key}":')
      for key in ("findings", "message", "location")],
    EMPTY + EMPTY, "NaN", "Infinity", "-Infinity",
], ids="A03-empty A03-space A04 A05 A06 A07-before A07-after A07-bom A07-nbsp "
       "A08-root A08-finding A08-evidence A09 A10-nan A10-inf A10-negative".split())
def test_json_error(schema, raw):
    """Проверяет отказ именно при разборе, до проверки структуры."""
    with pytest.raises(SemanticResponseError, match="JSON"):
        validate(raw, BRIEF, schema)


def test_b01_empty(schema):
    """Допускает отсутствие замечаний."""
    assert validate(EMPTY, BRIEF, schema) == {"findings": []}


@pytest.mark.parametrize("code", "PRODUCT_UNCLEAR INFORMATION_GAP AMBIGUITY CONTRADICTION "
                         "SECTION_STATUS_MISMATCH SUMMARY_MISMATCH".split())
def test_b02_criterion(schema, code):
    """Принимает каждый согласованный критерий."""
    raw = encode(finding(FIRST, SECOND, code=code))
    assert validate(raw, BRIEF, schema) == json.loads(raw)


def test_b03_order(schema):
    """Сохраняет порядок и повторы замечаний."""
    raw = encode(finding(SECOND), finding(GAP), finding(SECOND))
    assert validate(raw, BRIEF, schema) == json.loads(raw)


@pytest.mark.parametrize("key", "findings criterion message impact evidence source_path location kind content".split())
def test_b04_required(schema, key):
    """Удаляет по одному полю на всех уровнях."""
    data = json.loads(VALID)
    item = data["findings"][0]
    next(obj for obj in (data, item, item["evidence"][0]) if key in obj).pop(key)
    with pytest.raises(SemanticResponseError):
        validate(json.dumps(data), BRIEF, schema)


@pytest.mark.parametrize("level", range(3))
def test_b06_extra(schema, level):
    """Проверяет запрет дополнительных полей на каждом уровне."""
    data = json.loads(VALID)
    item = data["findings"][0]
    (data, item, item["evidence"][0])[level]["extra"] = True
    with pytest.raises(SemanticResponseError):
        validate(json.dumps(data), BRIEF, schema)


@pytest.mark.parametrize("raw", ["[]", "null", '{"findings":{}}', encode(None),
                                 encode(dict(finding(FIRST), evidence={})),
                                 encode(dict(finding(FIRST), evidence=[1]))])
def test_b07_type(schema, raw):
    """Отклоняет неверный тип корня, массивов и их элементов."""
    with pytest.raises(SemanticResponseError):
        validate(raw, BRIEF, schema)


@pytest.mark.parametrize("key,value", [
    ("criterion", "OTHER"),
    *((k, v) for k in ("message", "impact", "location", "content") for v in ("", " \t\n")),
    ("evidence", []), ("source_path", "other.md"), ("kind", "OTHER"),
], ids=["B05", *[f"B08-{i}" for i in range(8)], "B09", "B10", "B11"])
def test_field(schema, key, value):
    """Проверяет ограничения значений именно на этапе схемы."""
    item = finding(FIRST)
    (item if key in item else item["evidence"][0])[key] = value
    with pytest.raises(SemanticResponseError, match="схеме"):
        validate(encode(item), BRIEF, schema)


@pytest.mark.parametrize("quote", ['Учёт "А".', 'Учёт "А".\nБез сети.', "title: Склад", SECOND, GAP],
                         ids="C01 C02 C03 C04 C05".split())
def test_evidence(schema, quote):
    """Принимает буквальные цитаты и описание пробела."""
    raw = encode(finding(quote))
    assert validate(raw, BRIEF, schema) == json.loads(raw)


@pytest.mark.parametrize("quote", ["Вымысел", "Без связи.", "без сети.", "Без сети!", "Без  сети.",
                                   'Учёт "А".\r\nБез сети.', 'Уче\u0308т "А".'],
                         ids="C06 C07 C08 C09 C10-space C10-lines C10-unicode".split())
def test_inexact(schema, quote):
    """Отклоняет любое изменение цитаты."""
    with pytest.raises(SemanticResponseError, match="Цитата"):
        validate(encode(finding(quote)), BRIEF, schema)


@pytest.mark.parametrize("quotes", [(FIRST, SECOND), (FIRST, FIRST, SECOND), (FIRST, SECOND, "Склад", GAP)],
                         ids=["D01", "D02-repeat", "D02-three"])
def test_distinct(schema, quotes):
    """Разрешает дополнительные свидетельства при двух разных цитатах."""
    raw = encode(finding(*quotes, code="CONTRADICTION"))
    assert validate(raw, BRIEF, schema) == json.loads(raw)


@pytest.mark.parametrize("quotes", [(FIRST,), (FIRST, FIRST), (FIRST, "Ложь"), (FIRST, GAP),
                                    (FIRST, SECOND, "Ложь")], ids="D03 D04 D05 D06 D05-last".split())
def test_contradiction_error(schema, quotes):
    """Требует две различные цитаты и достоверность каждой."""
    with pytest.raises(SemanticResponseError):
        validate(encode(finding(*quotes, code="CONTRADICTION")), BRIEF, schema)


def test_e01_atomic(schema):
    """Проверяет отказ целиком и независимый подсчёт цитат."""
    good = finding(FIRST, SECOND, code="CONTRADICTION")
    bad = finding(FIRST, FIRST, code="CONTRADICTION")
    with pytest.raises(SemanticResponseError):
        validate(encode(good, bad, good), BRIEF, schema)


@pytest.mark.parametrize("raw", ["{", "{}", encode(finding("Ложь")),
                                 encode(finding(FIRST, FIRST, code="CONTRADICTION"))])
def test_e02_response(schema, raw):
    """Проверяет тип исключения на четырёх этапах."""
    with pytest.raises(SemanticResponseError):
        validate(raw, BRIEF, schema)


@pytest.mark.parametrize("change", [{"type": "wrong"}, {"$ref": "#/$defs/absent"}])
def test_e03_schema(schema, change):
    """Отличает поломку схемы даже в незадействованном определении."""
    schema["$defs"]["text"] = change
    with pytest.raises(SemanticResponseSchemaError, match="схем") as error:
        validate(EMPTY, BRIEF, schema)
    assert not isinstance(error.value, SemanticResponseError)


def test_e05_unchanged(schema):
    """Сравнивает результат и исходные данные с независимыми копиями."""
    raw = encode(finding(SECOND, FIRST, SECOND), finding(GAP))
    original = deepcopy(schema)
    assert validate(raw, BRIEF, schema) == json.loads(raw)
    assert schema == original


@pytest.mark.parametrize("ref", [None, "https://example.invalid/schema", "file:///missing"])
def test_e06_offline(schema, monkeypatch, ref):
    """Запрещает чтение файлов и сетевые обращения даже при ошибочной ссылке."""
    forbidden = Mock(side_effect=AssertionError("Внешний доступ"))
    with monkeypatch.context() as patch:
        for target in ("builtins.open", "io.open", "os.open", "socket.getaddrinfo",
                       "socket.socket.connect", "urllib.request.urlopen"):
            patch.setattr(target, forbidden)
        if ref:
            schema["$ref"] = ref
            with pytest.raises(SemanticResponseSchemaError):
                validate(VALID, BRIEF, schema)
        else:
            validate(VALID, BRIEF, schema)
            with pytest.raises(SemanticResponseError):
                validate(VALID, "", schema)
    forbidden.assert_not_called()


def test_e07_no_model(schema, monkeypatch):
    """Ловит попытки создать клиент, сменить профиль или вызвать генерацию."""
    forbidden = Mock(side_effect=AssertionError("Вызов LLM"))
    for target in ("factory.create_client", "config.load_profile", "ollama_client.OllamaClient.generate"):
        monkeypatch.setattr("sdlc_platform.llm." + target, forbidden)
    validate(VALID, BRIEF, schema)
    with pytest.raises(SemanticResponseError):
        validate(VALID, "", schema)
    forbidden.assert_not_called()


@pytest.mark.parametrize("raw", ["SECRET{", '{"SECRET":1}', encode(finding("SECRET")),
                                 '{"SECRET":1,"SECRET":2}', EMPTY])
def test_e04_e08_diagnostics(schema, raw, capsys, caplog):
    """Проверяет русскую диагностику и отсутствие маркеров в выводе и цепочке ошибок."""
    if raw == EMPTY:
        schema["type"] = "SECRET"
    with pytest.raises(SemanticResponseSchemaError if raw == EMPTY else SemanticResponseError,
                       match="[А-Яа-я]") as error:
        validate(raw, "PRIVATE", schema)
    assert error.value.__cause__ is error.value.__context__ is None
    output = str(error.value) + caplog.text + "".join(capsys.readouterr())
    assert all(marker not in output for marker in ("SECRET", "PRIVATE", raw))


@pytest.mark.parametrize("field", ["message", "impact", "location", "content"])
@pytest.mark.parametrize("surrogate", ["\ud800", "\udc00"], ids=["high", "low"])
def test_unicode_surrogate(schema, field, surrogate):
    """U01–U03. Отклоняет одиночный суррогат после снятия JSON-экранирования."""
    item = finding(FIRST if field == "message" else GAP)
    target = item if field in item else item["evidence"][0]
    target[field] = surrogate
    with pytest.raises(SemanticResponseError, match="UTF-8"):
        validate(encode(item), BRIEF, schema)


def test_unicode_raw(schema):
    """U04. Проверяет суррогат непосредственно в строке Python."""
    raw = json.dumps({"findings": [finding(FIRST) | {"message": "\ud800"}]}, ensure_ascii=False)
    with pytest.raises(SemanticResponseError, match="UTF-8"):
        validate(raw, BRIEF, schema)


@pytest.mark.parametrize("escaped", [True, False], ids=["escaped", "direct"])
@pytest.mark.parametrize("message", ["Склад № 3 — 東京", "😀"], ids=["U05", "U06"])
def test_unicode_valid(schema, message, escaped):
    """Сохраняет допустимые символы независимо от формы передачи."""
    expected = {"findings": [finding(FIRST) | {"message": message}]}
    result = validate(json.dumps(expected, ensure_ascii=escaped), BRIEF, schema)
    assert result == expected
    json.dumps(result, ensure_ascii=False).encode("utf-8")


def test_unicode_private(schema, capsys, caplog):
    """U07. Отказывает целиком без утечки данных и цепочки исключений."""
    bad = finding(FIRST) | {"message": "СЕКРЕТ_ОТВЕТА\udfff"}
    with pytest.raises(SemanticResponseError) as error:
        validate(encode(finding(FIRST), bad, finding(SECOND)), BRIEF + " СЕКРЕТ_БРИФА", schema)
    assert str(error.value) == "Ответ содержит символы, недопустимые в UTF-8."
    assert error.value.__context__ is error.value.__cause__ is None
    assert capsys.readouterr() == ("", "")
    assert not caplog.records


def test_unicode_roundtrip(schema):
    """U08. Проверяет запись в память без изменений результата и схемы."""
    original_schema = deepcopy(schema)
    raw = encode(finding(FIRST) | {"impact": "Нужна проверка 🔍"})
    result = validate(raw, BRIEF, schema)
    payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
    assert json.loads(payload) == result == json.loads(raw)
    assert schema == original_schema
