"""Dataset upload, replacement, profiling, semantic mapping, preview, and download endpoints."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ColumnMapping, Dataset
from app.schemas import ColumnMappingUpdateRequest, DatasetSummary
from app.services.cache_service import invalidate_dataset_cache, make_cache_key
from app.services.cleaning_service import reset_cleaning_steps
from app.services.csv_profiler import (
    detect_encoding_and_delimiter,
    load_csv_from_path,
    profile_dataframe,
    suggest_semantic_mappings,
)
from app.services.filtering import build_available_filters, get_dataset_and_df
from app.services.gdrive_service import (
    default_dataset_id,
    ensure_default_dataset_async,
    get_default_dataset_status_snapshot,
    resolve_active_dataset,
    sync_default_dataset,
)
from app.utils.security import dataframe_to_safe_csv_bytes, mask_pii_text, safe_resolve_path, sanitize_filename, validate_csv_upload
from app.utils.stats_helpers import clean_json


router = APIRouter(prefix="/api/datasets", tags=["Datasets"])


def _to_summary(d: Dataset) -> DatasetSummary:
    return DatasetSummary(
        id=d.id,
        name=d.name,
        original_filename=d.original_filename,
        file_size_bytes=d.file_size_bytes,
        encoding=d.encoding,
        delimiter=d.delimiter,
        row_count=d.row_count,
        col_count=d.col_count,
        cleaned_row_count=d.cleaned_row_count,
        cleaned_col_count=d.cleaned_col_count,
        has_cleaned_version=bool(d.cleaned_path and Path(d.cleaned_path).exists()),
        status=d.status,
        source_type=d.source_type,
        source_file_id=d.source_file_id,
        source_url=d.source_url,
        checksum_sha256=d.checksum_sha256,
        is_default=d.is_default,
        last_synced_at=d.last_synced_at,
        last_sync_error=d.last_sync_error,
        cache_status=d.cache_status,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def _ingest_csv_bytes(
    db: Session,
    raw_bytes: bytes,
    original_filename: str,
    dataset_name: Optional[str] = None,
    existing_dataset: Optional[Dataset] = None,
) -> Dataset:
    clean_name = sanitize_filename(original_filename)
    validate_csv_upload(clean_name, len(raw_bytes), settings.MAX_UPLOAD_MB)
    encoding, delimiter = detect_encoding_and_delimiter(raw_bytes)

    dataset_id = existing_dataset.id if existing_dataset else str(uuid.uuid4())
    storage_file = safe_resolve_path(settings.originals_dir, f"{dataset_id}_{clean_name}")
    storage_file.write_bytes(raw_bytes)

    try:
        df = load_csv_from_path(storage_file, encoding=encoding, delimiter=delimiter)
        profile = profile_dataframe(df)
        suggested_mappings, target_candidates = suggest_semantic_mappings(df, profile["columns"])
        profile["target_candidates"] = target_candidates
    except Exception as exc:
        storage_file.unlink(missing_ok=True)
        raise ValueError(f"Failed to parse or profile CSV: {exc}") from exc

    if existing_dataset:
        # Remove old original file if path changed
        if existing_dataset.original_path and existing_dataset.original_path != str(storage_file):
            Path(existing_dataset.original_path).unlink(missing_ok=True)
        reset_cleaning_steps(db, existing_dataset.id)
        db.query(ColumnMapping).filter(ColumnMapping.dataset_id == existing_dataset.id).delete()
        existing_dataset.name = dataset_name or Path(clean_name).stem
        existing_dataset.original_filename = clean_name
        existing_dataset.file_size_bytes = len(raw_bytes)
        existing_dataset.encoding = encoding
        existing_dataset.delimiter = delimiter
        existing_dataset.row_count = int(df.shape[0])
        existing_dataset.col_count = int(df.shape[1])
        existing_dataset.original_path = str(storage_file)
        existing_dataset.profile_json = profile
        existing_dataset.status = "ready"
        existing_dataset.source_type = "manual_upload"
        existing_dataset.is_default = False
        existing_dataset.cache_status = "manual"
        dataset = existing_dataset
    else:
        dataset = Dataset(
            id=dataset_id,
            name=dataset_name or Path(clean_name).stem,
            original_filename=clean_name,
            file_size_bytes=len(raw_bytes),
            encoding=encoding,
            delimiter=delimiter,
            row_count=int(df.shape[0]),
            col_count=int(df.shape[1]),
            original_path=str(storage_file),
            profile_json=profile,
            status="ready",
        )
        db.add(dataset)

    db.flush()
    for m in suggested_mappings:
        db.add(ColumnMapping(dataset_id=dataset.id, **m))
    db.commit()
    db.refresh(dataset)
    invalidate_dataset_cache(dataset.id)
    return dataset


@router.get("/active")
def get_active_dataset(db: Session = Depends(get_db)):
    """Authoritative endpoint returning the single backend-verified active dataset."""
    ds = resolve_active_dataset(db)
    snap = get_default_dataset_status_snapshot()
    if ds is not None:
        return {
            "active_dataset_id": ds.id,
            "dataset": _to_summary(ds).model_dump(mode="json"),
            "status": "degraded" if snap.get("stale") else "ready",
            "initialization": snap,
        }
    if settings.AUTO_INITIALIZE_DEFAULT_DATASET and settings.DEFAULT_DATASET_SOURCE == "google_drive":
        if snap.get("status") == "idle":
            snap = ensure_default_dataset_async(force_refresh=False)
            if snap.get("dataset_id"):
                ds = resolve_active_dataset(db)
                if ds is not None:
                    return {
                        "active_dataset_id": ds.id,
                        "dataset": _to_summary(ds).model_dump(mode="json"),
                        "status": "degraded" if snap.get("stale") else "ready",
                        "initialization": snap,
                    }
    return {
        "active_dataset_id": snap.get("dataset_id"),
        "dataset": None,
        "status": snap.get("status", "idle"),
        "initialization": snap,
    }


@router.get("/default/status")
def get_default_status():
    snap = get_default_dataset_status_snapshot()
    if settings.AUTO_INITIALIZE_DEFAULT_DATASET and settings.DEFAULT_DATASET_SOURCE == "google_drive":
        if snap.get("status") == "idle":
            return ensure_default_dataset_async(force_refresh=False)
    return snap


@router.post("/default/refresh")
def refresh_default_dataset(sync: bool = Query(default=False)):
    if sync:
        return sync_default_dataset(force_refresh=True, make_active_default=True)
    return ensure_default_dataset_async(force_refresh=True)


@router.post("/default/restore")
def restore_default_dataset(sync: bool = Query(default=False)):
    if sync:
        return sync_default_dataset(force_refresh=False, make_active_default=True)
    return ensure_default_dataset_async(force_refresh=False)


@router.post("/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    try:
        dataset = _ingest_csv_bytes(db, raw_bytes, file.filename or "dataset.csv", dataset_name=name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_dataset_profile(dataset.id, db=db)


@router.post("/{dataset_id}/replace")
async def replace_dataset(
    dataset_id: str,
    file: UploadFile = File(...),
    name: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
):
    existing = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not existing:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    raw_bytes = await file.read()
    try:
        dataset = _ingest_csv_bytes(db, raw_bytes, file.filename or "dataset.csv", dataset_name=name, existing_dataset=existing)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return get_dataset_profile(dataset.id, db=db)


@router.get("")
def list_datasets(db: Session = Depends(get_db)):
    rows = db.query(Dataset).order_by(Dataset.created_at.desc()).all()
    return {"datasets": [_to_summary(d).model_dump() for d in rows]}


def _dataset_not_found(db: Session, dataset_id: str):
    from app.main import DatasetNotFoundError

    active_ds = resolve_active_dataset(db)
    active_id = active_ds.id if active_ds else (default_dataset_id() if os.environ.get("VERCEL") else None)
    return DatasetNotFoundError(dataset_id, active_id)


@router.get("/{dataset_id}")
def get_dataset_summary(
    dataset_id: str,
    db: Session = Depends(get_db),
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset and os.environ.get("VERCEL") and dataset_id == default_dataset_id():
        ensure_default_dataset_async(force_refresh=False)
        db.expire_all()
        dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise _dataset_not_found(db, dataset_id)
    return _to_summary(dataset).model_dump()


@router.get("/{dataset_id}/profile")
def get_dataset_profile(
    dataset_id: str,
    db: Session = Depends(get_db),
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset and os.environ.get("VERCEL") and dataset_id == default_dataset_id():
        ensure_default_dataset_async(force_refresh=False)
        db.expire_all()
        dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise _dataset_not_found(db, dataset_id)
    mappings = db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    return clean_json({
        "dataset": _to_summary(dataset).model_dump(),
        "profile": dataset.profile_json,
        "cleaned_profile": dataset.cleaned_profile_json,
        "mappings": [
            {
                "column_name": m.column_name,
                "semantic_role": m.semantic_role,
                "confidence": m.confidence,
                "confirmed": m.confirmed,
                "inferred_dtype": m.inferred_dtype,
                "rationale": m.rationale,
            }
            for m in mappings
        ],
        "target_candidates": (dataset.profile_json or {}).get("target_candidates", []),
    })


@router.put("/{dataset_id}/mappings")
def update_column_mappings(
    dataset_id: str,
    payload: ColumnMappingUpdateRequest,
    db: Session = Depends(get_db),
):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    existing = {
        m.column_name: m
        for m in db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    }
    for item in payload.mappings:
        if item.column_name in existing:
            row = existing[item.column_name]
            row.semantic_role = item.semantic_role
            row.confidence = item.confidence or ("manual" if item.confirmed else row.confidence)
            row.confirmed = item.confirmed
            row.rationale = item.rationale or ("Confirmed by user" if item.confirmed else row.rationale)
        else:
            db.add(ColumnMapping(
                dataset_id=dataset_id,
                column_name=item.column_name,
                semantic_role=item.semantic_role,
                confidence=item.confidence or "manual",
                confirmed=item.confirmed,
                inferred_dtype=item.inferred_dtype,
                rationale=item.rationale or "User mapping",
            ))
    db.commit()
    invalidate_dataset_cache(dataset_id)
    return get_dataset_profile(dataset_id, db=db)


@router.get("/{dataset_id}/preview")
def preview_dataset(
    dataset_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=5, le=200),
    version: str = Query(default="original"),
    mask_pii: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    try:
        _, df, _, col_profiles = get_dataset_and_df(db, dataset_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    total = int(len(df))
    start = (page - 1) * page_size
    end = start + page_size
    slice_df = df.iloc[start:end].copy()

    if mask_pii and settings.PII_MASKING_ENABLED:
        for col in slice_df.columns:
            if col_profiles.get(col, {}).get("sensitive_pii"):
                slice_df[col] = slice_df[col].map(mask_pii_text)
            elif slice_df[col].dtype == object:
                slice_df[col] = slice_df[col].map(mask_pii_text)

    records = slice_df.where(slice_df.notna(), None).to_dict(orient="records")
    return clean_json({
        "dataset_id": dataset_id,
        "version": version,
        "page": page,
        "page_size": page_size,
        "total_rows": total,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "columns": list(df.columns),
        "rows": records,
    })


@router.get("/{dataset_id}/filters")
def get_dataset_filters(
    dataset_id: str,
    version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    try:
        dataset, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    cid = make_cache_key("filters", dataset_id=dataset_id, version=version, updated=dataset.updated_at, roles=role_map)
    return build_available_filters(df, role_map, col_profiles, cache_id=cid)


@router.get("/{dataset_id}/download")
def download_dataset_csv(
    dataset_id: str,
    version: str = Query(default="original"),
    db: Session = Depends(get_db),
):
    try:
        dataset, df, _, _ = get_dataset_and_df(db, dataset_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if version == "original":
        orig_path = Path(dataset.original_path)
        return FileResponse(
            path=orig_path,
            media_type="text/csv",
            filename=dataset.original_filename,
        )

    csv_bytes = dataframe_to_safe_csv_bytes(df)
    clean_dl_name = f"{Path(dataset.original_filename).stem}_cleaned.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{clean_dl_name}"'},
    )


@router.delete("/{dataset_id}")
def delete_dataset(dataset_id: str, db: Session = Depends(get_db)):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    # Clean disk files safely
    if dataset.original_path:
        Path(dataset.original_path).unlink(missing_ok=True)
    if dataset.cleaned_path:
        Path(dataset.cleaned_path).unlink(missing_ok=True)
    for m in dataset.model_runs:
        if m.artifact_path:
            Path(m.artifact_path).unlink(missing_ok=True)
    for r in dataset.reports:
        if r.file_path:
            Path(r.file_path).unlink(missing_ok=True)

    db.delete(dataset)
    db.commit()
    invalidate_dataset_cache(dataset_id)
    return {"deleted": True, "dataset_id": dataset_id}
