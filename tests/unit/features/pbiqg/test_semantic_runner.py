"""Сквозные проверки SEM-001 с локальными файлами и имитацией генерации."""

import json
import re
from pathlib import Path
from shutil import copyfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from sdlc_platform.features.pbiqg import semantic_runner as runner, structural_runner
from sdlc_platform.llm import LLMError, LLMRequest, LLMResponse
from sdlc_platform.llm.ollama_client import OllamaClient

# ---------------------------------------------------------------------------
# PBIQG-SEM-001 — Содержательное качество продуктового брифа
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[4]
SOURCE = "docs/requirements/business-context/product-brief.md"
BRIEF = "---\ntitle: SECRET-brief\n---\n# Склад\nБез сети.\n## Заметки\nНужна сеть.\n"
PROMPT = "\n# SECRET-prompt\n---\nПроверь бриф.  \n"
MODEL = "qwen3.5:4b"
EMPTY = '{"findings":[]}'


def finding(code):
    """Даёт две различные дословные цитаты, допустимые и для противоречия."""
    return dict(criterion=code, message="Замечание", impact="Риск", evidence=[
        dict(source_path=SOURCE, location="Бриф", kind="TEXT", content=text)
        for text in ("Без сети.", "Нужна сеть.")
    ])


def response(content=EMPTY, client="ollama", model=MODEL):
    """Имитирует ответ после успешной очистки."""
    return LLMResponse(client, model, content, 12, 3, 1.0)


@pytest.fixture
def case(tmp_path, monkeypatch, capsys, caplog):
    """Изолирует два корня и рабочий каталог, отслеживает вызовы и диагностику."""
    product, platform = tmp_path / "product", tmp_path / "platform"
    brief = product / SOURCE
    brief.parent.mkdir(parents=True)
    brief.write_text(BRIEF)
    prompt = platform / "prompts/pbiqg/semantic-check.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text("---\nid: SECRET-meta\n---\n" + PROMPT)
    schema = prompt.with_name("semantic-response.schema.json")
    selection = platform / "configs/pbiqg.yaml"
    selection.parent.mkdir()
    config = selection.with_name("llm.yaml")
    for path in (schema, selection, config):
        copyfile(ROOT / path.relative_to(platform), path)
    monkeypatch.chdir(tmp_path)
    for root in (product, tmp_path):
        for path in (prompt, schema, selection, config):
            fake = root / path.relative_to(platform)
            fake.parent.mkdir(parents=True, exist_ok=True)
            fake.write_text("SECRET-fake")

    events = []
    spies = {}
    for name in ("prepare_semantic_context", "parse_response_schema", "create_client",
                 "validate_semantic_response"):
        original = getattr(runner, name)

        def track(*args, function=original):
            """Запоминает порядок вызовов и фактические объекты."""
            events.append(function.__name__)
            result = function(*args)
            spies[function.__name__].result = result
            return result

        spies[name] = Mock(side_effect=track)
        monkeypatch.setattr(runner, name, spies[name])

    generate = Mock(return_value=response())

    def fake_generate(self, request):
        """Перехватывает генерацию до обращения к сети."""
        events.append("generate")
        return generate(self.profile.model, request)

    monkeypatch.setattr(OllamaClient, "generate", fake_generate)
    structural = Mock(side_effect=AssertionError)
    monkeypatch.setattr(structural_runner, "run_structural_checks", structural)

    def run(error=None, names=("ollama", MODEL)):
        """Проверяет E01–E07 и E09–E10 для каждого результата."""
        result = runner.run_semantic_check(product, platform)
        assert set(result) == set("check_id status message client model findings error".split())
        assert result["check_id"] == "PBIQG-SEM-001"
        assert (result["client"], result["model"]) == names
        assert re.search("[А-Яа-я]", result["message"])
        if error:
            assert result["status"] == "FAIL" and result["findings"] is None
            assert set(result["error"]) == {"code", "message"}
            assert result["error"]["code"] == error
            assert re.search("[А-Яа-я]", result["error"]["message"])
        else:
            assert result["error"] is None
        output = capsys.readouterr()
        serialized = json.dumps(result, ensure_ascii=False).encode()
        assert b"SECRET" not in serialized
        assert "SECRET" not in output.out + output.err + caplog.text
        structural.assert_not_called()
        assert not list(tmp_path.rglob("artifacts"))
        return result

    return SimpleNamespace(run=run, brief=brief, prompt=prompt, schema=schema, selection=selection,
                           config=config, product=product, events=events, generate=generate, **spies)


