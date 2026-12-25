"""Локальный REST-клиент Ollama для монопольного последовательного запуска."""

import json
import re
import socket
from contextlib import suppress
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
from threading import Event, Timer
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from urllib.parse import urlsplit

from .client import LLMError, LLMRequest, LLMResponse
from .config import Profile

_OVERFLOW = re.compile(
    r"(?:llama-server (?:chat|completion) error: )?request \(([1-9][0-9]{0,18}) tokens\) "
    r"exceeds the available context size \(([1-9][0-9]{0,18}) tokens\), try increasing it"
)


def _object(pairs: list) -> dict:
    """Дубли ключей делают конверт неоднозначным."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _reject_constant(value: str) -> None:
    raise ValueError


def _interrupt(sock: socket.socket) -> None:
    """Ограничивает полное время обмена даже при непрерывном поступлении байтов."""
    with suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


class OllamaClient:
    """Один вызов владеет сервером от проверки памяти до подтверждения выгрузки."""

    def __init__(self, profile: Profile):
        self.profile = profile

    def _error(self, code: str, message: str) -> LLMError:
        return LLMError(code, message, "ollama", self.profile.model)

    def _invalid(self) -> LLMError:
        return self._error("INVALID_RESPONSE", "Некорректный ответ локального сервера.")

    # Транспорт. У каждого обращения свой сокет, у всей очистки один срок.
    def _api(self, path: str, body: dict | None = None, deadline: float | None = None) -> dict:
        return self._exchange(path, body, deadline)[0]

    def _exchange(self, path: str, body: dict | None, deadline: float | None) -> tuple[dict, float]:
        """Измеряет обмен без сериализации, разбора конверта и очистки."""
        url = urlsplit(self.profile.base_url)
        if deadline is None:
            deadline = monotonic() + self.profile.timeout_seconds
        conn = None
        timer = None
        try:
            conn = HTTPConnection(url.hostname, url.port or 80)
            payload = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            start = monotonic()
            conn.timeout = deadline - start
            if conn.timeout <= 0:
                raise TimeoutError
            conn.connect()
            timer = Timer(max(0, deadline - monotonic()), _interrupt, (conn.sock,))
            timer.start()
            conn.request("GET" if body is None else "POST", "/api/" + path, payload,
                         {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                raw = response.read()
                status = response.status
            finish = monotonic()
            if finish >= deadline:
                raise TimeoutError
        except (OSError, HTTPException) as error:
            if isinstance(error, TimeoutError) or monotonic() >= deadline:
                raise self._error("TIMEOUT", "Истекло время ожидания ответа Ollama.") from None
            if isinstance(error, HTTPException) and not isinstance(error, RemoteDisconnected):
                raise self._invalid() from None
            raise self._error("LLM_UNAVAILABLE", "Нет соединения с Ollama.") from None
        except (TypeError, ValueError, OverflowError, RuntimeError):
            raise self._error("LLM_ERROR", "Невозможно отправить запрос.") from None
        finally:
            if timer:
                timer.cancel()
            if conn:
                with suppress(OSError):
                    conn.close()

        try:
            data = json.loads(raw.decode(), object_pairs_hook=_object, parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            raise self._invalid() from None
        if not isinstance(data, dict) or 300 <= status < 400:
            raise self._invalid()
        if "error" in data:
            reason = data["error"]
            if not isinstance(reason, str):
                raise self._invalid()
            match = _OVERFLOW.fullmatch(reason)
            if path == "chat" and match and int(match[1]) >= int(match[2]):
                raise self._error("CONTEXT_LIMIT", f"Вход содержит {match[1]} токенов при окне {match[2]}.")
            if path == "chat" and reason == "input length exceeds context length":
                raise self._error("CONTEXT_LIMIT", "Сервер отклонил превышение контекста.")
            if "does not support" in reason.lower():
                raise self._error("UNSUPPORTED_MODEL", "Модель не поддерживает требуемую возможность.")
            if "schema" in reason.lower() or "grammar" in reason.lower():
                raise self._error("LLM_ERROR", "Сервер сообщил об ошибке схемы.")
            raise self._error("LLM_ERROR", "Сервер сообщил об ошибке API.")
        if status != 200:
            raise self._invalid()
        if data.get("remote_host") or data.get("remote_model"):
            raise self._error("UNSUPPORTED_MODEL", "Удалённая модель запрещена.")
        return data, finish - start

    def _models(self, path: str, deadline: float | None = None) -> list[dict]:
        items = self._api(path, deadline=deadline).get("models")
        if not isinstance(items, list):
            raise self._invalid()
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                raise self._invalid()
            if item.get("model", item["name"]) != item["name"]:
                raise self._invalid()
        return items

    # Локальность и совместимость
    def _preflight(self) -> tuple[str, str, str]:
        """Проверяет установку, формат весов, доступный контекст и свободную память."""
        p = self.profile
        matches = [m for m in self._models("tags") if m["name"] == p.model]
        unsupported = self._error("UNSUPPORTED_MODEL", "Локальная модель или её возможности не подтверждены.")
        if len(matches) != 1 or "cloud" in p.model.lower():
            raise unsupported
        tag = matches[0]
        digest = tag.get("digest")
        if (tag.get("remote_host") or tag.get("remote_model") or not isinstance(digest, str)
                or not re.fullmatch("[a-f0-9]{64}", digest)):
            raise unsupported
        if self._models("ps"):
            raise self._error("MODEL_BUSY", "В памяти уже есть модель. Запуск остановлен.")
        version = self._api("version").get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9.+_-]+", version):
            raise self._error("UNSUPPORTED_CLIENT", "Не удалось установить версию Ollama.")
        show = self._api("show", {"model": p.model, "options": {"num_ctx": p.context_window}})
        info, caps = show.get("model_info"), show.get("capabilities")
        if not isinstance(info, dict) or not isinstance(caps, list) or "completion" not in caps:
            raise unsupported
        arch = info.get("general.architecture")
        limit = info.get(f"{arch}.context_length")
        if not isinstance(arch, str) or not arch or type(limit) is not int or limit < p.context_window:
            raise self._error("CONTEXT_UNVERIFIED", "Размер контекста модели не подтверждён.")
        self.maximum = limit
        self.planned = show.get("serving_context_length")
        if "serving_context_length" in show and (
            type(self.planned) is not int or not p.context_window <= self.planned <= limit
        ):
            raise self._error("CONTEXT_UNVERIFIED", "Планируемое окно сервера не соответствует профилю.")
        details = show.get("details")
        runner = details.get("runner", "") if isinstance(details, dict) else None
        if not isinstance(runner, str) or (runner and not re.fullmatch("[a-z0-9][a-z0-9_-]*", runner)):
            raise self._error("CONTEXT_UNVERIFIED", "Не определён исполнитель модели.")
        return version, digest, runner

    def _verify(self, version: str, digest: str, runner: str) -> str:
        """Допускает только проверенную конфигурацию до отправки данных."""
        for v in self.profile.verified_profiles:
            if (v.matches(self.profile) and (v.ollama_version, v.digest, v.manifest_runner)
                    == (version, digest, runner)):
                return v.runner
        raise self._error("CONTEXT_UNVERIFIED", "Версия и модель не проверены на усечение и сдвиг.")

    def _observe(self, stop: Event, deadline: float, digest: str, runner: str) -> int | None:
        """Снимает один снимок загруженной модели до автоматической выгрузки."""
        while not stop.wait(0.25) and monotonic() < deadline:
            loaded = self._models("ps", min(deadline, monotonic() + self.profile.unload_timeout_seconds))
            if not loaded:
                continue
            item = loaded[0]
            size = item.get("context_length")
            if (len(loaded) == 1 and item["name"] == self.profile.model and item.get("digest") == digest
                    and item.get("runner") == runner and type(size) is int and 0 < size <= self.maximum
                    and (self.planned is None or self.planned == size)):
                return size
            raise self._error("CONTEXT_UNVERIFIED", "Не совпадают параметры загруженной модели.")
        return None

    def _chat(self, body, digest, runner):
        """Завершает наблюдение до очистки даже при отказе HTTP."""
        deadline = monotonic() + self.profile.timeout_seconds
        stop = Event()
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                observation = pool.submit(self._observe, stop, deadline, digest, runner)
                try:
                    result = self._exchange("chat", body, deadline)
                finally:
                    stop.set()
                    try:
                        self.observed = observation.result()
                    except LLMError as error:
                        self.observation_error = error
                if self.observation_error:
                    raise self.observation_error
                return result
        except (RuntimeError, OverflowError, OSError):
            raise self._error("LLM_ERROR", "Не удалось измерить контекст.") from None

    # Контекст и завершение
    def _result(self, data: dict, elapsed: float) -> LLMResponse:
        p = self.profile
        msg = data.get("message")
        if (data.get("model") != p.model or not isinstance(msg, dict)
                or msg.get("role", "assistant") != "assistant"
                or any(key in obj for obj in (msg, data) for key in ("tool_calls", "tool_call", "function_call"))):
            raise self._invalid()
        limit = self._error("CONTEXT_LIMIT", "Исчерпан лимит генерации или контекста.")
        if data.get("done_reason") == "length" or any(
            data.get(k) for k in ("truncated", "shifted", "context_shifted", "input_truncated")
        ):
            raise limit
        if data.get("done") is not True or data.get("done_reason") != "stop" or not isinstance(msg.get("content"), str):
            raise self._invalid()
        incoming, outgoing = data.get("prompt_eval_count"), data.get("eval_count")
        actual = self.observed
        if (any(type(n) is not int or n < 0 for n in (incoming, outgoing, actual))
                or not incoming or actual < p.context_window
                or (actual > p.context_window and self.planned != actual)
                or ("context_length" in data and (type(data["context_length"]) is not int
                                                  or data["context_length"] != actual))):
            raise self._error("CONTEXT_UNVERIFIED", "Нет достоверных метрик контекста.")
        if (incoming > p.context_window - p.max_output_tokens or outgoing >= p.max_output_tokens
                or incoming + outgoing > p.context_window):
            raise limit
        return LLMResponse("ollama", p.model, msg["content"], incoming, outgoing, elapsed)

    def _cleanup(self) -> None:
        """Запрашивает выгрузку не более одного раза и проверяет память."""
        p = self.profile
        deadline = monotonic() + p.unload_timeout_seconds
        sent = False
        try:
            while monotonic() < deadline:
                loaded = self._models("ps", deadline)
                if monotonic() >= deadline:
                    break
                if not loaded:
                    return
                if any(item["name"] != p.model for item in loaded):
                    break
                if not sent:
                    self._api("generate", {"model": p.model, "keep_alive": 0}, deadline)
                    sent = True
                sleep(max(0, min(p.unload_poll_interval_seconds, deadline - monotonic())))
        except LLMError:
            pass
        raise self._error("UNLOAD_ERROR", "Не удалось подтвердить выгрузку модели.")

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Проводит одну генерацию и сохраняет первичный отказ при сбое очистки."""
        p = self.profile
        self.unloaded = False
        self.observation_error = None
        self.observed = None
        version, digest, runner = self._preflight()
        runner = self._verify(version, digest, runner)
        body = {
            "model": p.model, "stream": False, "format": request.response_schema,
            "messages": [{"role": "system", "content": request.system_prompt},
                         {"role": "user", "content": request.user_content}],
            "options": {"temperature": p.temperature, "num_ctx": p.context_window,
                        "num_predict": p.max_output_tokens},
            "think": p.think, "keep_alive": p.keep_alive, "truncate": False, "shift": False,
        }
        primary = None
        try:
            data, elapsed = self._chat(body, digest, runner)
            result = self._result(data, elapsed)
        except LLMError as error:
            primary = error
        try:
            self._cleanup()
            self.unloaded = primary is None or primary.code not in {"TIMEOUT", "LLM_UNAVAILABLE"}
        except LLMError as cleanup:
            if primary is None:
                raise
            primary.cleanup_error = cleanup
        if primary:
            if primary.code in {"TIMEOUT", "LLM_UNAVAILABLE"} and not primary.cleanup_error:
                primary.cleanup_error = self._error("UNLOAD_ERROR", "Отмена прерванной генерации не подтверждена.")
            raise primary
        return result
