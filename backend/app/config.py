"""Application configuration and controlled storage paths."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_ROOT.parent
_DEFAULT_STORAGE_ROOT = Path("/tmp/storage") if os.environ.get("VERCEL") else (BACKEND_ROOT / "storage")


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Flipkart CSAT Intelligence Platform"
    APP_ENV: str = "development"
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8001

    DATABASE_URL: str = f"sqlite:///{(_DEFAULT_STORAGE_ROOT / 'flipkart_csat.db').as_posix()}"
    STORAGE_DIR: str = str(_DEFAULT_STORAGE_ROOT)
    MAX_UPLOAD_MB: int = 150
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Optional LLM configuration (deterministic fallback runs if unset)
    LLM_PROVIDER: str = "none"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""

    # Runtime analytical guardrails
    MIN_AGENT_SAMPLE_SIZE: int = Field(default=20, ge=1)
    PII_MASKING_ENABLED: bool = True

    # Default Google Drive dataset configuration (server-side only)
    DEFAULT_DATASET_SOURCE: str = "google_drive"
    GOOGLE_DRIVE_FILE_ID: str = "1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg"
    AUTO_INITIALIZE_DEFAULT_DATASET: bool = True
    DEFAULT_DATASET_MAX_SIZE_MB: int = Field(default=50, ge=1)
    DEFAULT_DATASET_CACHE_ENABLED: bool = True
    DEFAULT_DATASET_REFRESH_POLICY: str = "check_on_startup"
    GOOGLE_DRIVE_TIMEOUT_SECONDS: int = Field(default=60, ge=5)
    GOOGLE_DRIVE_RETRY_COUNT: int = Field(default=3, ge=1, le=6)

    @property
    def storage_root(self) -> Path:
        raw = Path(self.STORAGE_DIR)
        if not raw.is_absolute():
            raw = (BACKEND_ROOT / raw).resolve()
        return raw

    @property
    def originals_dir(self) -> Path:
        return self.storage_root / "originals"

    @property
    def cleaned_dir(self) -> Path:
        return self.storage_root / "cleaned"

    @property
    def models_dir(self) -> Path:
        return self.storage_root / "models"

    @property
    def reports_dir(self) -> Path:
        return self.storage_root / "reports"

    @property
    def temp_dir(self) -> Path:
        return self.storage_root / "temp"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def ensure_storage_dirs(self) -> None:
        for d in (
            self.storage_root,
            self.originals_dir,
            self.cleaned_dir,
            self.models_dir,
            self.reports_dir,
            self.temp_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_storage_dirs()

# Ephemeral runtime override (never persisted to disk or returned as plaintext secret)
_runtime_llm_override: dict[str, str] = {}


def set_runtime_llm_config(provider: str, api_key: str | None, model: str | None) -> None:
    """Update in-memory LLM settings without exposing secrets on disk."""
    _runtime_llm_override["provider"] = provider.strip().lower()
    if api_key is not None:
        _runtime_llm_override["api_key"] = api_key.strip()
    if model is not None:
        _runtime_llm_override["model"] = model.strip()


def get_effective_llm_config() -> dict[str, str | bool]:
    """Return effective LLM provider/model and whether a key is present (never raw key)."""
    provider = _runtime_llm_override.get("provider", settings.LLM_PROVIDER).strip().lower()
    api_key = _runtime_llm_override.get("api_key", settings.LLM_API_KEY).strip()
    model = _runtime_llm_override.get("model", settings.LLM_MODEL).strip()
    return {
        "provider": provider or "none",
        "configured": bool(provider and provider != "none" and api_key),
        "model": model,
    }


def get_effective_llm_secret() -> tuple[str, str, str]:
    """Internal helper returning (provider, api_key, model) for backend calls only."""
    provider = _runtime_llm_override.get("provider", settings.LLM_PROVIDER).strip().lower()
    api_key = _runtime_llm_override.get("api_key", settings.LLM_API_KEY).strip()
    model = _runtime_llm_override.get("model", settings.LLM_MODEL).strip()
    return provider, api_key, model
