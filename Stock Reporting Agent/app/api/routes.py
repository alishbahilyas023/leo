"""Phase 1 API endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy.exc import SQLAlchemyError

from app.services.ollama import (
    OllamaError,
    OllamaModelUnavailable,
    OllamaTimeout,
    OllamaUnavailable,
)

logger = logging.getLogger(__name__)
router = APIRouter()


class TestLLMRequest(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


def ollama_http_error(exc: OllamaError) -> HTTPException:
    logger.warning("Ollama operation failed: %s", exc)
    if isinstance(exc, OllamaTimeout):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, (OllamaUnavailable, OllamaModelUnavailable)):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/health")
def health(request: Request) -> dict:
    try:
        request.app.state.database.check_connection()
    except SQLAlchemyError as exc:
        logger.exception("Database health check failed")
        raise HTTPException(status_code=503, detail="The local database is unavailable.") from exc
    return {"status": "ok", "database": "ok"}


@router.get("/health/ollama")
def ollama_health(request: Request) -> dict:
    client = request.app.state.ollama
    try:
        if not client.check_model():
            raise OllamaModelUnavailable(f"Configured model {client.model} is unavailable locally.")
    except OllamaError as exc:
        raise ollama_http_error(exc) from exc
    return {"status": "ok", "model": client.model, "model_available": True}


@router.post("/api/test-llm")
def test_llm(body: TestLLMRequest, request: Request) -> dict:
    client = request.app.state.ollama
    try:
        response = client.generate(body.prompt)
    except OllamaError as exc:
        raise ollama_http_error(exc) from exc
    return {"model": client.model, "response": response}
