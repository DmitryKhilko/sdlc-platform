"""Протокол и жизненный цикл на искусственном сервере loopback."""

import json
import re
from copy import deepcopy
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from time import monotonic
from unittest.mock import patch

import pytest

from sdlc_platform.llm import LLMError, LLMRequest
from sdlc_platform.llm import ollama_client as api
from sdlc_platform.llm.config import load_profile

ROOT = Path(__file__).resolve().parents[3]
MODEL = "qwen3.5:4b"
SCHEMA = json.loads((ROOT / "prompts/pbiqg/semantic-response.schema.json").read_text())
REQUEST = LLMRequest(" Условие\n", "---\nключ: secret\n---\n# Данные\t ", SCHEMA)
TAG = dict(name=MODEL, digest="a" * 64)
BUSY = dict(models=[TAG])
EMPTY = dict(models=[])
OK = dict(model=MODEL, done=True, done_reason="stop", prompt_eval_count=12288,
          eval_count=10, message={"content": " secret\n"})
ORDER = ["tags", "ps", "version", "show", "chat", "ps"]


@pytest.fixture
def server(monkeypatch):
    """Обслуживает очередь ответов, записывает фактические запросы."""
    calls = []
    replies = [BUSY, EMPTY, {"version": "stub"},
               {"capabilities": ["completion"], "model_info": {"general.architecture": "x",
                                                               "x.context_length": 16384}}, OK, EMPTY]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            calls.append((self.path, self.command, json.loads(body) if body else None,
                          self.headers.get("Content-Type")))
            reply = replies.pop(0)
            if reply is None:
                return
            status, value = reply if isinstance(reply, tuple) else (200, reply)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(value if isinstance(value, bytes) else json.dumps(value).encode())

        do_POST = do_GET

    monkeypatch.setattr(api, "_VERIFIED", {("stub", MODEL, TAG["digest"])})
    p = load_profile(ROOT / "configs/llm.yaml", ROOT / "configs/pbiqg.yaml")
    with HTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = Thread(target=http.serve_forever, args=(0.005,))
        worker.start()
        try:
            yield api.OllamaClient(replace(p, base_url=f"http://127.0.0.1:{http.server_port}",
                                           unload_timeout_seconds=0.3, unload_poll_interval_seconds=0.01)), replies, calls
        finally:
            http.shutdown()
            worker.join()
    assert sum(c[0] == "/api/chat" for c in calls) <= 1


def failure(client, code):
    """U24. Проверяет публичную диагностику при каждом отказе."""
    with pytest.raises(LLMError) as caught:
        client.generate(REQUEST)
    error = caught.value
    assert error.code == code and error.model == MODEL and error.client == "ollama"
    assert re.search("[а-я]", error.message) and "secret" not in str(error)
    return error


@pytest.mark.parametrize("content", [' {"x": 1}\n', "  текст\t", ""])
def test_u07_u08_u09_u10_u16_http(server, content):
    """Первичный запрос и необработанный текст проходят без подмены."""
    client, replies, calls = server
    replies[4] = dict(OK, message={"content": content, "thinking": "не брать"})
    before = deepcopy(REQUEST)
    start = monotonic()
    response = client.generate(REQUEST)
    assert 0 < response.elapsed_seconds <= monotonic() - start
    assert response.model == MODEL and response.client == "ollama"
    assert (response.input_tokens, response.output_tokens) == (12288, 10)
    assert response.content == content and before == REQUEST
    assert [c[0] for c in calls] == ["/api/" + name for name in ORDER]
    assert [c[1] for c in calls] == ["GET", "GET", "GET", "POST", "POST", "GET"]
    assert calls[4][3] == "application/json"
    assert calls[4][2] == dict(model=MODEL, messages=[dict(role="system", content=REQUEST.system_prompt),
                                                     dict(role="user", content=REQUEST.user_content)],
                               stream=False, format=SCHEMA, think=False, keep_alive=0, truncate=False, shift=False,
                               options=dict(num_ctx=16384, num_predict=4096, temperature=0))


