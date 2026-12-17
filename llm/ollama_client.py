"""Client for the local Ollama HTTP API."""

import http.client
import json
import re
import socket
from collections.abc import Iterator
from contextlib import suppress
from threading import Event, Thread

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

    def __init__(self, model: str, *, keep_alive: str = "1m") -> None:
        if not re.fullmatch(
            r"[a-z0-9][a-z0-9_.-]*(?:/[a-z0-9][a-z0-9_.-]*)?:[a-z0-9][a-z0-9_.-]*",
            model,
        ) or model.endswith((":cloud", "-cloud")):
            raise OllamaError("Choose a local model with an explicit tag, such as qwen2.5:1.5b.")
        if not re.fullmatch(r"qwen[0-9][a-z0-9_.-]*", model.split(":", 1)[0].split("/")[-1]):
            raise OllamaError("LEO supports local Qwen models only.")
        self.model = model
        self.keep_alive = keep_alive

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
        if self.model not in self.installed_models():
            raise OllamaError(f"Model {self.model} requires installed local GGUF weights. Run ollama pull {self.model}.")

    def installed_models(self) -> list[str]:
        """List installed local Qwen weights, excluding cloud models and aliases."""
        models = self._request("/api/tags", HEALTH_TIMEOUT).get("models")
        if not isinstance(models, list):
            raise OllamaError("Ollama returned an invalid model list.")
        local = []
        for model in models:
            if not isinstance(model, dict) or not isinstance(model.get("name"), str):
                continue
            try:
                OllamaClient(model["name"])
            except OllamaError:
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
                continue
            family = details.get("family")
            if family is not None and (
                not isinstance(family, str) or not family.casefold().startswith("qwen")
            ):
                continue
            local.append(model["name"])
        return sorted(set(local))

    def capabilities(self) -> frozenset[str]:
        result = self._request("/api/show", HEALTH_TIMEOUT, {"model": self.model})
        if result.get("remote_host") or result.get("remote_model"):
            raise OllamaError("Choose a model with local weights.")
        return frozenset(item for item in result.get("capabilities", []) if isinstance(item, str))

    def warm(self) -> None:
        """Ask Ollama to load the usual chat context without generating a reply."""
        self._request("/api/chat", 45, {
            "model": self.model, "messages": [], "stream": False, "keep_alive": self.keep_alive,
            "options": {"num_ctx": CONTEXT_TOKENS},
        })

    def chat(self, messages: list[dict[str, str]], *, schema: dict | None = None) -> str:
        """Generate one non-streaming reply for the supplied conversation."""
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": CONTEXT_TOKENS, "num_predict": OUTPUT_TOKENS},
        }
        if schema is not None:
            body["format"] = schema
            body["options"].update(temperature=0, num_ctx=4096, num_predict=384)
        data = self._request("/api/chat", CHAT_TIMEOUT if schema is None else 20, body)
        message = data.get("message")
        answer = message.get("content") if isinstance(message, dict) else None
        if data.get("done") is not True or not isinstance(answer, str) or not answer.strip():
            raise OllamaError("Ollama returned an empty or invalid answer. Try asking again.")
        return answer.strip()

    def stream_chat(self, messages: list[dict], cancel: Event, *, workspace=False) -> Iterator[str]:
        """Yield local Ollama NDJSON content until done or canceled."""
        connection = http.client.HTTPConnection(OLLAMA_HOST, OLLAMA_PORT, timeout=30)
        finished = Event()
        payload = {
            "model": self.model, "messages": messages, "stream": True, "keep_alive": "5m",
            "options": {"num_ctx": CONTEXT_TOKENS, "num_predict": min(OUTPUT_TOKENS, 128)},
        }
        if workspace:
            payload["keep_alive"] = self.keep_alive
            payload["options"]["num_predict"] = OUTPUT_TOKENS
            payload["think"] = False
        try:
            if cancel.is_set():
                return
            connection.request("POST", "/api/chat", json.dumps(payload), {"Content-Type": "application/json"})
            stream_socket = connection.sock

            def interrupt_read():
                while not finished.wait(0.05):
                    if cancel.is_set():
                        with suppress(OSError):
                            stream_socket.shutdown(socket.SHUT_RDWR)
                        return

            if stream_socket is not None:
                Thread(target=interrupt_read, daemon=True, name="LEO stream cancellation").start()
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OllamaError(f"Ollama returned HTTP {response.status}. Check the local model.")
                while not cancel.is_set():
                    line = response.readline(1024 * 1024)
                    if cancel.is_set():
                        return
                    if not line:
                        raise OllamaError("Ollama ended its response early.")
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise OllamaError("Ollama could not finish the streamed reply.")
                    message = chunk.get("message", {}).get("content", "")
                    if message and not cancel.is_set():
                        if not isinstance(message, str):
                            raise ValueError("Invalid message")
                        yield message
                    if chunk.get("done") is True:
                        return
        except (OSError, http.client.HTTPException, ValueError, AttributeError) as exc:
            if not cancel.is_set():
                raise OllamaError("The Ollama stream failed. Check the local service and retry.") from exc
        finally:
            finished.set()
            connection.close()