@pytest.mark.parametrize("model", [MODEL, "gemma4:12b"])
def test_request(case, model, tmp_path, monkeypatch):
    """A01/A04/A07/A10, B01–B06/B09, E08–E10. Сверяет чтения, порядок и идентичность."""
    case.selection.write_text(case.selection.read_text().replace(MODEL, model))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    reads = []
    original = Path.open

    def observe(path, *args, **kwargs):
        """Отмечает обращения к файлам обоих репозиториев."""
        reads.append(path)
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", observe)
        case.generate.return_value = response(model=model)
        assert case.run(names=("ollama", model))["status"] == "PASS"
    assert sorted(reads) == sorted([case.brief, case.prompt, case.schema, case.config, case.selection])
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert case.events == ["prepare_semantic_context", "parse_response_schema", "create_client",
                           "generate", "validate_semantic_response"]
    case.prepare_semantic_context.assert_called_once_with(case.product)
    case.create_client.assert_called_once_with(case.config, case.selection)
    schema = case.parse_response_schema.result
    assert schema == json.loads(before[case.schema])
    case.generate.assert_called_once_with(model, LLMRequest(PROMPT, BRIEF, schema))
    request = case.generate.call_args.args[1]
    raw, text, checked = case.validate_semantic_response.call_args.args
    assert raw is case.generate.return_value.content
    assert checked is request.response_schema is schema
    assert text is request.user_content is case.prepare_semantic_context.result["brief"]["content"]


@pytest.mark.parametrize("target,content", [
    ("brief", None), ("brief", b"\xff"), ("brief", "denied"),
    ("prompt", None), ("prompt", b"\xff"), ("prompt", "denied"),
    ("prompt", b"---\nx"), ("prompt", b"--\nx\n---\ny"), ("prompt", b"---\n---"),
    ("prompt", b"---\n---\n  \n"), ("prompt", b"\xef\xbb\xbf---\n---\nx"),
    ("schema", None), ("schema", b"\xff"), ("schema", b"{"), ("schema", b"[]"),
])
def test_input(case, target, content, monkeypatch):
    """A02/A03/A05/A06/A08. Отказ чтения исключает создание клиента."""
    path = getattr(case, target)
    if content is None:
        path.unlink()
    elif content == "denied":
        monkeypatch.setattr(Path, "read_bytes" if target == "brief" else "read_text",
                            Mock(side_effect=PermissionError("SECRET")))
    else:
        path.write_bytes(content)
    case.run("INPUT_ERROR" if target == "brief" else "LLM_ERROR", (None, None))
    case.create_client.assert_not_called()
    case.generate.assert_not_called()


@pytest.mark.parametrize("change", [
    {}, {"type": "bad"}, {"$schema": "other"}, {"properties": {}}, {"required": []},
    *[{"$ref": ref} for ref in ("#/$defs/missing", "https://example.org", "file:///tmp/x")],
    '"a":1,"a":2', '"a":NaN', '"a":Infinity', '"a":-Infinity',
])
def test_schema(case, change):
    """A08/A09/D07. Даже неиспользуемые ссылки и ошибки строгого JSON блокируют фабрику."""
    schema = json.loads(case.schema.read_text())
    if isinstance(change, str):
        case.schema.write_text("{" + change + "," + json.dumps(schema)[1:])
    else:
        if "$ref" in change:
            schema["$defs"]["unused"] = change
        elif change:
            schema.update(change)
        else:
            schema = {}
        case.schema.write_text(json.dumps(schema))
    case.run("LLM_ERROR", (None, None))
    case.create_client.assert_not_called()
    case.generate.assert_not_called()


@pytest.mark.parametrize("unsupported", [False, True])
def test_config(case, unsupported):
    """B08. Штатная фабрика отклоняет конфигурацию или неизвестного клиента."""
    case.selection.write_text(case.selection.read_text().replace("ollama", "other")
                              if unsupported else "SECRET: [")
    case.run("LLM_ERROR", ("other", MODEL) if unsupported else (None, None))
    case.create_client.assert_called_once()
    case.generate.assert_not_called()


