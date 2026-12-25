"""Последовательные пробы реального сервера на синтетических данных."""

import json
import os
from time import monotonic
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from sdlc_platform.llm import LLMError, LLMRequest, create_client
from sdlc_platform.llm.config import load_profile
from sdlc_platform.llm.ollama_client import OllamaClient

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "configs/llm.yaml"
SIMPLE = {"type": "object", "required": ["answer"], "additionalProperties": False,
          "properties": {"answer": {"type": "string"}}}


class Probe(OllamaClient):
    """Разрешает только в тесте исследовать ещё не принятый релиз."""

    api_done = None
    counts = (None, None)
    reason = None
    done = False

    def _verify(self, version, digest, runner):
        if (version, digest, runner) != self.expected:
            raise LLMError("CONTEXT_UNVERIFIED", "Изменилась установка.")
        return "llamacpp"

    def _result(self, data, elapsed):
        self.api_done = data.get("done")
        self.done = data.get("done") is True and not any(
            data.get(k) for k in ("truncated", "shifted", "context_shifted", "input_truncated")
        )
        self.reason = data.get("done_reason")
        self.counts = data.get("prompt_eval_count"), data.get("eval_count")
        return super()._result(data, elapsed)


def _validate(content, schema, contradiction):
    """Скрывает необработанный текст даже при ошибке независимого валидатора."""
    try:
        value = json.loads(content)
        if not Draft202012Validator(schema).is_valid(value):
            return "нарушение схемы"
        if contradiction and not any(
            f["criterion"] == "CONTRADICTION" and sum(e["kind"] == "TEXT" for e in f["evidence"]) >= 2
            for f in value["findings"]
        ):
            return "нет противоречия с двумя TEXT"
    except (ValueError, RecursionError):
        return "неверный JSON"
    return None


def _boundary(actual, incoming, outgoing, limit, reason, done):
    """Для K02 требуется точное равенство по API при неисчерпанном лимите выхода."""
    return (done and reason == "length" and all(type(n) is int for n in (actual, incoming, outgoing))
            and actual >= 2048 and 0 < incoming < actual and 0 < outgoing < limit
            and incoming + outgoing == actual)


def _progress(model, case, profile, actual=None, counts=(None, None), seconds=0, code="START", free="unknown"):
    """Выводит только проверяемые числовые поля и машинные коды."""
    def number(value):
        return value if type(value) is int and 0 <= value <= 2**63 - 1 else "unknown"

    print(f"{model} {case} requested={profile.context_window} observed={number(actual)} "
          f"limit={profile.max_output_tokens} elapsed={seconds:.2f}s "
          f"in={number(counts[0])} out={number(counts[1])} code={code} unloaded={free}", flush=True)


