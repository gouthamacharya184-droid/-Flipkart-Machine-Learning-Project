"""Overview Dashboard & Customer Satisfaction Intelligence endpoints."""

from __future__ import annotations

import logging
import os
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ColumnMapping, Dataset
from app.schemas import GlobalFilterParams
from app.services.analytics_service import compute_overview_dashboard, compute_satisfaction_intelligence
from app.services.cache_service import (
    get_cached_response,
    get_persistent_cache,
    make_cache_key,
    set_cached_response,
    set_persistent_cache,
)
from app.services.filtering import apply_global_filters, get_dataset_and_df
from app.services.gdrive_service import default_dataset_id, ensure_default_dataset_async, resolve_active_dataset


logger = logging.getLogger("flipkart_csat.analytics")
router = APIRouter(prefix="/api/datasets", tags=["Analytics"])
fast_router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


def _has_active_filters(filters: GlobalFilterParams) -> bool:
    return bool(
        filters.date_start
        or filters.date_end
        or filters.csat_min is not None
        or filters.csat_max is not None
        or (filters.search_text and filters.search_text.strip())
        or any(bool(v) for v in (filters.filters or {}).values())
    )


def _get_role_map_fast(db: Session, dataset_id: str) -> dict[str, str]:
    mappings = db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    role_map: dict[str, str] = {}
    for m in mappings:
        if m.semantic_role != "unmapped":
            if m.semantic_role not in role_map or m.confirmed:
                role_map[m.semantic_role] = m.column_name
    return role_map


def _dataset_not_found(db: Session, dataset_id: str):
    from app.main import DatasetNotFoundError

    active_ds = resolve_active_dataset(db)
    active_id = active_ds.id if active_ds else (default_dataset_id() if os.environ.get("VERCEL") else None)
    return DatasetNotFoundError(dataset_id, active_id)


def _get_or_compute_overview_fast(db: Session, dataset_id: str, version: str = "original") -> tuple[dict, str, str | None]:
    """Return (overview_payload, cache_source['memory'|'disk'|'computed'], cached_at_iso) without reading CSV on cache hit."""
    t0 = time.perf_counter()
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds and os.environ.get("VERCEL") and dataset_id == default_dataset_id():
        ensure_default_dataset_async(force_refresh=False)
        db.expire_all()
        ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise _dataset_not_found(db, dataset_id)

    role_map = _get_role_map_fast(db, dataset_id)
    ns = f"overview_{version}"
    cached, src, cached_at = get_persistent_cache(dataset_id, ns, ds.updated_at, role_map, ds.checksum_sha256)
    if cached is not None:
        logger.info("Overview cache HIT (%s) dataset=%s in %.1f ms", src, dataset_id, (time.perf_counter() - t0) * 1000)
        return cached, src or "disk", cached_at

    dataset, df, full_role_map, col_profiles = _load_validated_dataset(db, dataset_id, version)
    res = compute_overview_dashboard(df, full_role_map, col_profiles)
    ts = set_persistent_cache(dataset_id, ns, dataset.updated_at, full_role_map, res, dataset.checksum_sha256)
    logger.info("Overview cache MISS (computed) dataset=%s in %.1f ms", dataset_id, (time.perf_counter() - t0) * 1000)
    return res, "computed", ts


