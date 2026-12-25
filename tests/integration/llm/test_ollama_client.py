"""Последовательные пробы реального сервера на синтетических данных."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from sdlc_platform.llm import LLMError, LLMRequest
from sdlc_platform.llm.config import load_profile
from sdlc_platform.llm.ollama_client import OllamaClient

ROOT = Path(__file__).resolve().parents[3]
SIMPLE = {"type": "object", "required": ["answer"], "additionalProperties": False,
          "properties": {"answer": {"type": "string"}}}


class Probe(OllamaClient):
    """Разрешает только в тесте исследовать ещё не принятый релиз."""

    def _verify(self, version: str, digest: str) -> None:
        if (version, digest) != self.expected:
            pytest.fail("Версия или модель изменилась во время испытания.")

    def _result(self, data, elapsed):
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


@pytest.mark.ollama
def test_i01_i09_sequence(tmp_path):
    """Один цикл исключает продолжение при неопределённой выгрузке."""
    schema = json.loads((ROOT / "prompts/pbiqg/semantic-response.schema.json").read_text())
    failures = []
    selection = tmp_path / "selection.yaml"
    for model in ("qwen3.5:4b", "qwen3.5:9b", "gemma4:12b"):
        selection.write_text(f"llm:\n  active_client: ollama\n  active_model: {model}\n")
        p = load_profile(ROOT / "configs/llm.yaml", selection)
        client = OllamaClient(p)
        client._api("version")
        print("I01", model, p.context_window, p.max_output_tokens)
        try:
            identity = client._preflight()
        except LLMError as error:
            if error.code != "UNSUPPORTED_MODEL":
                raise
            failures.append((model, "I01", error.code))
            continue
        print("I01", identity)
        cases = [
            ("I02", p, SIMPLE, "Верни слово май в поле answer."),
            ("I03", p, schema, "Верни объект с пустым массивом findings."),
            ("I04", p, schema, "Отрази CONTRADICTION с двумя TEXT, укажи разделы и точные цитаты. "
             "Раздел 1. Вход только по паролю. Раздел 2. Вход по паролю запрещён."),
            ("I06", replace(p, context_window=1024, max_output_tokens=128), SIMPLE, " слово" * 10000),
            ("I07-window", replace(p, context_window=1024, max_output_tokens=1023), SIMPLE,
             "Перечисли в answer без пропусков числа от 1 до 5000 словами. " + " пример" * 400),
            ("I07", replace(p, max_output_tokens=1), SIMPLE, "Запиши числа от одного до ста словами."),
        ]
        for case, profile, fmt, text in cases:
            probe = Probe(profile)
            probe.expected = identity
            probe.reason = None
            probe.counts = (None, None)
            print(model, case, profile.context_window, profile.max_output_tokens)
            try:
                result = probe.generate(LLMRequest("Ответь по заданной схеме JSON.", text, fmt))
            except LLMError as error:
                print(case, error.code, error.message)
                if error.cleanup_error or error.code in {"UNLOAD_ERROR", "MODEL_BUSY", "TIMEOUT", "LLM_UNAVAILABLE"}:
                    pytest.fail(f"{model} {case} {error.code}. Переход к другой модели запрещён.")
                incoming, outgoing = probe.counts
                exhausted = (case == "I07-window" and probe.reason == "length"
                             and type(incoming) is int and type(outgoing) is int
                             and 0 < incoming < 1024 and 0 < outgoing < 1023
                             and incoming + outgoing == 1024)
                print("I05", probe.counts, "окно исчерпано", exhausted)
                expected = error.code == "CONTEXT_LIMIT" and (
                    (case == "I06" and error.message == "Сервер отклонил превышение контекста.")
                    or exhausted or (case == "I07" and probe.reason == "length")
                )
                if not expected:
                    failures.append((model, case, error.code))
            else:
                print("I05", result.model, result.input_tokens, result.output_tokens, result.elapsed_seconds)
                if case in {"I06", "I07", "I07-window"}:
                    failures.append((model, case, "нет отказа"))
                else:
                    issue = _validate(result.content, fmt, case == "I04")
                    if issue:
                        failures.append((model, case, issue))
            if client._models("ps"):
                pytest.fail("I08. Память занята, последовательность остановлена.")
            print("I08", model, case, "память свободна")
        try:
            client._verify(*identity)
        except LLMError as error:
            failures.append((model, "I09", error.message))
    if failures:
        pytest.fail(str(failures))
