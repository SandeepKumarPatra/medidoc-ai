"""Environment configuration for the voice service (plan Section 2).

Secrets come only from environment variables (or a .env file that is not
committed). Nothing here is logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Repo-root .env first, then voice/.env. Real environment variables always win.
_VOICE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_VOICE_DIR.parent / ".env")
load_dotenv(_VOICE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """All voice service settings, read once from the environment."""

    elevenlabs_api_key: str
    elevenlabs_voice_id: str
    gemini_api_key: str
    llm_model: str
    service_token: str
    backend_url: str
    max_call_seconds: int
    timezone: str
    port: int
    cors_origins: tuple[str, ...]
    idle_seconds: int  # silence before "Are you still there?"; a second silence ends the call

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from os.environ using the plan defaults."""
        origins = os.getenv(
            "VOICE_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost,http://localhost:80",
        )
        return cls(
            elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY", ""),
            elevenlabs_voice_id=os.getenv("ELEVENLABS_VOICE_ID", ""),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            llm_model=os.getenv("VOICE_LLM_MODEL", "gemini-2.5-flash"),
            service_token=os.getenv("VOICE_SERVICE_TOKEN", "change-me"),
            backend_url=os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/"),
            max_call_seconds=int(os.getenv("VOICE_MAX_CALL_SECONDS", "300")),
            timezone=os.getenv("CLINIC_TIMEZONE", "Asia/Kolkata"),
            port=int(os.getenv("VOICE_PORT", "7860")),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            idle_seconds=20,
        )

    def missing_for_call(self) -> list[str]:
        """Names of env vars that must be set before a real call can start."""
        missing = []
        if not self.elevenlabs_api_key:
            missing.append("ELEVENLABS_API_KEY")
        if not self.elevenlabs_voice_id:
            missing.append("ELEVENLABS_VOICE_ID")
        if not self.gemini_api_key:
            missing.append("GEMINI_API_KEY")
        return missing
