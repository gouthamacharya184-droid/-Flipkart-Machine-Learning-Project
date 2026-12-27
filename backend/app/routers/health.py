"""Health check and runtime settings diagnostics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import text

from app import database
from app.config import get_effective_llm_config, set_runtime_llm_config, settings
from app.schemas import LLMConfigRequest
from app.services.gdrive_service import get_default_dataset_status_snapshot
from app.services.ml_service import _HAS_SHAP, _HAS_XGBOOST


router = APIRouter(tags=["Health & Settings"])


@router.get("/api/system/initialization-status")
def get_initialization_status():
    """Return real backend initialization state machine snapshot."""
    snap = get_default_dataset_status_snapshot()
    stages = snap.get("stages") or []
    idx = snap.get("stage_index", 0)
    total_stages = max(1, len(stages) - 1)
    if snap.get("status") in ("ready", "degraded"):
        progress = 100
    elif snap.get("status") == "error":
        progress = 0
    else:
        progress = min(99, round((idx / total_stages) * 100))

    row_count = snap.get("row_count")
    return {
        "status": snap.get("status", "idle"),
        "current_stage": snap.get("stage", "initializing_analytics"),
        "message": snap.get("message", ""),
        "progress": progress,
        "dataset_id": snap.get("dataset_id"),
        "dataset_name": snap.get("filename"),
        "records_processed": row_count if snap.get("status") in ("ready", "degraded") else None,
        "total_records": row_count,
        "last_updated": snap.get("last_synced_at"),
        "stale": bool(snap.get("stale", False)),
        "cache_status": snap.get("cache_status"),
        "error": snap.get("error"),
    }


@router.get("/api/health")
def health_check(response: Response):
    db_ok = False
    try:
        with database.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    if not db_ok:
        response.status_code = 503
    return {
        "status": "ok" if db_ok else "degraded",
        "ready": db_ok,
        "version": "1.0.0",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database_backend": "postgresql" if "postgres" in settings.DATABASE_URL else "sqlite",
        "database_connected": db_ok,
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
