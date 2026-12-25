"""Явный выбор модели."""

from pathlib import Path

import pytest

from sdlc_platform.llm import LLMError, create_client

ROOT = Path(__file__).resolve().parents[3] / "configs"


@pytest.mark.parametrize("model,size", [("qwen3.5:4b", 16384), ("qwen3.5:9b", 8192), ("gemma4:12b", 8192)])
def test_u02_factory(tmp_path, monkeypatch, model, size):
    """Выбор не зависит от рабочего каталога."""
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "choice"
    path.write_text(f"llm:\n  active_client: ollama\n  active_model: {model}")
    p = create_client(ROOT / "llm.yaml", path).profile
    assert (p.model, p.context_window) == (model, size)


@pytest.mark.parametrize("client,model,code", [("other", "x", "UNSUPPORTED_CLIENT"),
                                              ("ollama", "x", "UNSUPPORTED_MODEL"),
                                              ("ollama", "null", "CONFIG_ERROR")])
def test_u06_selection(tmp_path, client, model, code):
    """Неизвестный выбор блокирует создание клиента."""
    path = tmp_path / "choice"
    path.write_text(f"llm:\n  active_client: {client}\n  active_model: {model}")
    with pytest.raises(LLMError) as caught:
        create_client(ROOT / "llm.yaml", path)
    assert caught.value.code == code
