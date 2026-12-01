"""Voice settings from env vars (VOICE_*), read once. `.env` in the repo root is loaded if present."""
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    VOICE_STT_URL: str = "http://127.0.0.1:8178"
    VOICE_TTS_URL: str = "http://127.0.0.1:8082"
    VOICE_TTS_VOICE: str = "ono_anna"
    VOICE_GATEWAY_URL: str = "ws://127.0.0.1:8765"
    VOICE_LANGUAGE: str = "ja"
    VOICE_TRANSPORT: str = "auto"      # auto | direct | gateway | aiand (STT only; see voice/turn.py)
    VOICE_AIAND_STT_MODEL: str = "nvidia/nvidia-nemotron-3.5-transcribe-30b-a4b"


def _load() -> Settings:
    defaults = Settings()
    return Settings(**{name: os.getenv(name, getattr(defaults, name)).strip()
                       for name in Settings.__dataclass_fields__})


settings = _load()
