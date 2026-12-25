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
