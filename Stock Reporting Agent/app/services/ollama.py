"""Client for the native local Ollama API."""

import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class OllamaError(RuntimeError):
    """An Ollama request failed."""


class OllamaUnavailable(OllamaError):
    pass


class OllamaTimeout(OllamaError):
    pass


class OllamaModelUnavailable(OllamaError):
    pass


class OllamaClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self.model = settings.ollama_model
        self._client = httpx.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(
                settings.ollama_read_timeout, connect=settings.ollama_connect_timeout
            ),
            transport=transport,
            trust_env=False,
        )

    def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        try:
            response = self._client.request(method, path, **kwargs)
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("Ollama request timed out: %s", path)
            raise OllamaTimeout("The local Ollama request timed out.") from exc
        except httpx.RequestError as exc:
            logger.warning("Ollama connection failed: %s", type(exc).__name__)
            raise OllamaUnavailable("Could not connect to the local Ollama server.") from exc
        except httpx.HTTPStatusError as exc:
            logger.warning("Ollama returned HTTP %s for %s", exc.response.status_code, path)
            if path == "/api/generate" and exc.response.status_code == 404:
                raise OllamaModelUnavailable(f"Configured model {self.model} is unavailable.") from exc
            raise OllamaError("The local Ollama server returned an error.") from exc
        except ValueError as exc:
            raise OllamaError("Ollama returned invalid JSON.") from exc

        if not isinstance(payload, dict) or payload.get("error"):
            raise OllamaError("Ollama returned an invalid response.")
        return payload

    def check_model(self) -> bool:
        models = self._request("GET", "/api/tags").get("models")
        if not isinstance(models, list) or any(not isinstance(model, dict) for model in models):
            raise OllamaError("Ollama returned an invalid model list.")
        return any(
            model.get("name", model.get("model")) == self.model
            and not model.get("remote_host")
            and not model.get("remote_model")
            for model in models
        )

    def generate(self, prompt: str, *, max_tokens: int = 256) -> str:
        if not self.check_model():
            raise OllamaModelUnavailable(f"Configured model {self.model} is unavailable locally.")
        payload = self._request(
            "POST",
            "/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {"num_predict": max_tokens},
            },
        )
        result = payload.get("response")
        if not isinstance(result, str) or payload.get("done") is not True:
            raise OllamaError("Ollama returned an incomplete generation response.")
        return result

    def close(self) -> None:
        self._client.close()
