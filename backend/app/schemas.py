"""Pydantic schemas for request validation and typed API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ColumnMappingItem(BaseModel):
    column_name: str
    semantic_role: str
    confidence: str = "none"
    confirmed: bool = False
    inferred_dtype: str = "unknown"
    rationale: str = ""


class ColumnMappingUpdateRequest(BaseModel):
    mappings: List[ColumnMappingItem]


class DatasetSummary(BaseModel):
    id: str
    name: str
    original_filename: str
    file_size_bytes: int
    encoding: str
    delimiter: str
    row_count: int
    col_count: int
    cleaned_row_count: Optional[int] = None
    cleaned_col_count: Optional[int] = None
    has_cleaned_version: bool = False
    status: str
    source_type: str = "manual_upload"
    source_file_id: Optional[str] = None
    source_url: Optional[str] = None
    checksum_sha256: Optional[str] = None
    is_default: bool = False
    last_synced_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    cache_status: str = "cached"
    created_at: datetime
    updated_at: datetime


class DatasetDetailResponse(BaseModel):
    dataset: DatasetSummary
    profile: Dict[str, Any]
    cleaned_profile: Optional[Dict[str, Any]] = None
    mappings: List[ColumnMappingItem]
    target_candidates: List[Dict[str, Any]] = Field(default_factory=list)


class GlobalFilterParams(BaseModel):
    dataset_version: Literal["original", "cleaned"] = "original"
    date_column: Optional[str] = None
    date_start: Optional[str] = None
    date_end: Optional[str] = None
    filters: Dict[str, List[Any]] = Field(default_factory=dict)
    csat_min: Optional[float] = None
    csat_max: Optional[float] = None
    search_text: Optional[str] = None


class CustomChartRequest(BaseModel):
    dataset_version: Literal["original", "cleaned"] = "original"
    chart_type: Literal[
        "histogram", "boxplot", "violin", "scatter", "bar", "grouped_bar",
        "donut", "pie", "heatmap", "countplot", "timeseries", "line", "area"
    ]
    x_column: str
    y_column: Optional[str] = None
    group_column: Optional[str] = None
    agg: Literal["count", "mean", "median", "sum", "percentage"] = "mean"
    date_granularity: Literal["auto", "day", "week", "month"] = "auto"
    filters: Optional[GlobalFilterParams] = None


class CleaningOperationRequest(BaseModel):
    operation: Literal[
        "drop_duplicates",
        "impute_missing",
        "drop_missing_rows",
        "preserve_missing_indicator",
        "handle_outliers",
        "normalize_text",
        "parse_dates",
        "drop_columns",
        "encode_categorical",
        "scale_numeric",
        "log_transform",
    ]
    params: Dict[str, Any] = Field(default_factory=dict)


class TargetClassMapping(BaseModel):
    mode: Literal["direct", "binned"] = "direct"
    bins: Optional[List[Dict[str, Any]]] = None
    # Each bin item: {"label": "Low", "min": 1.0, "max": 2.0, "include_min": True, "include_max": True}
    positive_label: Optional[str] = None


class TrainModelRequest(BaseModel):
    dataset_id: str
    dataset_version: Literal["original", "cleaned"] = "original"
    target_column: str
    target_confirmed: bool = False
    target_mapping: TargetClassMapping
    feature_columns: List[str] = Field(min_length=1)
    algorithms: List[Literal[
        "logistic_regression",
        "decision_tree",
        "random_forest",
        "gradient_boosting",
        "xgboost",
        "svm",
    ]] = Field(min_length=1)
    test_size: float = Field(default=0.2, ge=0.1, le=0.45)
    random_seed: int = Field(default=42, ge=0, le=999999)
    cv_folds: int = Field(default=5, ge=2, le=10)
    class_balance: Literal["none", "balanced"] = "balanced"
    split_strategy: Literal["stratified", "time", "group"] = "stratified"
    split_column: Optional[str] = None
    deduplicate_split: bool = True
    hyperparameter_tuning: bool = False
    allow_text_features: bool = False
    exclude_leakage_columns: bool = True


class SelectModelRequest(BaseModel):
    reason: Optional[str] = None


class SinglePredictRequest(BaseModel):
    features: Dict[str, Any]


class InsightsQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    dataset_version: Literal["original", "cleaned"] = "original"
    filters: Optional[GlobalFilterParams] = None


class LLMConfigRequest(BaseModel):
    provider: Literal["none", "gemini", "openai", "groq"] = "none"
    api_key: Optional[str] = None
    model: Optional[str] = None


class GenerateReportRequest(BaseModel):
    model_config = ConfigDict(protected_namespaces=())
    dataset_version: Literal["original", "cleaned"] = "original"
    model_id: Optional[str] = None
    include_sections: Optional[List[str]] = None
    min_agent_samples: int = Field(default=20, ge=1, le=500)