@fast_router.get("/overview")
def get_fast_active_overview(
    version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    """Fast Overview endpoint resolving the authoritative active dataset from DB and returning cached analytics."""
    ds = resolve_active_dataset(db)
    if not ds and settings.AUTO_INITIALIZE_DEFAULT_DATASET and settings.DEFAULT_DATASET_SOURCE == "google_drive":
        ensure_default_dataset_async(force_refresh=False)
        db.expire_all()
        ds = resolve_active_dataset(db)
    if not ds:
        raise HTTPException(status_code=404, detail="No active dataset registered yet.")
    payload, src, cached_at = _get_or_compute_overview_fast(db, ds.id, version)
    return {
        **payload,
        "dataset_id": ds.id,
        "cache_hit": src in ("memory", "disk"),
        "cache_source": src,
        "cached_at": cached_at,
    }


def _load_validated_dataset(db: Session, dataset_id: str, version: str):
    if not dataset_id or not dataset_id.strip():
        raise HTTPException(status_code=400, detail="Dataset ID must not be empty.")
    did = dataset_id.strip()
    try:
        return get_dataset_and_df(db, did, version)
    except KeyError as exc:
        if os.environ.get("VERCEL") and did == default_dataset_id():
            ensure_default_dataset_async(force_refresh=False)
            db.expire_all()
            try:
                return get_dataset_and_df(db, did, version)
            except KeyError:
                pass
        logger.warning("Analytics lookup failed: dataset '%s' not found.", did)
        raise _dataset_not_found(db, did) from exc
    except FileNotFoundError as exc:
        logger.error("Analytics file missing for dataset '%s': %s", dataset_id, exc)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Unexpected error loading dataset '%s' for analytics.", dataset_id)
        raise HTTPException(status_code=500, detail=f"Failed to load dataset for analytics: {exc}") from exc


@router.get("/{dataset_id}/overview")
def get_overview(
    dataset_id: str,
    version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    if not dataset_id or not dataset_id.strip():
        raise HTTPException(status_code=400, detail="Dataset ID must not be empty.")
    res, _src, _ts = _get_or_compute_overview_fast(db, dataset_id.strip(), version)
    return res


@router.post("/{dataset_id}/overview")
def get_overview_filtered(
    dataset_id: str,
    filters: GlobalFilterParams,
    db: Session = Depends(get_db),
):
    if not dataset_id or not dataset_id.strip():
        raise HTTPException(status_code=400, detail="Dataset ID must not be empty.")
    if not _has_active_filters(filters):
        res, _src, _ts = _get_or_compute_overview_fast(db, dataset_id.strip(), filters.dataset_version)
        return res

    dataset, df, role_map, col_profiles = _load_validated_dataset(db, dataset_id, filters.dataset_version)
    cid = make_cache_key(
        "overview", dataset_id=dataset_id, updated=dataset.updated_at, roles=role_map, f=filters.model_dump()
    )
    cached = get_cached_response(cid)
    if cached is not None:
        return cached
    filtered = apply_global_filters(
        df,
        role_map,
        col_profiles,
        date_column=filters.date_column,
        date_start=filters.date_start,
        date_end=filters.date_end,
        filters=filters.filters,
        csat_min=filters.csat_min,
        csat_max=filters.csat_max,
        search_text=filters.search_text,
    )
    res = compute_overview_dashboard(filtered, role_map, col_profiles)
    set_cached_response(cid, res)
    return res


@router.get("/{dataset_id}/analytics")
def get_satisfaction_analytics(
    dataset_id: str,
    version: str = Query(default="original"),
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
    db: Session = Depends(get_db),
):
    dataset, df, role_map, _ = _load_validated_dataset(db, dataset_id, version)
    cid = make_cache_key(
        "analytics", dataset_id=dataset_id, version=version, updated=dataset.updated_at, roles=role_map, min_n=min_agent_samples
    )
    cached = get_cached_response(cid)
    if cached is not None:
        return cached
    res = compute_satisfaction_intelligence(df, role_map, min_agent_samples=min_agent_samples)
    set_cached_response(cid, res)
    return res


@router.post("/{dataset_id}/analytics")
def get_satisfaction_analytics_filtered(
    dataset_id: str,
    filters: GlobalFilterParams,
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
    db: Session = Depends(get_db),
):
    dataset, df, role_map, col_profiles = _load_validated_dataset(db, dataset_id, filters.dataset_version)
    cid = make_cache_key(
        "analytics",
        dataset_id=dataset_id,
        updated=dataset.updated_at,
        roles=role_map,
        min_n=min_agent_samples,
        f=filters.model_dump(),
    )
    cached = get_cached_response(cid)
    if cached is not None:
        return cached
    filtered = apply_global_filters(
        df,
        role_map,
        col_profiles,
        date_column=filters.date_column,
        date_start=filters.date_start,
        date_end=filters.date_end,
        filters=filters.filters,
        csat_min=filters.csat_min,
        csat_max=filters.csat_max,
        search_text=filters.search_text,
    )
    res = compute_satisfaction_intelligence(filtered, role_map, min_agent_samples=min_agent_samples)
    set_cached_response(cid, res)
    return res
