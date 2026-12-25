"""Проверка обоих файлов конфигурации."""

from pathlib import Path

import pytest
import yaml

from sdlc_platform.llm import LLMError, create_client
from sdlc_platform.llm.config import load_profile

ROOT = Path(__file__).resolve().parents[3] / "configs"
CONFIG = ROOT / "llm.yaml"
CHOICE = ROOT / "pbiqg.yaml"


def test_u01_profiles():
    """Зафиксированы начальные параметры всех моделей."""
    client = yaml.safe_load(CONFIG.read_text())["clients"]["ollama"]
    assert client["base_url"] == "http://127.0.0.1:11434"
    assert client["lifecycle"] == dict(unload_timeout_seconds=30, unload_poll_interval_seconds=1)
    assert client["models"] == {
        name: dict(timeout_seconds=900, temperature=0, context_window=size,
                   max_output_tokens=4096, think=False, keep_alive=0)
        for name, size in [("qwen3.5:4b", 16384), ("qwen3.5:9b", 8192), ("gemma4:12b", 8192)]
    }
    assert load_profile(CONFIG, CHOICE).model == "qwen3.5:4b"


@pytest.mark.parametrize("content", [None, "[", "clients: {}\nclients: {}", "clients: {x: 1, x: 2}",
                                     "!!python/object:secret {}", "clients: {<<: {}}"])
def test_u03_yaml(tmp_path, content):
    """Файлы с ошибками не имеют запасного профиля."""
    path = tmp_path / "bad"
    if content:
        path.write_text(content)
    with pytest.raises(LLMError) as caught:
        create_client(path, CHOICE)
    assert caught.value.code == "CONFIG_ERROR"
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("field,value", [
    ("timeout_seconds", True), ("temperature", "0"), ("unknown", 1), ("think", 0),
    ("keep_alive", False), ("timeout_seconds", None), ("temperature", float("inf")),
    ("temperature", float("nan")), ("temperature", -1), ("context_window", 0),
    ("max_output_tokens", 8192), ("max_output_tokens", 9000), ("keep_alive", 1),
    ("unload_timeout_seconds", 0), ("unload_poll_interval_seconds", 31),
    ("unload_poll_interval_seconds", float("nan")), ("unload_timeout_seconds", True),
    *(("base_url", u) for u in ["https://127.0.0.1", "http://example.org", "http://127.0.0.1/",
                                "http://secret@127.0.0.1", "http://127.0.0.1?", "http://[::1]#",
                                "http://127.0.0.1:65536", "http://0.0.0.0"]),
])
def test_u04_u05_u06_values(tmp_path, field, value):
    """Даже невыбранный профиль обязан быть полным."""
    data = yaml.safe_load(CONFIG.read_text())
    client = data["clients"]["ollama"]
    section = client["models"]["gemma4:12b"]
    if field.startswith("unload"):
        section = client["lifecycle"]
    if field == "base_url":
        section = client
    if value is None:
        del section[field]
    else:
        section[field] = value
    path = tmp_path / "bad"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(LLMError) as caught:
        create_client(path, CHOICE)
    assert caught.value.code == "CONFIG_ERROR"
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("key", ["timeout_seconds", "unload_timeout_seconds", "unload_poll_interval_seconds"])
@pytest.mark.parametrize("value", [10**400, 10**12, float("inf")])
def test_timeout_range(key, value):
    """Непредставимые интервалы отклоняются при создании профиля."""
    from dataclasses import replace

    with pytest.raises(LLMError) as caught:
        replace(load_profile(CONFIG, CHOICE), **{key: value})
    assert caught.value.code == "CONFIG_ERROR"


@pytest.mark.parametrize("key,value", [
    ("runner", "*"), ("runner", None), ("digest", "a"*63), ("ollama_version", "latest"),
    ("model", "unknown:4b"), ("context_window", 8192), ("max_output_tokens", True),
    ("think", 0), ("evidence", ""), ("extra", 1), ("duplicate", True), ("list", {}),
])
def test_verification_yaml(tmp_path, key, value):
    """Ошибки списка допуска блокируют фабрику."""
    data = yaml.safe_load(CONFIG.read_text())
    row = dict(model="qwen3.5:4b", digest="a"*64, runner="llamacpp", ollama_version="0.0.1",
               context_window=16384, max_output_tokens=4096, think=False, evidence="test")
    rows = [row]
    if key == "duplicate":
        rows.append(dict(row, evidence="other"))
    elif key == "list":
        rows = value
    elif value is None:
        del row[key]
    else:
        row[key] = value
    data["clients"]["ollama"]["compatibility"]["verified_profiles"] = rows
    path = tmp_path / "config"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(LLMError) as caught:
        create_client(path, CHOICE)
    assert caught.value.code == "CONFIG_ERROR"
