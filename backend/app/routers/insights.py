"""AI Business Intelligence & Natural Language Analytics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.schemas import GlobalFilterParams, InsightsQueryRequest
from app.services.filtering import apply_global_filters, get_dataset_and_df
from app.services.insights_service import (
    answer_business_question,
    compute_verified_findings,
    generate_rule_based_insights,
)


router = APIRouter(prefix="/api/datasets", tags=["AI Business Insights"])


@router.get("/{dataset_id}/insights")
def get_insights_default(
    dataset_id: str,
    version: str = Query(default="original"),
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    facts = compute_verified_findings(db, dataset_id, df, role_map, col_profiles, min_agent_samples)
    return generate_rule_based_insights(facts)


@router.post("/{dataset_id}/insights")
def get_insights_filtered(
    dataset_id: str,
    filters: GlobalFilterParams,
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, filters.dataset_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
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
    facts = compute_verified_findings(db, dataset_id, filtered, role_map, col_profiles, min_agent_samples)
    return generate_rule_based_insights(facts)


@router.post("/{dataset_id}/insights/ask")
def ask_insights(
    dataset_id: str,
    payload: InsightsQueryRequest,
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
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
    facts = compute_verified_findings(db, dataset_id, df, role_map, col_profiles, min_agent_samples)
    return answer_business_question(payload.question, facts)
