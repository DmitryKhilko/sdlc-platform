from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMRequest:
    system_prompt: str
    user_content: str
    response_schema: dict


@dataclass(frozen=True)
class LLMResponse:
    client: str
    model: str
    content: str
    input_tokens: int | None
    output_tokens: int | None
    elapsed_seconds: float


class LLMClient(Protocol):
    """Синхронный клиент одной генерации."""

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Возвращает исходный текст или возбуждает LLMError."""
        ...


class LLMError(Exception):
    """Технический отказ с отдельной причиной сбоя очистки."""

    def __init__(self, code: str, message: str, client: str | None = None,
                 model: str | None = None, cleanup_error: "LLMError | None" = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.client = client
        self.model = model
        self.cleanup_error = cleanup_error
