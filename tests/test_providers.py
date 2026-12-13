import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

from tahsin.providers import ChatClient, ProviderConfig, correction_messages


@pytest.fixture(scope="module")
def application():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.fixture
def api():
    calls = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, self.headers.get("Authorization"), body))
            status, content_type, response = responses.pop(0)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", calls, responses
        finally:
            server.shutdown()
            thread.join()


def run_request(client, config, *, cancel=False, messages=None):
    loop = QEventLoop()
    events = []
    chunks = []

    def done(kind, value):
        events.append((kind, value))
        loop.quit()

    def chunk(value):
        chunks.append(value)
        if cancel:
            request.cancel()
            QTimer.singleShot(50, loop.quit)

    if messages is None:
        messages = correction_messages("C'est corriger.", "Avant.")
    request = client.request(
        config, messages, chunk, lambda value: done("success", value), lambda value: done("error", value)
    )
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(loop.quit)
    watchdog.start(3_000)
    loop.exec()
    assert watchdog.isActive(), "Provider request never completed"
    return events, chunks


def ollama_response():
    return (
        '{"message":{"content":"C’est "},"done":false}\n'
        '{"message":{"content":"corrigé."},"done":false}\n'
        '{"message":{"content":""},"done":true,"done_reason":"stop"}\n'
    ).encode()


def openai_response():
    return (
        ': keepalive\r\n\r\n'
        'data: {"choices":[{"delta":{"role":"assistant"}}]}\r\n\r\n'
        'data: {"choices":[{"delta":{"content":"C’est "}}]}\r\n\r\n'
        'data: {"choices":[{"delta":{"content":"corrigé."}}]}\r\n\r\n'
        'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\r\n\r\n'
        'data: {"choices":[]}\r\n\r\n'
        'data: [DONE]\r\n\r\n'
    ).encode()


@pytest.mark.parametrize(
    "backend,key_name,endpoint,mime,response",
    [
        ("ollama", "TAHSIN_OLLAMA_API_KEY", "/prefix/api/chat", "application/x-ndjson", ollama_response),
        ("openai", "TAHSIN_OPENAI_API_KEY", "/prefix/chat/completions", "text/event-stream", openai_response),
    ],
)
def test_streams_and_reads_only_the_selected_provider_key(
    application, api, monkeypatch, backend, key_name, endpoint, mime, response
):
    root, calls, responses = api
    monkeypatch.setenv("TAHSIN_OLLAMA_API_KEY", "ollama-dummy-key")
    monkeypatch.setenv("TAHSIN_OPENAI_API_KEY", "openai-dummy-key")
    responses.append((200, mime, response()))
    config = ProviderConfig(backend, root + "/prefix/", "proofread-model", 0.2)
    events, chunks = run_request(ChatClient(), config)

    assert chunks == ["C’est ", "corrigé."]
    assert events == [("success", "C’est corrigé.")]
    (path, authorization, body), = calls
    assert path == endpoint
    assert authorization == f"Bearer {os.environ[key_name]}"
    assert body["stream"] is True
    assert body["model"] == "proofread-model"
    assert json.loads(body["messages"][1]["content"]) == {
        "phrase": "C'est corriger.",
        "contexte_à_ne_pas_répéter": "Avant.",
    }
    if backend == "ollama":
        assert body["options"]["temperature"] == 0.2
    else:
        assert "options" not in body and "temperature" not in body


@pytest.mark.parametrize(
    "backend,mime,response",
    [
        ("ollama", "application/x-ndjson", '{"message":{"content":"雨です。"},"done":true}\n'),
        ("openai", "text/event-stream",
         'data: {"choices":[{"delta":{"content":"雨です。"},"finish_reason":"stop"}]}\n\n'),
    ],
)
def test_custom_language_and_context_reach_both_providers(application, api, backend, mime, response):
    root, calls, responses = api
    responses.append((200, mime, response.encode()))
    messages = correction_messages("雨でう。", "今朝です。", language=" 日本語（標準語） ")
    events, _ = run_request(ChatClient(), ProviderConfig(backend, root, "model"), messages=messages)

    assert events == [("success", "雨です。")]
    system, user = calls[0][2]["messages"]
    assert "Do not translate" in system["content"]
    assert "[[TAHSIN_ARABIC_" in system["content"]
    assert json.loads(user["content"]) == {
        "language": "日本語（標準語）", "sentence": "雨でう。", "context": "今朝です。",
    }


def test_custom_language_is_data_and_context_is_optional():
    language = 'العربية "الفصحى"'
    system, user = correction_messages("مرحبا.", language=language, protect_arabic=False)
    assert language not in system["content"]
    assert "[[TAHSIN_ARABIC_" not in system["content"]
    assert json.loads(user["content"]) == {"language": language, "sentence": "مرحبا."}


def test_blank_language_keeps_the_french_default():
    messages = correction_messages("Bonjour.", language="  ")
    assert messages == correction_messages("Bonjour.")
    assert "en français" in messages[0]["content"]
    assert json.loads(messages[1]["content"]) == {"phrase": "Bonjour."}


def test_authentication_error_is_sanitized_and_can_be_retried(application, api, monkeypatch):
    root, calls, responses = api
    monkeypatch.setenv("TAHSIN_OPENAI_API_KEY", "bad-dummy-value")
    responses.extend([
        (401, "application/json", b'{"error":"authorization failed for bad-dummy-value"}'),
        (200, "text/event-stream", openai_response()),
    ])
    client = ChatClient()
    config = ProviderConfig("openai", root, "proofread-model")
    events, chunks = run_request(client, config)
    [(kind, message)] = events
    assert kind == "error" and "Authentication" in message and "dummy" not in message
    assert not chunks

    monkeypatch.delenv("TAHSIN_OPENAI_API_KEY")
    assert run_request(client, config)[0] == [("success", "C’est corrigé.")]
    assert [call[1] for call in calls] == ["Bearer bad-dummy-value", None]


def test_cancel_after_first_chunk_suppresses_callback(application, api, monkeypatch):
    root, _, responses = api
    monkeypatch.delenv("TAHSIN_OLLAMA_API_KEY", raising=False)
    responses.append((200, "application/x-ndjson", ollama_response()))
    events, chunks = run_request(ChatClient(), ProviderConfig(base_url=root), cancel=True)
    assert chunks == ["C’est "]
    assert events == []


def test_partial_stream_is_not_a_correction(application, api):
    root, _, responses = api
    responses.append((200, "text/event-stream", b'data: {"choices":[{"delta":{"content":"Partial"}}]}\n\n'))
    events, chunks = run_request(ChatClient(), ProviderConfig("openai", root, "proofread-model"))
    assert chunks == ["Partial"]
    assert events[0][0] == "error" and "incomplete" in events[0][1]


@pytest.mark.parametrize("base_url", [
    "https://secret-token@example.com/v1",
    "https://example.com/v1?api_key=secret-token",
    "file:///v1",
])
def test_config_errors_are_sanitized_and_asynchronous(application, base_url):
    events, chunks = run_request(ChatClient(), ProviderConfig("openai", base_url, "proofread-model"))
    assert not chunks
    [(kind, message)] = events
    assert kind == "error" and "URL" in message and "secret-token" not in message
