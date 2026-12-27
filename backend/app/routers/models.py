"""Machine Learning Laboratory & Prediction Studio endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import MLModelRun, PredictionRecord
from app.schemas import SelectModelRequest, SinglePredictRequest, TrainModelRequest
from app.services.ml_service import (
    inspect_target_variable,
    scan_feature_leakage,
    serialize_model_run,
    start_model_training,
)
from app.services.prediction_service import (
    get_prediction_schema,
    predict_batch_csv,
    predict_single_interaction,
)
from app.utils.security import safe_resolve_path, validate_csv_upload
from app.utils.stats_helpers import clean_json


router = APIRouter(prefix="/api/models", tags=["Machine Learning & Prediction"])


@router.get("/inspect-target")
def inspect_target(
    dataset_id: str = Query(...),
    target_column: str = Query(...),
    dataset_version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    try:
        return inspect_target_variable(db, dataset_id, target_column, dataset_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/leakage-scan")
def leakage_scan(
    dataset_id: str = Query(...),
    target_column: str = Query(...),
    dataset_version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    try:
        return scan_feature_leakage(db, dataset_id, target_column, dataset_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/train")
def train_models(
    payload: TrainModelRequest,
    async_mode: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    config = {
        "test_size": payload.test_size,
        "random_seed": payload.random_seed,
        "cv_folds": payload.cv_folds,
        "class_balance": payload.class_balance,
        "split_strategy": payload.split_strategy,
        "split_column": payload.split_column,
        "deduplicate_split": payload.deduplicate_split,
        "hyperparameter_tuning": payload.hyperparameter_tuning,
        "allow_text_features": payload.allow_text_features,
        "exclude_leakage_columns": payload.exclude_leakage_columns,
    }
    try:
        runs = start_model_training(
            db=db,
            dataset_id=payload.dataset_id,
            dataset_version=payload.dataset_version,
            target_column=payload.target_column,
            target_confirmed=payload.target_confirmed,
            target_mapping=payload.target_mapping.model_dump(),
            feature_columns=payload.feature_columns,
            algorithms=payload.algorithms,
            config=config,
            async_mode=async_mode,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"runs": [serialize_model_run(r) for r in runs]}


@router.get("")
def list_models(
    dataset_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(MLModelRun)
    if dataset_id:
        q = q.filter(MLModelRun.dataset_id == dataset_id)
    rows = q.order_by(MLModelRun.created_at.desc()).all()
    return {"models": [serialize_model_run(r) for r in rows]}


@router.get("/predictions")
def list_predictions(
    dataset_id: Optional[str] = Query(default=None),
    model_id: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(PredictionRecord)
    if dataset_id:
        q = q.filter(PredictionRecord.dataset_id == dataset_id)
    if model_id:
        q = q.filter(PredictionRecord.model_id == model_id)
    rows = q.order_by(PredictionRecord.created_at.desc()).limit(limit).all()
    return clean_json({
        "predictions": [
            {
                "id": r.id,
                "model_id": r.model_id,
                "dataset_id": r.dataset_id,
                "mode": r.mode,
                "input_summary": r.input_summary_json,
                "output_summary": r.output_summary_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    })


@router.get("/batch-download/{filename}")
def download_batch_predictions(filename: str):
    try:
        path = safe_resolve_path(settings.temp_dir, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.exists():
        raise HTTPException(status_code=404, detail="Batch prediction file not found or expired.")
    return FileResponse(path=path, media_type="text/csv", filename=path.name)


@router.get("/{model_id}/evaluate")
def evaluate_model(model_id: str, db: Session = Depends(get_db)):
    run = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Model run not found.")
    return serialize_model_run(run)


@router.post("/{model_id}/select")
def select_champion_model(model_id: str, payload: SelectModelRequest, db: Session = Depends(get_db)):
    target = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Model run not found.")
    if target.status != "completed":
        raise HTTPException(status_code=400, detail="Only completed models can be selected as active champion.")

    peers = db.query(MLModelRun).filter(MLModelRun.dataset_id == target.dataset_id).all()
    for p in peers:
        p.is_selected = p.id == target.id
        if p.id == target.id:
            met = p.metrics_json or {}
            p.selection_reason = payload.reason or (
                f"Manually selected by user (Macro F1={met.get('f1_macro')}, Weighted F1={met.get('f1_weighted')})."
            )
        else:
            p.selection_reason = ""
    db.commit()
    db.refresh(target)
    return serialize_model_run(target)


@router.delete("/{model_id}")
def delete_model(model_id: str, db: Session = Depends(get_db)):
    run = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Model run not found.")
    if run.artifact_path:
        Path(run.artifact_path).unlink(missing_ok=True)
    db.delete(run)
    db.commit()
    return {"deleted": True, "model_id": model_id}


@router.get("/{model_id}/schema")
def get_model_input_schema(model_id: str, db: Session = Depends(get_db)):
    try:
        return get_prediction_schema(db, model_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{model_id}/predict")
def predict_single(model_id: str, payload: SinglePredictRequest, db: Session = Depends(get_db)):
    try:
        return predict_single_interaction(db, model_id, payload.features)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{model_id}/predict-batch")
async def predict_batch(
    model_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    try:
        validate_csv_upload(file.filename or "batch.csv", len(raw_bytes), settings.MAX_UPLOAD_MB)
        return predict_batch_csv(db, model_id, raw_bytes, file.filename or "batch.csv")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
