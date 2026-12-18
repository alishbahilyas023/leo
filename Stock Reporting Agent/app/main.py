"""FastAPI entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.config import Settings, configure_logging
from app.database import Database
from app.services.ollama import OllamaClient

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        config = settings or Settings.from_env()
        configure_logging(config.log_level)
        database = Database(config.database_path)
        try:
            database.initialize()
            client = OllamaClient(config)
            try:
                application.state.database = database
                application.state.ollama = client
                logger.info("PSX reporting agent started with model %s", config.ollama_model)
                yield
            finally:
                client.close()
        finally:
            database.close()

    application = FastAPI(title="PSX Reporting Agent", version="0.1.0", lifespan=lifespan)
    application.include_router(router)
    return application


app = create_app()