@pytest.mark.parametrize("codes,status", [
    ("", "PASS"),
    *[(code, "PASS WITH WARNINGS") for code in (
        "INFORMATION_GAP", "AMBIGUITY", "CONTRADICTION", "SECTION_STATUS_MISMATCH", "SUMMARY_MISMATCH")],
    ("PRODUCT_UNCLEAR", "FAIL"),
    ("SUMMARY_MISMATCH AMBIGUITY", "PASS WITH WARNINGS"),
    ("AMBIGUITY PRODUCT_UNCLEAR INFORMATION_GAP", "FAIL"),
], ids=[f"C{i:02}" for i in range(1, 10)])
def test_assessment(case, codes, status):
    """C01–C09. Проверяет весь список после штатной валидации."""
    findings = [finding(code) for code in codes.split()]
    case.generate.return_value = response(json.dumps(dict(findings=findings)))
    result = case.run()
    assert result["status"] == status
    assert result["findings"] == findings
    case.generate.assert_called_once()


@pytest.mark.parametrize("code", [
    "CONTEXT_LIMIT", "UNSUPPORTED_MODEL", "LLM_UNAVAILABLE", "TIMEOUT", "INVALID_RESPONSE",
    "UNLOAD_ERROR", "MODEL_BUSY", "CONTEXT_UNVERIFIED", "OTHER",
])
def test_client_error(case, code):
    """B07, D01–D05/D08–D10. Сохраняет известную часть выбора без повтора."""
    case.generate.side_effect = LLMError(code, "SECRET", "local", None)
    expected = "LLM_ERROR" if code in {"UNLOAD_ERROR", "MODEL_BUSY", "CONTEXT_UNVERIFIED", "OTHER"} else code
    result = case.run(expected, ("local", None))
    if code == "UNLOAD_ERROR":
        assert "Выгрузка" in result["error"]["message"]
    case.generate.assert_called_once()
    case.create_client.assert_called_once()
    case.validate_semantic_response.assert_not_called()


def test_cleanup(case):
    """D11. Вторичный отказ не затирает первичный код."""
    case.generate.side_effect = LLMError("TIMEOUT", "SECRET", "local", "test", LLMError("UNLOAD_ERROR", "SECRET"))
    detail = case.run("TIMEOUT", ("local", "test"))["error"]["message"]
    assert "Выгрузка" in detail and "оператор" in detail
    case.generate.assert_called_once()
    case.validate_semantic_response.assert_not_called()


@pytest.mark.parametrize("raw", [
    "SECRET", '{"findings":"SECRET"}', None,
    json.dumps(dict(findings=[finding("AMBIGUITY")]), ensure_ascii=False).replace("Без сети.", "SECRET-absent"),
    json.dumps(dict(findings=[dict(finding("AMBIGUITY"), message="\ud800")])),
])
def test_invalid(case, raw):
    """D05/D06. Отвергает тип, синтаксис, структуру, подложную цитату и суррогат."""
    case.generate.return_value = response(raw, "local", "test")
    case.run("INVALID_RESPONSE", ("local", "test"))
    case.generate.assert_called_once()


@pytest.mark.parametrize("value,names", [(None, (None, None)), (response(model="\ud800"), ("ollama", None)),
                                         (response(client=42), (None, MODEL))])
def test_contract(case, value, names):
    """D05. Нарушение контракта клиента не превращается в PASS."""
    case.generate.return_value = value
    case.run("INVALID_RESPONSE", names)


def test_schema_error(case):
    """D07. Ошибка применения схемы сохраняет имена из ответа."""
    case.validate_semantic_response.side_effect = runner.SemanticResponseSchemaError("SECRET")
    case.run("LLM_ERROR")


def test_exception(case):
    """D10. Неожиданный сбой безопасен, управляющие исключения проходят наружу."""
    case.generate.side_effect = RuntimeError("SECRET")
    case.run("LLM_ERROR", (None, None))
    case.generate.side_effect = KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        case.run()


def test_snapshot(case):
    """E11. Изменение файла не меняет источник проверки цитат."""
    def generate(model, request):
        """Заменяет бриф после получения запроса."""
        case.brief.write_text("Другой текст")
        return response(json.dumps(dict(findings=[finding("AMBIGUITY")])))

    case.generate.side_effect = generate
    assert case.run()["status"] == "PASS WITH WARNINGS"
    case.prepare_semantic_context.assert_called_once()
