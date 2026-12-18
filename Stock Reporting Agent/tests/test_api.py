import httpx
import pytest

from app.config import Settings
from app.main import create_app
from app.services.ollama import OllamaClient


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api_client(tmp_path, monkeypatch):
    def ollama_handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
        return httpx.Response(200, json={"response": "Hello from Qwen!", "done": True})

    monkeypatch.setattr("app.main.OllamaClient", lambda settings: OllamaClient(
        settings, transport=httpx.MockTransport(ollama_handler)
    ))
    application = create_app(Settings(database_path=tmp_path / "api.db"))
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        ) as client:
            yield client


@pytest.mark.anyio
async def test_phase_one_endpoints(api_client):
    assert (await api_client.get("/health")).json() == {"status": "ok", "database": "ok"}
    assert (await api_client.get("/health/ollama")).json() == {
        "status": "ok", "model": "qwen2.5:3b", "model_available": True,
    }
    response = await api_client.post("/api/test-llm", json={"prompt": "Hello"})
    assert response.status_code == 200
    assert response.json() == {"model": "qwen2.5:3b", "response": "Hello from Qwen!"}
    assert (await api_client.post("/api/test-llm", json={"prompt": "  "})).status_code == 422


@pytest.mark.anyio
async def test_unreachable_ollama_returns_service_unavailable(tmp_path, monkeypatch):
    def unreachable(request):
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr("app.main.OllamaClient", lambda settings: OllamaClient(
        settings, transport=httpx.MockTransport(unreachable)
    ))
    application = create_app(Settings(database_path=tmp_path / "api.db"))
    async with application.router.lifespan_context(application):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        ) as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/health/ollama")).status_code == 503
            assert (await client.post("/api/test-llm", json={"prompt": "Hello"})).status_code == 503
