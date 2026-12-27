"""Data Cleaning & Preprocessing endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CleaningOperationRequest
from app.services.cleaning_service import (
    apply_cleaning_step,
    get_cleaning_history,
    preview_cleaning_step,
    reset_cleaning_steps,
    undo_cleaning_step,
)


router = APIRouter(prefix="/api/datasets", tags=["Data Cleaning"])


@router.get("/{dataset_id}/clean")
def get_cleaning_status(dataset_id: str, db: Session = Depends(get_db)):
    try:
        return get_cleaning_history(db, dataset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{dataset_id}/clean/preview")
def preview_cleaning(dataset_id: str, payload: CleaningOperationRequest, db: Session = Depends(get_db)):
    try:
        return preview_cleaning_step(db, dataset_id, payload.operation, payload.params)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{dataset_id}/clean")
def apply_cleaning(dataset_id: str, payload: CleaningOperationRequest, db: Session = Depends(get_db)):
    try:
        return apply_cleaning_step(db, dataset_id, payload.operation, payload.params)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{dataset_id}/clean/undo")
def undo_cleaning(dataset_id: str, db: Session = Depends(get_db)):
    try:
        return undo_cleaning_step(db, dataset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{dataset_id}/clean/reset")
def reset_cleaning(dataset_id: str, db: Session = Depends(get_db)):
    try:
        return reset_cleaning_steps(db, dataset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
