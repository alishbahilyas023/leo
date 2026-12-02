"""Client for the local Ollama HTTP API."""

import http.client
import json
import re

from config import (
    CHAT_TIMEOUT,
    CONTEXT_TOKENS,
    HEALTH_TIMEOUT,
    OLLAMA_HOST,
    OLLAMA_PORT,
    OUTPUT_TOKENS,
)


class OllamaError(Exception):
    """A local inference failure with a message for the user."""


class OllamaClient:
    """Check model availability and generate chat replies on loopback."""

    def __init__(self, model: str) -> None:
        if not re.fullmatch(
            r"[a-z0-9][a-z0-9_.-]*(?:/[a-z0-9][a-z0-9_.-]*)?:[a-z0-9][a-z0-9_.-]*",
            model,
        ) or model.endswith((":cloud", "-cloud")):
            raise OllamaError("Choose a local model with an explicit tag, such as qwen2.5:1.5b.")
        if not re.fullmatch(r"qwen[0-9][a-z0-9_.-]*", model.split(":", 1)[0].split("/")[-1]):
            raise OllamaError("LEO supports local Qwen models only.")
        self.model = model

    def _request(self, path: str, timeout: int, body: dict | None = None) -> dict:
        connection = http.client.HTTPConnection(OLLAMA_HOST, OLLAMA_PORT, timeout=timeout)
        try:
            if body is None:
                connection.request("GET", path)
            else:
                connection.request(
                    "POST", path, json.dumps(body), {"Content-Type": "application/json"}
                )
            with connection.getresponse() as response:
                status = response.status
                payload = response.read()
        except TimeoutError as exc:
            raise OllamaError(f"Ollama timed out after {timeout} seconds.") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise OllamaError(
                f"Cannot reach Ollama at {OLLAMA_HOST}:{OLLAMA_PORT}. Open Ollama or run ollama serve."
            ) from exc
        finally:
            connection.close()

        try:
            data = json.loads(payload)
        except ValueError:
            data = None
        if status != 200:
            detail = data.get("error") if isinstance(data, dict) else None
            if status == 404 and isinstance(detail, str) and "model" in detail.lower():
                raise OllamaError(f"Model {self.model} is missing. Run ollama pull {self.model}.")
            message = f"Ollama returned HTTP {status}."
            if isinstance(detail, str) and detail:
                message += f" {detail}"
            raise OllamaError(message)
        if not isinstance(data, dict):
            raise OllamaError("Ollama returned an invalid response.")
        return data

    def check_model(self) -> None:
        """Verify the service is reachable and the selected model has local weights."""
        models = self._request("/api/tags", HEALTH_TIMEOUT).get("models")
        if not isinstance(models, list):
            raise OllamaError("Ollama returned an invalid model list.")
        for model in models:
            if not isinstance(model, dict) or model.get("name") != self.model:
                continue
            details = model.get("details")
            if (
                model.get("remote_host")
                or model.get("remote_model")
                or not isinstance(details, dict)
                or details.get("format") != "gguf"
                or type(model.get("size")) is not int
                or model["size"] <= 0
            ):
                raise OllamaError(f"Model {self.model} must have local GGUF weights.")
            family = details.get("family")
            if family is not None and (
                not isinstance(family, str) or not family.casefold().startswith("qwen")
            ):
                raise OllamaError(f"Model {self.model} must belong to the Qwen family.")
            return
        raise OllamaError(f"Model {self.model} is missing. Run ollama pull {self.model}.")

    def chat(self, messages: list[dict[str, str]]) -> str:
        """Generate one non-streaming reply for the supplied conversation."""
        data = self._request("/api/chat", CHAT_TIMEOUT, {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "1m",
            "options": {"num_ctx": CONTEXT_TOKENS, "num_predict": OUTPUT_TOKENS},
        })
        message = data.get("message")
        answer = message.get("content") if isinstance(message, dict) else None
        if data.get("done") is not True or not isinstance(answer, str) or not answer.strip():
            raise OllamaError("Ollama returned an empty or invalid answer. Try asking again.")
        return answer.strip()
