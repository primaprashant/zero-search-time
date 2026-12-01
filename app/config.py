"""Reads env vars (§4) once. Import `settings` everywhere; never call os.getenv elsewhere."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    SEARCH_BACKEND: str
    ONYX_API_URL: str
    ONYX_API_TOKEN: str
    ONYX_ADMIN_TOKEN: str
    ONYX_SEARCH_PATH: str
    AIAND_BASE_URL: str
    AIAND_API_KEY: str
    AIAND_MODEL: str
    LLM_MODE: str
    AGENT_MODE: str
    AGENT_MAX_STEPS: int
    CACHE_MODE: str


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


settings = Settings(
    SEARCH_BACKEND=_env("SEARCH_BACKEND", "stub"),
    ONYX_API_URL=_env("ONYX_API_URL", "http://localhost:3000/api"),
    ONYX_API_TOKEN=_env("ONYX_API_TOKEN"),
    ONYX_ADMIN_TOKEN=_env("ONYX_ADMIN_TOKEN"),
    ONYX_SEARCH_PATH=_env("ONYX_SEARCH_PATH", "auto"),
    AIAND_BASE_URL=_env("AIAND_BASE_URL"),
    AIAND_API_KEY=_env("AIAND_API_KEY"),
    AIAND_MODEL=_env("AIAND_MODEL"),
    LLM_MODE=_env("LLM_MODE", "fake"),
    AGENT_MODE=_env("AGENT_MODE", "single"),
    AGENT_MAX_STEPS=int(_env("AGENT_MAX_STEPS", "4") or "4"),
    CACHE_MODE=_env("CACHE_MODE", "off"),
)