@pytest.mark.ollama
def test_i01_i09_sequence(tmp_path, request):
    """Одна модель и один цикл, прекращаемый при первом неподтверждённом результате."""
    if hasattr(request.config, "workerinput"):
        pytest.fail("Параллельный запуск запрещён.")
    model = os.environ.get("OLLAMA_TEST_MODEL")
    mode = os.environ.get("OLLAMA_TEST_CASE")
    if model not in ("qwen3.5:4b", "qwen3.5:9b", "gemma4:12b"):
        pytest.fail("Укажите OLLAMA_TEST_MODEL из списка профилей.")
    selection = tmp_path / "selection.yaml"
    selection.write_text(f"llm:\n  active_client: ollama\n  active_model: {model}\n")
    config = CONFIG
    p = load_profile(config, selection)
    schema = json.loads((ROOT / "prompts/pbiqg/semantic-response.schema.json").read_text())
    small = replace(p, context_window=2048, max_output_tokens=128)
    cases = {
        "I06": (small, SIMPLE, " слово" * 10000),
        "I07-window": (small, SIMPLE, " пример" * 1950 +
                       " Перечисли в answer числа от одного до ста словами без пропусков."),
        "I07": (replace(p, max_output_tokens=1), SIMPLE, "Запиши числа от одного до ста словами."),
        "I02": (p, SIMPLE, "Верни слово май в поле answer."),
        "I03": (p, schema, "Верни объект с пустым массивом findings."),
        "I04": (p, schema, "Отрази CONTRADICTION с двумя TEXT, укажи разделы и точные цитаты. "
                "Раздел 1. Вход только по паролю. Раздел 2. Вход по паролю запрещён."),
    }
    groups = {"boundary": ["I06", "I07-window"], "accept": ["I02", "I03", "I04"],
              "profile": ["I02", "I03", "I04"]}
    selected = groups.get(mode, [mode])
    if mode not in groups and mode not in cases:
        pytest.fail("Укажите OLLAMA_TEST_CASE по архитектурной спецификации.")
    identity = OllamaClient(p)._preflight()
    print(f"I01 {model} version={identity[0]} digest={identity[1]} manifest={identity[2] or 'absent'}", flush=True)
    for case in selected:
        profile, fmt, text = cases[case]
        if mode == "accept":
            client = create_client(config, selection)
        else:
            client = Probe(profile)
            client.expected = identity
        _progress(model, case, profile)
        start = monotonic()
        code, free, passed = "UNKNOWN", "unknown", False
        counts = (None, None)
        try:
            result = client.generate(LLMRequest("Ответь по заданной схеме JSON.", text, fmt))
        except LLMError as error:
            code = error.code
            counts = getattr(client, "counts", counts)
            if client.unloaded:
                free = "yes"
            if code == "CONTEXT_LIMIT" and not error.cleanup_error and not client.observation_error:
                if case == "I06":
                    passed = error.message.startswith("Вход содержит ")
                    if passed:
                        print(error.message, flush=True)
                elif case == "I07-window":
                    passed = client.unloaded and identity[0] == "0.40.23" and _boundary(
                        client.observed, *counts, profile.max_output_tokens, client.reason, client.done
                    )
                elif case == "I07":
                    passed = (client.done and client.reason == "length" and type(counts[1]) is int
                              and counts[1] == 1 and type(client.observed) is int
                              and client.observed >= profile.context_window)
            elif client.observation_error:
                code += "+" + client.observation_error.code
            if error.cleanup_error:
                code += "+" + error.cleanup_error.code
        else:
            free = "yes"
            counts = result.input_tokens, result.output_tokens
            issue = _validate(result.content, fmt, case == "I04")
            passed = case in groups["accept"] and not issue
            code = issue or "OK"
        if case == "I07-window" and not passed:
            values = (client.observed, *counts)
            gap = "unknown"
            if all(type(n) is int and 0 <= n < 2**63 for n in values):
                gap = client.observed - sum(counts)
            reason = client.reason if client.reason in ("length", "stop") else "unknown"
            done = client.api_done if type(client.api_done) is bool else "unknown"
            print(f"API_BOUNDARY_UNCONFIRMED gap={gap} done={done} reason={reason}", flush=True)
        if client.observed is not None:
            print("runner=llamacpp" if mode != "accept" else "runner=verified", flush=True)
        _progress(model, case, profile, client.observed, counts, monotonic() - start, code, free)
        if not passed:
            pytest.fail(f"{model} {case} не подтверждён. Серия остановлена.", pytrace=False)


@pytest.mark.parametrize("size,incoming,outgoing,reason,expected", [
    (2048, 2000, 48, "length", True), (None, 2000, 48, "length", False),
    (2048, 2000, 48, "stop", False), (2048, 1920, 128, "length", False),
    (2048, 2000, 47, "length", False), (2048, 2000, 49, "length", False),
    (2048, 449, 51, "stop", False), (4096, 2000, 48, "length", False),
])
def test_k02_evidence(size, incoming, outgoing, reason, expected):
    """Проверяет интерпретацию счётчиков без обращения к серверу."""
    assert _boundary(size, incoming, outgoing, 128, reason, True) is expected


