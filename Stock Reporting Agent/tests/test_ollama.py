import json

import httpx
import pytest

from app.config import Settings
from app.services.ollama import (
    OllamaClient, OllamaError, OllamaModelUnavailable, OllamaTimeout, OllamaUnavailable,
)


@pytest.fixture
def make_client():
    clients = []

    def create(handler, model="qwen2.5:3b"):
        client = OllamaClient(Settings(ollama_model=model), transport=httpx.MockTransport(handler))
        clients.append(client)
        return client

    yield create
    for client in clients:
        client.close()


def test_generate_uses_configured_qwen_model(make_client):
    def handler(request):
        if request.url.path == "/api/tags":
            assert request.method == "GET"
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b"}]})
        assert request.method == "POST"
        assert request.url.path == "/api/generate"
        assert json.loads(request.content) == {
            "model": "qwen2.5:1.5b", "prompt": "Hello", "stream": False,
            "options": {"num_predict": 256},
        }
        return httpx.Response(200, json={"response": "Hello!", "done": True})

    client = make_client(handler, "qwen2.5:1.5b")
    assert client.check_model()
    assert client.generate("Hello") == "Hello!"


@pytest.mark.parametrize("models", [[], [{"name": "qwen2.5:3b", "remote_host": "example.com"}]])
def test_unavailable_model_is_not_requested(make_client, models):
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": models})

    client = make_client(handler)
    assert not client.check_model()
    with pytest.raises(OllamaModelUnavailable):
        client.generate("Hello")


@pytest.mark.parametrize("error, expected", [
    (httpx.ConnectError, OllamaUnavailable),
    (httpx.ReadTimeout, OllamaTimeout),
])
def test_connection_failures(make_client, error, expected):
    def handler(request):
        raise error("simulated failure", request=request)

    with pytest.raises(expected):
        make_client(handler).check_model()


@pytest.mark.parametrize("response", [
    httpx.Response(500, json={"error": "server error"}),
    httpx.Response(200, text="not JSON"),
    httpx.Response(200, json={"models": None}),
])
def test_invalid_server_responses(make_client, response):
    with pytest.raises(OllamaError):
        make_client(lambda request: response).check_model()


def test_configuration_from_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:1.5b")
    monkeypatch.setenv("OLLAMA_CONNECT_TIMEOUT", "2.5")
    config = Settings.from_env()
    assert config.ollama_model == "qwen2.5:1.5b"
    assert config.ollama_connect_timeout == 2.5


@pytest.mark.parametrize("overrides", [
    {"ollama_base_url": "https://example.com"},
    {"ollama_model": "other:3b"},
    {"ollama_model": "qwen3:cloud"},
    {"ollama_read_timeout": 0},
])
def test_invalid_configuration(overrides):
    with pytest.raises(ValueError):
        Settings(**overrides)
