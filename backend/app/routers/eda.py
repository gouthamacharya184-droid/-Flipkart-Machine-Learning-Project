"""Exploratory Data Analysis & Dynamic Chart endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CustomChartRequest, GlobalFilterParams
from app.services.cache_service import get_cached_response, make_cache_key, set_cached_response
from app.services.eda_service import build_custom_chart, generate_eda_report
from app.services.filtering import apply_global_filters, get_dataset_and_df


router = APIRouter(prefix="/api/datasets", tags=["EDA"])


@router.get("/{dataset_id}/eda")
def get_eda_default(
    dataset_id: str,
    version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    try:
        dataset, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    cid = make_cache_key("eda", dataset_id=dataset_id, version=version, updated=dataset.updated_at, roles=role_map)
    cached = get_cached_response(cid)
    if cached is not None:
        return cached
    res = generate_eda_report(df, role_map, col_profiles)
    set_cached_response(cid, res)
    return res


@router.post("/{dataset_id}/eda")
def get_eda_filtered(
    dataset_id: str,
    filters: GlobalFilterParams,
    db: Session = Depends(get_db),
):
    try:
        dataset, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, filters.dataset_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    cid = make_cache_key(
        "eda", dataset_id=dataset_id, updated=dataset.updated_at, roles=role_map, f=filters.model_dump()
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
    res = generate_eda_report(filtered, role_map, col_profiles)
    set_cached_response(cid, res)
    return res


@router.post("/{dataset_id}/eda/chart")
def generate_custom_chart(
    dataset_id: str,
    payload: CustomChartRequest,
    db: Session = Depends(get_db),
):
    try:
        _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, payload.dataset_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if payload.filters:
        df = apply_global_filters(
            df,
            role_map,
            col_profiles,
            date_column=payload.filters.date_column,
            date_start=payload.filters.date_start,
            date_end=payload.filters.date_end,
            filters=payload.filters.filters,
            csat_min=payload.filters.csat_min,
            csat_max=payload.filters.csat_max,
            search_text=payload.filters.search_text,
        )

    try:
        return build_custom_chart(
            df=df,
            col_profiles=col_profiles,
            chart_type=payload.chart_type,
            x_column=payload.x_column,
            y_column=payload.y_column,
            group_column=payload.group_column,
            agg=payload.agg,
            date_granularity=payload.date_granularity,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
