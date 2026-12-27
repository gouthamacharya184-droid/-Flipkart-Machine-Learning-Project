"""SQLAlchemy ORM models for datasets, mappings, cleaning steps, ML runs, predictions, and reports."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


class Dataset(Base):
    """Uploaded CSV dataset metadata and controlled file references."""

    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    encoding: Mapped[str] = mapped_column(String(64), nullable=False, default="utf-8")
    delimiter: Mapped[str] = mapped_column(String(16), nullable=False, default=",")
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    col_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cleaned_row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cleaned_col_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_path: Mapped[str] = mapped_column(String(512), nullable=False)
    cleaned_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="manual_upload")
    source_file_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cache_status: Mapped[str] = mapped_column(String(32), nullable=False, default="cached")
    profile_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cleaned_profile_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    mappings: Mapped[list["ColumnMapping"]] = relationship(
        "ColumnMapping", back_populates="dataset", cascade="all, delete-orphan"
    )
    cleaning_steps: Mapped[list["CleaningStep"]] = relationship(
        "CleaningStep", back_populates="dataset", cascade="all, delete-orphan", order_by="CleaningStep.step_order"
    )
    model_runs: Mapped[list["MLModelRun"]] = relationship(
        "MLModelRun", back_populates="dataset", cascade="all, delete-orphan"
    )
    reports: Mapped[list["ReportRecord"]] = relationship(
        "ReportRecord", back_populates="dataset", cascade="all, delete-orphan"
    )


class ColumnMapping(Base):
    """Semantic role assignment for each dataset column."""

    __tablename__ = "column_mappings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    column_name: Mapped[str] = mapped_column(String(255), nullable=False)
    semantic_role: Mapped[str] = mapped_column(String(64), nullable=False, default="unmapped")
    confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    inferred_dtype: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="mappings")


class CleaningStep(Base):
    """Auditable non-destructive preprocessing step applied to a dataset."""

    __tablename__ = "cleaning_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    params_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    leakage_safe_for_ml: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="cleaning_steps")


class MLModelRun(Base):
    """Trained machine learning model run, evaluation, and artifact metadata."""

    __tablename__ = "ml_model_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    dataset_version: Mapped[str] = mapped_column(String(16), nullable=False, default="original")
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    target_column: Mapped[str] = mapped_column(String(255), nullable=False)
    target_mapping_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    feature_columns_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    config_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    leakage_report_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    metrics_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    explainability_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    artifact_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    selection_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="model_runs")
    predictions: Mapped[list["PredictionRecord"]] = relationship(
        "PredictionRecord", back_populates="model_run", cascade="all, delete-orphan"
    )


class PredictionRecord(Base):
    """Single or batch prediction execution audit record."""

    __tablename__ = "prediction_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    model_id: Mapped[str] = mapped_column(String(36), ForeignKey("ml_model_runs.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    input_summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    model_run: Mapped["MLModelRun"] = relationship("MLModelRun", back_populates="predictions")


class ReportRecord(Base):
    """Generated PDF report metadata."""

    __tablename__ = "report_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sections_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="reports")
