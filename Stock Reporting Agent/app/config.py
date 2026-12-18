"""Application settings loaded from environment variables and .env."""

import logging
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    database_path: Path = PROJECT_ROOT / "data" / "psx.db"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_connect_timeout: float = 5.0
    ollama_read_timeout: float = 120.0
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        url = urlsplit(self.ollama_base_url)
        if (
            url.scheme != "http"
            or url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or url.username is not None
            or url.password is not None
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
        ):
            raise ValueError("OLLAMA_BASE_URL must be a local HTTP server URL.")
        if (
            not re.fullmatch(r"qwen[\d.]*[\w.-]*:[\w.-]+", self.ollama_model)
            or "cloud" in self.ollama_model.lower()
        ):
            raise ValueError("OLLAMA_MODEL must be a local Qwen model with a tag.")
        for timeout in (self.ollama_connect_timeout, self.ollama_read_timeout):
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("Ollama timeouts must be finite, positive numbers.")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be a standard logging level.")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        defaults = cls()
        database_path = Path(os.getenv("DATABASE_PATH", str(defaults.database_path))).expanduser()
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path
        return cls(
            database_path=database_path,
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", defaults.ollama_base_url).rstrip("/"),
            ollama_model=os.getenv("OLLAMA_MODEL", defaults.ollama_model).strip(),
            ollama_connect_timeout=float(os.getenv("OLLAMA_CONNECT_TIMEOUT", str(defaults.ollama_connect_timeout))),
            ollama_read_timeout=float(os.getenv("OLLAMA_READ_TIMEOUT", str(defaults.ollama_read_timeout))),
            log_level=os.getenv("LOG_LEVEL", defaults.log_level).upper(),
        )


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("app").setLevel(level)
