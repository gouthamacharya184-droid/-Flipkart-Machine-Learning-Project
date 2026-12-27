"""Reports & Exports endpoints: PDF generation, report history, metrics CSV, and high-DPI chart PNGs."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import MLModelRun, ReportRecord
from app.schemas import GenerateReportRequest
from app.services.report_service import generate_executive_pdf_report, render_backend_chart_png
from app.utils.security import dataframe_to_safe_csv_bytes, safe_resolve_path
from app.utils.stats_helpers import clean_json


router = APIRouter(prefix="/api/reports", tags=["Reports & Exports"])


@router.get("")
def list_reports(
    dataset_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(ReportRecord)
    if dataset_id:
        q = q.filter(ReportRecord.dataset_id == dataset_id)
    rows = q.order_by(ReportRecord.created_at.desc()).all()
    return clean_json({
        "reports": [
            {
                "id": r.id,
                "dataset_id": r.dataset_id,
                "model_id": r.model_id,
                "filename": r.filename,
                "sections": r.sections_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    })


@router.get("/download/{report_id}")
def download_existing_report(report_id: str, db: Session = Depends(get_db)):
    row = db.query(ReportRecord).filter(ReportRecord.id == report_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Report record not found.")
    path = safe_resolve_path(settings.reports_dir, Path(row.file_path).name)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report PDF missing on disk.")
    return FileResponse(path=path, media_type="application/pdf", filename=row.filename)


@router.post("/{dataset_id}/generate")
def generate_report_metadata(
    dataset_id: str,
    payload: GenerateReportRequest,
    db: Session = Depends(get_db),
):
    try:
        return generate_executive_pdf_report(
            db=db,
            dataset_id=dataset_id,
            dataset_version=payload.dataset_version,
            model_id=payload.model_id,
            min_agent_samples=payload.min_agent_samples,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Report generation failed: {exc}") from exc


@router.get("/{dataset_id}/pdf")
def generate_and_download_pdf(
    dataset_id: str,
    dataset_version: str = Query(default="original"),
    model_id: Optional[str] = Query(default=None),
    min_agent_samples: int = Query(default=settings.MIN_AGENT_SAMPLE_SIZE, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        info = generate_executive_pdf_report(
            db=db,
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            model_id=model_id,
            min_agent_samples=min_agent_samples,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Report generation failed: {exc}") from exc

    return FileResponse(
        path=Path(info["file_path"]),
        media_type="application/pdf",
        filename=info["filename"],
    )


@router.get("/{dataset_id}/metrics-csv")
def export_model_metrics_csv(dataset_id: str, db: Session = Depends(get_db)):
    runs = (
        db.query(MLModelRun)
        .filter(MLModelRun.dataset_id == dataset_id, MLModelRun.status == "completed")
        .order_by(MLModelRun.created_at.desc())
        .all()
    )
    if not runs:
        raise HTTPException(status_code=404, detail="No completed model runs found for this dataset.")

    rows = []
    for r in runs:
        m = r.metrics_json or {}
        cv = m.get("cv") or {}
        rows.append({
            "model_id": r.id,
            "algorithm": r.display_name,
            "dataset_version": r.dataset_version,
            "target_column": r.target_column,
            "train_rows": m.get("train_rows"),
            "test_rows": m.get("test_rows"),
            "split_strategy": m.get("split_strategy_used"),
            "accuracy": m.get("accuracy"),
            "precision_macro": m.get("precision_macro"),
            "recall_macro": m.get("recall_macro"),
            "f1_macro": m.get("f1_macro"),
            "precision_weighted": m.get("precision_weighted"),
            "recall_weighted": m.get("recall_weighted"),
            "f1_weighted": m.get("f1_weighted"),
            "roc_auc": m.get("roc_auc"),
            "cv_mean_f1_macro": cv.get("mean_f1_macro"),
            "cv_std_f1_macro": cv.get("std_f1_macro"),
            "duration_seconds": r.duration_seconds,
            "is_selected": r.is_selected,
            "selection_reason": r.selection_reason,
            "created_at": r.created_at.isoformat(),
        })
    csv_bytes = dataframe_to_safe_csv_bytes(pd.DataFrame(rows))
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="model_metrics_{dataset_id[:8]}.csv"'},
    )


@router.get("/{dataset_id}/chart-png")
def export_chart_png(
    dataset_id: str,
    chart_key: str = Query(...),
    version: str = Query(default="original"),
    model_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    try:
        png_bytes = render_backend_chart_png(db, dataset_id, chart_key, version, model_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{chart_key}_{dataset_id[:8]}.png"'},
    )
