"""Создание клиента по явному выбору вызывающей стороны."""

from pathlib import Path

from .client import LLMClient
from .config import load_profile
from .ollama_client import OllamaClient


def create_client(config_path: Path, selection_path: Path) -> LLMClient:
    """Загружает выбранный профиль без обращения к серверу."""
    return OllamaClient(load_profile(config_path, selection_path))
