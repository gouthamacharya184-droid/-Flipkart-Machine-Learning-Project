"""Health check and runtime settings diagnostics endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.config import get_effective_llm_config, set_runtime_llm_config, settings
from app.schemas import LLMConfigRequest
from app.services.ml_service import _HAS_SHAP, _HAS_XGBOOST


router = APIRouter(tags=["Health & Settings"])


@router.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database_backend": "postgresql" if "postgres" in settings.DATABASE_URL else "sqlite",
        "capabilities": {
            "xgboost": _HAS_XGBOOST,
            "shap": _HAS_SHAP,
            "llm": get_effective_llm_config(),
        },
    }


@router.get("/api/settings")
def get_settings_info():
    return {
        "app_name": settings.APP_NAME,
        "max_upload_mb": settings.MAX_UPLOAD_MB,
        "min_agent_sample_size": settings.MIN_AGENT_SAMPLE_SIZE,
        "pii_masking_enabled": settings.PII_MASKING_ENABLED,
        "database_backend": "postgresql" if "postgres" in settings.DATABASE_URL else "sqlite",
        "llm": get_effective_llm_config(),
        "capabilities": {
            "xgboost": _HAS_XGBOOST,
            "shap": _HAS_SHAP,
        },
    }


@router.post("/api/settings/llm")
def configure_runtime_llm(payload: LLMConfigRequest):
    set_runtime_llm_config(payload.provider, payload.api_key, payload.model)
    return {
        "message": "Runtime LLM configuration updated for current server session.",
        "llm": get_effective_llm_config(),
    }
