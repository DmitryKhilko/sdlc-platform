"""Общие контракты генерации."""

from .client import LLMClient, LLMError, LLMRequest, LLMResponse
from .factory import create_client

__all__ = ["LLMClient", "LLMError", "LLMRequest", "LLMResponse", "create_client"]
