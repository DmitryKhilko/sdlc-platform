"""Границы универсального контракта."""

import subprocess
import sys
from dataclasses import FrozenInstanceError

import pytest

from sdlc_platform.llm import LLMResponse


def test_u10_optional_metrics():
    """В общем ответе отсутствие метрики отличается от нуля."""
    response = LLMResponse("test", "model", "", None, None, 0.5)
    assert response.input_tokens is response.output_tokens is None
    with pytest.raises(FrozenInstanceError):
        response.content = "x"


def test_u25_import(tmp_path):
    """Чистый процесс без конфигурации и доступа к сети."""
    subprocess.run([sys.executable, "-c", """
import sys
def audit(event, args):
    if event.startswith("socket.") or (event == "open" and str(args[0]).endswith(".yaml")):
        raise AssertionError(event)
sys.addaudithook(audit)
import sdlc_platform.llm
assert not any("pbiqg" in name for name in sys.modules)
"""], cwd=tmp_path, check=True)