@pytest.mark.parametrize("reply,code", [
    (b"secret", "INVALID_RESPONSE"), ([], "INVALID_RESPONSE"), ((500, {}), "INVALID_RESPONSE"),
    ((302, OK), "INVALID_RESPONSE"), ({"error": "secret"}, "LLM_ERROR"),
    (dict(OK, model="other"), "INVALID_RESPONSE"), (dict(OK, done=False), "INVALID_RESPONSE"),
    (dict(OK, done_reason="length"), "CONTEXT_LIMIT"), (dict(OK, done_reason="x"), "INVALID_RESPONSE"),
    (dict(OK, message={"thinking": "secret"}), "INVALID_RESPONSE"),
    (dict(OK, message={"content": 0}), "INVALID_RESPONSE"),
    (dict(OK, message={"content": "", "tool_calls": [{}]}), "INVALID_RESPONSE"),
    (dict(OK, prompt_eval_count=12289), "CONTEXT_LIMIT"), (dict(OK, eval_count=4096), "CONTEXT_LIMIT"),
    (dict(OK, eval_count=9000), "CONTEXT_LIMIT"), (dict(OK, eval_count=True), "CONTEXT_UNVERIFIED"),
    (dict(OK, prompt_eval_count=-1), "CONTEXT_UNVERIFIED"), (dict(OK, context_length=8192), "CONTEXT_UNVERIFIED"),
    ({k: v for k, v in OK.items() if k != "eval_count"}, "CONTEXT_UNVERIFIED"),
    (dict(OK, shifted=True), "CONTEXT_LIMIT"), (dict(OK, truncated=True), "CONTEXT_LIMIT"),
    (None, "LLM_UNAVAILABLE"), ((400, {"error": "input length exceeds context length"}), "CONTEXT_LIMIT"),
])
def test_u11_u12_u13_u18_u22_u23_u24_envelope(server, reply, code):
    """После начала генерации отказ также требует очистки."""
    client, replies, calls = server
    replies[4] = reply
    failure(client, code)
    assert not replies and calls[-1][0] == "/api/ps"


@pytest.mark.parametrize("index,reply,code", [
    (0, EMPTY, "UNSUPPORTED_MODEL"), (0, dict(models=[dict(TAG, remote_host="secret")]), "UNSUPPORTED_MODEL"),
    (1, BUSY, "MODEL_BUSY"), (1, dict(models=[{"name": "other"}]), "MODEL_BUSY"),
    (2, {}, "UNSUPPORTED_CLIENT"), (2, {"version": "unknown"}, "CONTEXT_UNVERIFIED"),
    (3, {}, "UNSUPPORTED_MODEL"), (3, {"remote_model": "x"}, "UNSUPPORTED_MODEL"),
])
def test_u14_u15_u21_u23_preflight(server, index, reply, code):
    """Отказ до генерации исключает и запрос выгрузки."""
    client, replies, calls = server
    replies[index] = reply
    failure(client, code)
    assert [c[0] for c in calls] == ["/api/" + name for name in ORDER[:len(calls)]]
    assert len(calls) <= 4


def test_u17_unload(server):
    """При задержке выгрузки отправляется только пустой запрос выбранной модели."""
    client, replies, calls = server
    replies[5:] = [BUSY, {}, BUSY, EMPTY]
    client.generate(REQUEST)
    assert calls[6][:3] == ("/api/generate", "POST", dict(model=MODEL, keep_alive=0))
    assert not replies


@pytest.mark.parametrize("primary", [True, False])
def test_u19_u20_cleanup(server, primary):
    """Неудачная очистка сохраняет причину исходного сбоя."""
    client, replies, calls = server
    replies[5] = (500, {})
    if primary:
        replies[4] = dict(OK, done=False)
        error = failure(client, "INVALID_RESPONSE")
        assert error.cleanup_error.code == "UNLOAD_ERROR"
        assert error.message == client._invalid().message
    else:
        failure(client, "UNLOAD_ERROR")


@pytest.mark.parametrize("error,code", [(TimeoutError, "TIMEOUT"), (ConnectionRefusedError, "LLM_UNAVAILABLE")])
def test_u13_u18_close(server, error, code):
    """Имитируем сбой отправки после соединения, проверяем закрытие и опрос."""
    client, replies, calls = server
    del replies[4]
    original = api.HTTPConnection.request
    sockets = []

    def send(conn, method, path, *args):
        if path == "/api/chat":
            sockets.append(conn.sock)
            raise error("secret")
        return original(conn, method, path, *args)

    with patch.object(api.HTTPConnection, "request", send):
        assert failure(client, code).cleanup_error.code == "UNLOAD_ERROR"
    assert sockets[0].fileno() == -1 and not replies


def test_u19_deadline(server, monkeypatch):
    """Опрос и запрос выгрузки расходуют один бюджет."""
    client, replies, calls = server
    clock = [0.0]
    deadlines = []

    def exchange(path, body=None, deadline=None):
        deadlines.append(deadline)
        clock[0] += 0.08
        return BUSY if path == "ps" else {}

    monkeypatch.setattr(api, "monotonic", lambda: clock[0])
    monkeypatch.setattr(api, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    monkeypatch.setattr(client, "_api", exchange)
    with pytest.raises(LLMError) as caught:
        client._cleanup()
    assert caught.value.code == "UNLOAD_ERROR"
    assert deadlines == [0.3] * 4


def test_u10_duration(server, monkeypatch):
    """Время измеряется только между началом и завершением обмена chat."""
    client, replies, calls = server
    exchange = client._exchange

    def timed(path, body, deadline):
        data, _ = exchange(path, body, deadline)
        return data, 2.5 if path == "chat" else 100

    monkeypatch.setattr(client, "_exchange", timed)
    assert client.generate(REQUEST).elapsed_seconds == 2.5
