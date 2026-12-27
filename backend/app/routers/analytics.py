"""Overview Dashboard & Customer Satisfaction Intelligence endpoints."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas import GlobalFilterParams
from app.services.analytics_service import compute_overview_dashboard, compute_satisfaction_intelligence
from app.services.cache_service import get_cached_response, make_cache_key, set_cached_response
from app.services.filtering import apply_global_filters, get_dataset_and_df


logger = logging.getLogger("flipkart_csat.analytics")
router = APIRouter(prefix="/api/datasets", tags=["Analytics"])


def _load_validated_dataset(db: Session, dataset_id: str, version: str):
    if not dataset_id or not dataset_id.strip():
        raise HTTPException(status_code=400, detail="Dataset ID must not be empty.")
    try:
        return get_dataset_and_df(db, dataset_id.strip(), version)
    except KeyError as exc:
        logger.warning("Analytics lookup failed: dataset '%s' not found.", dataset_id)
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found.") from exc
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
    dataset, df, role_map, col_profiles = _load_validated_dataset(db, dataset_id, version)
    cid = make_cache_key("overview", dataset_id=dataset_id, version=version, updated=dataset.updated_at, roles=role_map)
    cached = get_cached_response(cid)
    if cached is not None:
        return cached
    res = compute_overview_dashboard(df, role_map, col_profiles)
    set_cached_response(cid, res)
    return res


@router.post("/{dataset_id}/overview")
def get_overview_filtered(
    dataset_id: str,
    filters: GlobalFilterParams,
    db: Session = Depends(get_db),
):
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
