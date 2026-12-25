"""Чтение и строгая проверка полных профилей."""

import math
import re
from threading import TIMEOUT_MAX
from dataclasses import dataclass, replace
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .client import LLMError


def _invalid(field: str) -> LLMError:
    return LLMError("CONFIG_ERROR", f"Ошибка конфигурации в {field}.")


class _Loader(yaml.SafeLoader):
    """Не допускает слияния, ссылок и повторных ключей."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}
        for key, value in node.value:
            name = self.construct_object(key)
            if not isinstance(name, str) or name in result:
                raise _invalid(f"YAML, строка {key.start_mark.line + 1}")
            result[name] = self.construct_object(value, deep=True)
        return result


def _read(path: Path, section: str) -> dict:
    """Заменяет сообщения парсера, содержащие фрагменты файла."""
    try:
        return yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
    except LLMError as error:
        raise _invalid(f"{section}, {error.message}") from None
    except (OSError, yaml.YAMLError, ValueError, TypeError, OverflowError, RecursionError) as error:
        mark = getattr(error, "problem_mark", None)
        raise _invalid(section + (f", строка {mark.line + 1}" if mark else "")) from None


def _fields(data: dict, path: str, names: str) -> None:
    """Проверяет обязательные поля и позицию неизвестного ключа."""
    if not isinstance(data, dict):
        raise _invalid(path)
    for key in names.split():
        if key not in data:
            raise _invalid(f"{path}.{key}")
    for index, key in enumerate(data, 1):
        if key not in names.split():
            raise _invalid(f"{path}, неизвестное поле № {index}")


def _number(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _endpoint(url: str) -> None:
    """Разрешает только числовые адреса loopback без DNS."""
    try:
        if isinstance(url, str) and re.fullmatch(r"http://(?:[0-9.]+|\[[0-9a-fA-F:]+\])(?::\d{1,5})?", url):
            parsed = urlsplit(url)
            if ip_address(parsed.hostname).is_loopback and parsed.port != 0:
                return
    except ValueError:
        pass
    raise _invalid("clients.ollama.base_url")


@dataclass(frozen=True)
class Verification:
    """Свидетельство проверки конкретного сочетания сервера, весов и параметров."""

    ollama_version: str
    model: str
    digest: str
    runner: str
    context_window: int
    max_output_tokens: int
    think: bool
    evidence: str
    manifest_runner: str

    def matches(self, profile: "Profile") -> bool:
        """Не переносит допуск на изменённый профиль."""
        return (self.model, self.context_window, self.max_output_tokens, self.think) == (
            profile.model, profile.context_window, profile.max_output_tokens, profile.think
        )


def _verified(config: dict, profiles: dict) -> tuple[Verification, ...]:
    """Проверяет все записи, включая неактивные модели."""
    path = "clients.ollama.compatibility"
    _fields(config, path, "verified_profiles")
    rows = config["verified_profiles"]
    if type(rows) is not list:
        raise _invalid(path)
    result = {}
    for index, row in enumerate(rows):
        field = f"{path}.verified_profiles[{index}]"
        names = "ollama_version model digest runner context_window max_output_tokens think evidence"
        if isinstance(row, dict) and "manifest_runner" in row:
            names += " manifest_runner"
        _fields(row, field, names)
        for name, pattern in (
            ("ollama_version", r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9][a-zA-Z0-9.-]*)?"),
            ("digest", "[a-f0-9]{64}"),
            ("runner", "[a-z0-9][a-z0-9_-]*"),
            ("evidence", "[a-zA-Z0-9][a-zA-Z0-9_./:#-]*"),
        ):
            if not isinstance(row[name], str) or not re.fullmatch(pattern, row[name]):
                raise _invalid(f"{field}.{name}")
        manifest = row.get("manifest_runner", row["runner"])
        if not isinstance(manifest, str) or (manifest and not re.fullmatch("[a-z0-9][a-z0-9_-]*", manifest)):
            raise _invalid(field)
        item = Verification(**(row | {"manifest_runner": manifest}))
        if (not isinstance(item.model, str) or item.model not in profiles
                or type(item.context_window) is not int or type(item.max_output_tokens) is not int
                or type(item.think) is not bool or not item.matches(profiles[item.model])):
            raise _invalid(field)
        key = item.ollama_version, item.model, item.digest, item.manifest_runner
        if key in result:
            raise _invalid(field)
        result[key] = item
    return tuple(result.values())


@dataclass(frozen=True)
class Profile:
    """Полный профиль одной локальной модели."""

    model: str
    base_url: str
    unload_timeout_seconds: float
    unload_poll_interval_seconds: float
    timeout_seconds: int
    temperature: float
    context_window: int
    max_output_tokens: int
    think: bool
    keep_alive: int
    verified_profiles: tuple[Verification, ...] = ()

    def __post_init__(self) -> None:
        _endpoint(self.base_url)
        for key in ("unload_timeout_seconds", "unload_poll_interval_seconds"):
            value = getattr(self, key)
            if not _number(value) or not 0 < value <= TIMEOUT_MAX:
                raise _invalid("clients.ollama.lifecycle." + key)
        if self.unload_poll_interval_seconds > self.unload_timeout_seconds:
            raise _invalid("clients.ollama.lifecycle.unload_poll_interval_seconds")
        if not isinstance(self.model, str) or not re.fullmatch(r"[\w.-]+:[\w.-]+", self.model, re.ASCII):
            raise _invalid("clients.ollama.models")
        path = f"clients.ollama.models.{self.model}."
        for key in ("timeout_seconds", "context_window", "max_output_tokens"):
            value = getattr(self, key)
            if type(value) is not int or value <= 0:
                raise _invalid(path + key)
        if self.timeout_seconds > TIMEOUT_MAX:
            raise _invalid(path + "timeout_seconds")
        if self.max_output_tokens >= self.context_window:
            raise _invalid(path + "max_output_tokens")
        if not _number(self.temperature) or self.temperature < 0:
            raise _invalid(path + "temperature")
        if type(self.think) is not bool:
            raise _invalid(path + "think")
        if type(self.keep_alive) is not int or self.keep_alive != 0:
            raise _invalid(path + "keep_alive")


def load_profile(config_path: Path, selection_path: Path) -> Profile:
    """Проверяет оба YAML и все профили, возвращает выбранный."""
    choice = _read(selection_path, "selection")
    _fields(choice, "selection", "llm")
    selection = choice["llm"]
    _fields(selection, "llm", "active_client active_model")
    for key, value in selection.items():
        if not isinstance(value, str) or not value.strip():
            raise _invalid("llm." + key)
    model = selection["active_model"]
    if selection["active_client"] != "ollama":
        raise LLMError("UNSUPPORTED_CLIENT", "Клиент llm.active_client не поддерживается.",
                       selection["active_client"], model)
    try:
        data = _read(config_path, "config")
        _fields(data, "config", "clients")
        _fields(data["clients"], "clients", "ollama")
        client = data["clients"]["ollama"]
        _fields(client, "clients.ollama", "base_url lifecycle models compatibility")
        _fields(client["lifecycle"], "clients.ollama.lifecycle",
                "unload_timeout_seconds unload_poll_interval_seconds")
        models = client["models"]
        if not isinstance(models, dict) or not models:
            raise _invalid("clients.ollama.models")
        profiles = {}
        for index, (name, settings) in enumerate(models.items(), 1):
            _fields(settings, f"clients.ollama.models[{index}]",
                    "timeout_seconds temperature context_window max_output_tokens think keep_alive")
            profiles[name] = Profile(name, client["base_url"], **client["lifecycle"], **settings)
        verified = _verified(client["compatibility"], profiles)
        if model not in profiles:
            raise LLMError("UNSUPPORTED_MODEL", "Для llm.active_model нет профиля.")
        return replace(profiles[model], verified_profiles=verified)
    except LLMError as error:
        error.client, error.model = "ollama", model
        raise