@pytest.mark.parametrize("failure", ["TIMEOUT", "UNLOAD_ERROR", "MODEL_BUSY", "LLM_UNAVAILABLE", "INVALID_RESPONSE"])
def test_k07_stop(tmp_path, request, monkeypatch, capsys, failure):
    """Исключает второй запрос после неопределённого результата первого."""
    calls = []
    monkeypatch.setenv("OLLAMA_TEST_MODEL", "qwen3.5:4b")
    monkeypatch.setenv("OLLAMA_TEST_CASE", "boundary")
    monkeypatch.setattr(OllamaClient, "_preflight", lambda self: ("0.0.1", "a"*64, "test"))

    def exchange(self, path, body, deadline):
        calls.append(path)
        raise LLMError(failure, "secret")

    monkeypatch.setattr(OllamaClient, "_exchange", exchange)
    monkeypatch.setattr(OllamaClient, "_observe", lambda *args: None)
    monkeypatch.setattr(OllamaClient, "_cleanup", lambda self: None)
    with pytest.raises(pytest.fail.Exception):
        test_i01_i09_sequence(tmp_path, request)
    assert calls == ["chat"]
    output = capsys.readouterr().out
    assert "START" in output and failure in output and "secret" not in output


def test_k06_factory(tmp_path, request, monkeypatch):
    """Приёмка проходит через штатную фабрику и останавливается на пустом допуске."""
    monkeypatch.setenv("OLLAMA_TEST_MODEL", "qwen3.5:4b")
    data = yaml.safe_load(CONFIG.read_text())
    data["clients"]["ollama"]["compatibility"]["verified_profiles"] = []
    path = tmp_path / "empty.yaml"
    path.write_text(yaml.safe_dump(data))
    monkeypatch.setattr(__name__ + ".CONFIG", path)
    monkeypatch.setenv("OLLAMA_TEST_CASE", "accept")
    monkeypatch.setattr(OllamaClient, "_preflight", lambda self: ("0.0.1", "a"*64, "test"))
    monkeypatch.setattr(Probe, "_verify", lambda *args: pytest.fail("Probe", pytrace=False))
    monkeypatch.setattr(OllamaClient, "_exchange", lambda *args: pytest.fail("HTTP", pytrace=False))
    with pytest.raises(pytest.fail.Exception, match="I02 не подтверждён"):
        test_i01_i09_sequence(tmp_path, request)


# -----------------------------------------------------------------------------
# PBIQG-SEM-001 — Диагностика границы окна K02
# -----------------------------------------------------------------------------
@pytest.mark.parametrize("incoming,outgoing,reason,observed,free,expected", [
    (1993, 55, "length", 2048, True, True),
    (1992, 54, "length", 2048, True, False),
    (1993, 55, "stop", 2048, True, False),
    (1920, 128, "length", 2048, True, False),
    (1993, 55, "length", None, True, False),
    (1993, 55, "length", 2048, False, False),
    (1993, 55, "secret", 2048, True, False),
])
def test_k02_sequence(tmp_path, request, monkeypatch, capsys, incoming, outgoing, reason, observed, free, expected):
    """Проверяет итог пробы и безопасный вывод при неполных свидетельствах."""
    monkeypatch.setenv("OLLAMA_TEST_MODEL", "qwen3.5:4b")
    monkeypatch.setenv("OLLAMA_TEST_CASE", "I07-window")
    monkeypatch.setattr(OllamaClient, "_preflight", lambda self: ("0.40.23", "a"*64, "llamacpp"))

    def generate(self, payload):
        """Воспроизводит отказ клиента без сети и системного журнала."""
        self.observed, self.unloaded, self.observation_error = observed, free, None
        self.counts, self.reason = (incoming, outgoing), reason
        self.done = self.api_done = True
        raise LLMError("CONTEXT_LIMIT", "secret")

    monkeypatch.setattr(Probe, "generate", generate)
    if expected:
        test_i01_i09_sequence(tmp_path, request)
    else:
        with pytest.raises(pytest.fail.Exception, match="I07-window не подтверждён"):
            test_i01_i09_sequence(tmp_path, request)
    output = capsys.readouterr().out
    assert ("API_BOUNDARY_UNCONFIRMED" in output) is not expected
    assert "secret" not in output
    assert f"in={incoming} out={outgoing} code=CONTEXT_LIMIT" in output
    assert ("unloaded=yes" if free else "unloaded=unknown") in output
    if not expected:
        gap = observed - incoming - outgoing if observed else "unknown"
        assert f"gap={gap} done=True reason=" in output
