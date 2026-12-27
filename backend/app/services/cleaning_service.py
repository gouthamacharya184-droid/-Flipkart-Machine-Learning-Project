"""Non-destructive data cleaning & preprocessing engine with preview diff, undo, and reset."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.config import settings
from app.models import CleaningStep, Dataset
from app.services.cache_service import invalidate_dataset_cache
from app.services.csv_profiler import load_csv_from_path, profile_dataframe
from app.utils.security import safe_resolve_path
from app.utils.stats_helpers import clean_json, iqr_outlier_bounds


LEAKAGE_SAFE_OPS = {
    "drop_duplicates": True,
    "drop_missing_rows": True,
    "preserve_missing_indicator": True,
    "normalize_text": True,
    "parse_dates": True,
    "drop_columns": True,
    "log_transform": True,
    # Statistical transforms below fit across rows; ML Lab fits inside training folds separately
    "impute_missing": False,
    "handle_outliers": False,
    "encode_categorical": False,
    "scale_numeric": False,
}


def _apply_operation_to_df(df: pd.DataFrame, operation: str, params: Dict[str, Any]) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Execute one cleaning operation deterministically on a copy of df and return (new_df, summary)."""
    out = df.copy()
    rows_before, cols_before = out.shape
    missing_before = int(out.isna().sum().sum())
    details: List[str] = []

    if operation == "drop_duplicates":
        subset = params.get("subset") or None
        if subset:
            subset = [c for c in subset if c in out.columns]
        keep = params.get("keep", "first")
        keep_arg = False if keep == "none" else keep
        before_dups = int(out.duplicated(subset=subset).sum())
        out = out.drop_duplicates(subset=subset, keep=keep_arg).reset_index(drop=True)
        details.append(f"Removed {before_dups} duplicate rows.")

    elif operation == "impute_missing":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        strategy = params.get("strategy", "median")
        fill_val = params.get("fill_value", "Unknown")
        if not cols:
            raise ValueError("Select at least one valid column for imputation.")
        for col in cols:
            miss_cnt = int(out[col].isna().sum())
            if miss_cnt == 0:
                continue
            if strategy in ("mean", "median"):
                num_s = pd.to_numeric(out[col], errors="coerce")
                val = float(num_s.mean()) if strategy == "mean" else float(num_s.median())
                if np.isnan(val):
                    raise ValueError(f"Column '{col}' has no valid numeric values for {strategy} imputation.")
                out[col] = num_s.fillna(val)
                details.append(f"Imputed {miss_cnt} missing values in '{col}' with {strategy} ({val:.3f}).")
            elif strategy == "mode":
                modes = out[col].dropna().mode()
                if len(modes) == 0:
                    raise ValueError(f"Column '{col}' has no non-null mode value.")
                mode_v = modes.iloc[0]
                out[col] = out[col].fillna(mode_v)
                details.append(f"Imputed {miss_cnt} missing values in '{col}' with mode ('{mode_v}').")
            elif strategy == "constant":
                out[col] = out[col].fillna(fill_val)
                details.append(f"Filled {miss_cnt} missing values in '{col}' with '{fill_val}'.")
            else:
                raise ValueError(f"Unsupported imputation strategy '{strategy}'.")

    elif operation == "drop_missing_rows":
        cols = [c for c in (params.get("columns") or []) if c in out.columns] or None
        how = params.get("how", "any")
        out = out.dropna(subset=cols, how=how).reset_index(drop=True)
        details.append(f"Dropped {rows_before - len(out)} rows with missing values (how='{how}').")

    elif operation == "preserve_missing_indicator":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        if not cols:
            raise ValueError("Select at least one column to add missing-value indicators.")
        for col in cols:
            ind_col = f"{col}_is_missing"
            out[ind_col] = out[col].isna().astype(int)
            details.append(f"Added binary missing indicator '{ind_col}'.")

    elif operation == "handle_outliers":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        method = params.get("method", "iqr")
        action = params.get("action", "cap")
        threshold = float(params.get("threshold", 1.5 if method == "iqr" else 3.0))
        if not cols:
            raise ValueError("Select at least one numerical column for outlier handling.")
        for col in cols:
            num_s = pd.to_numeric(out[col], errors="coerce")
            clean = num_s.dropna()
            if len(clean) < 4:
                continue
            if method == "iqr":
                low, high, _ = iqr_outlier_bounds(clean, factor=threshold)
            else:
                mean_v = float(clean.mean())
                std_v = float(clean.std(ddof=1))
                if std_v <= 1e-12:
                    continue
                low, high = mean_v - threshold * std_v, mean_v + threshold * std_v
            mask_out = (num_s < low) | (num_s > high)
            cnt = int(mask_out.sum())
            if cnt == 0:
                continue
            if action == "cap":
                out[col] = num_s.clip(lower=low, upper=high)
                details.append(f"Capped {cnt} outliers in '{col}' to [{low:.2f}, {high:.2f}] ({method.upper()}).")
            elif action == "remove":
                keep_mask = ~mask_out.fillna(False)
                out = out.loc[keep_mask].reset_index(drop=True)
                details.append(f"Removed {cnt} outlier rows in '{col}' ({method.upper()}).")

    elif operation == "normalize_text":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        lowercase = bool(params.get("lowercase", True))
        strip_ws = bool(params.get("strip_whitespace", True))
        remove_special = bool(params.get("remove_special", False))
        if not cols:
            raise ValueError("Select at least one text/categorical column to normalize.")
        for col in cols:
            mask_valid = out[col].notna()
            s = out.loc[mask_valid, col].astype(str)
            if strip_ws:
                s = s.str.replace(r"\s+", " ", regex=True).str.strip()
            if lowercase:
                s = s.str.lower()
            if remove_special:
                s = s.str.replace(r"[^a-zA-Z0-9\s.,!?-]", "", regex=True).str.strip()
            out.loc[mask_valid, col] = s
            details.append(f"Normalized text in '{col}' (lowercase={lowercase}, strip={strip_ws}).")

    elif operation == "parse_dates":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        if not cols:
            raise ValueError("Select at least one datetime column to parse.")
        for col in cols:
            parsed = pd.to_datetime(out[col], errors="coerce", format="mixed")
            valid_cnt = int(parsed.notna().sum())
            out[col] = parsed.dt.strftime("%Y-%m-%d %H:%M:%S")
            details.append(f"Standardized {valid_cnt} timestamps in '{col}' to ISO format.")

    elif operation == "drop_columns":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        if not cols:
            raise ValueError("Select at least one column to drop.")
        if len(cols) >= out.shape[1]:
            raise ValueError("Cannot drop every column in the dataset.")
        out = out.drop(columns=cols)
        details.append(f"Dropped columns: {', '.join(cols)}.")

    elif operation == "encode_categorical":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        method = params.get("method", "frequency")
        if not cols:
            raise ValueError("Select at least one categorical column to encode.")
        for col in cols:
            if method == "frequency":
                freqs = out[col].astype(str).value_counts(normalize=True)
                out[f"{col}_freq_enc"] = out[col].astype(str).map(freqs).round(5)
                details.append(f"Added frequency-encoded feature '{col}_freq_enc'.")
            elif method == "ordinal":
                cats = sorted(out[col].dropna().astype(str).unique().tolist())
                mapping = {val: idx for idx, val in enumerate(cats)}
                out[f"{col}_ord_enc"] = out[col].astype(str).map(mapping)
                details.append(f"Added ordinal-encoded feature '{col}_ord_enc' ({len(cats)} levels).")
            elif method == "onehot":
                top_vals = out[col].dropna().astype(str).value_counts().head(15).index.tolist()
                for val in top_vals:
                    safe_suffix = "".join(ch if ch.isalnum() else "_" for ch in val)[:24]
                    out[f"{col}__{safe_suffix}"] = (out[col].astype(str) == val).astype(int)
                details.append(f"Added {len(top_vals)} one-hot columns for '{col}'.")

    elif operation == "scale_numeric":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        method = params.get("method", "standard")
        if not cols:
            raise ValueError("Select at least one numerical column to scale.")
        for col in cols:
            num_s = pd.to_numeric(out[col], errors="coerce")
            if method == "standard":
                std = float(num_s.std(ddof=1))
                out[f"{col}_scaled"] = ((num_s - float(num_s.mean())) / std) if std > 1e-12 else 0.0
            elif method == "minmax":
                rng = float(num_s.max() - num_s.min())
                out[f"{col}_scaled"] = ((num_s - float(num_s.min())) / rng) if rng > 1e-12 else 0.0
            elif method == "robust":
                iqr = float(num_s.quantile(0.75) - num_s.quantile(0.25))
                out[f"{col}_scaled"] = ((num_s - float(num_s.median())) / iqr) if iqr > 1e-12 else 0.0
            details.append(f"Added {method}-scaled feature '{col}_scaled'.")

    elif operation == "log_transform":
        cols = [c for c in (params.get("columns") or []) if c in out.columns]
        if not cols:
            raise ValueError("Select at least one numerical column for log1p transform.")
        for col in cols:
            num_s = pd.to_numeric(out[col], errors="coerce")
            if (num_s.dropna() < 0).any():
                raise ValueError(f"Column '{col}' contains negative values; log1p requires non-negative values.")
            out[f"{col}_log1p"] = np.log1p(num_s)
            details.append(f"Added log1p-transformed feature '{col}_log1p'.")

    else:
        raise ValueError(f"Unsupported cleaning operation '{operation}'.")

    rows_after, cols_after = out.shape
    missing_after = int(out.isna().sum().sum())
    summary = clean_json({
        "operation": operation,
        "rows_before": rows_before,
        "rows_after": rows_after,
        "rows_delta": rows_after - rows_before,
        "cols_before": cols_before,
        "cols_after": cols_after,
        "cols_delta": cols_after - cols_before,
        "missing_before": missing_before,
        "missing_after": missing_after,
        "missing_delta": missing_after - missing_before,
        "leakage_safe_for_ml": LEAKAGE_SAFE_OPS.get(operation, True),
        "details": details if details else ["No rows or columns required changes."],
    })
    return out, summary


def _load_current_working_df(dataset: Dataset) -> pd.DataFrame:
    if dataset.cleaned_path and Path(dataset.cleaned_path).exists():
        return load_csv_from_path(Path(dataset.cleaned_path), encoding="utf-8-sig", delimiter=",")
    return load_csv_from_path(Path(dataset.original_path), encoding=dataset.encoding, delimiter=dataset.delimiter)


def preview_cleaning_step(db: Session, dataset_id: str, operation: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Preview a transformation against the current working DataFrame without mutating stored data."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")
    df_before = _load_current_working_df(dataset)
    df_after, summary = _apply_operation_to_df(df_before, operation, params)

    leakage_warning = None
    if not LEAKAGE_SAFE_OPS.get(operation, True):
        leakage_warning = (
            "This statistical transformation computes aggregate parameters across all rows. "
            "It is safe for exploratory cleaned CSV exports; during ML training, the ML Laboratory "
            "re-fits imputation, scaling, and encoding strictly inside training folds to prevent leakage."
        )

    return clean_json({
        "preview": summary,
        "leakage_warning": leakage_warning,
        "sample_before": df_before.head(8).fillna("").to_dict(orient="records"),
        "sample_after": df_after.head(8).fillna("").to_dict(orient="records"),
        "columns_after": list(df_after.columns),
    })


def _rebuild_cleaned_dataset(db: Session, dataset: Dataset) -> None:
    """Deterministically rebuild cleaned CSV from original CSV + ordered active CleaningSteps."""
    active_steps = (
        db.query(CleaningStep)
        .filter(CleaningStep.dataset_id == dataset.id, CleaningStep.active.is_(True))
        .order_by(CleaningStep.step_order.asc())
        .all()
    )
    if not active_steps:
        if dataset.cleaned_path and Path(dataset.cleaned_path).exists():
            Path(dataset.cleaned_path).unlink(missing_ok=True)
        dataset.cleaned_path = None
        dataset.cleaned_row_count = None
        dataset.cleaned_col_count = None
        dataset.cleaned_profile_json = None
        db.commit()
        db.refresh(dataset)
        invalidate_dataset_cache(dataset.id)
        return

    df = load_csv_from_path(Path(dataset.original_path), encoding=dataset.encoding, delimiter=dataset.delimiter)
    for step in active_steps:
        df, summary = _apply_operation_to_df(df, step.operation, step.params_json or {})
        step.summary_json = summary

    cleaned_target = safe_resolve_path(settings.cleaned_dir, f"{dataset.id}_cleaned.csv")
    df.to_csv(cleaned_target, index=False, encoding="utf-8-sig")
    dataset.cleaned_path = str(cleaned_target)
    dataset.cleaned_row_count = int(len(df))
    dataset.cleaned_col_count = int(df.shape[1])
    dataset.cleaned_profile_json = profile_dataframe(df)
    db.commit()
    db.refresh(dataset)
    invalidate_dataset_cache(dataset.id)


def apply_cleaning_step(db: Session, dataset_id: str, operation: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Append a cleaning step, materialize updated cleaned dataset, and preserve original CSV."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")

    df_before = _load_current_working_df(dataset)
    _, summary = _apply_operation_to_df(df_before, operation, params)

    max_order = (
        db.query(CleaningStep)
        .filter(CleaningStep.dataset_id == dataset_id, CleaningStep.active.is_(True))
        .count()
    )
    step = CleaningStep(
        dataset_id=dataset_id,
        step_order=max_order + 1,
        operation=operation,
        params_json=params,
        summary_json=summary,
        leakage_safe_for_ml=LEAKAGE_SAFE_OPS.get(operation, True),
        active=True,
    )
    db.add(step)
    db.commit()

    _rebuild_cleaned_dataset(db, dataset)
    return get_cleaning_history(db, dataset_id)


def undo_cleaning_step(db: Session, dataset_id: str) -> Dict[str, Any]:
    """Remove the latest active cleaning step and deterministically rebuild cleaned dataset."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")
    latest = (
        db.query(CleaningStep)
        .filter(CleaningStep.dataset_id == dataset_id, CleaningStep.active.is_(True))
        .order_by(CleaningStep.step_order.desc())
        .first()
    )
    if latest:
        db.delete(latest)
        db.commit()
    _rebuild_cleaned_dataset(db, dataset)
    return get_cleaning_history(db, dataset_id)


def reset_cleaning_steps(db: Session, dataset_id: str) -> Dict[str, Any]:
    """Clear all cleaning steps and restore clean state matching the untouched original CSV."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")
    db.query(CleaningStep).filter(CleaningStep.dataset_id == dataset_id).delete()
    db.commit()
    _rebuild_cleaned_dataset(db, dataset)
    return get_cleaning_history(db, dataset_id)


def get_cleaning_history(db: Session, dataset_id: str) -> Dict[str, Any]:
    """Return all recorded steps plus original vs cleaned metadata comparison."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")
    steps = (
        db.query(CleaningStep)
        .filter(CleaningStep.dataset_id == dataset_id, CleaningStep.active.is_(True))
        .order_by(CleaningStep.step_order.asc())
        .all()
    )
    return clean_json({
        "dataset_id": dataset_id,
        "original": {
            "row_count": dataset.row_count,
            "col_count": dataset.col_count,
            "completeness_pct": (dataset.profile_json or {}).get("completeness_pct"),
            "duplicate_row_count": (dataset.profile_json or {}).get("duplicate_row_count"),
            "quality_score": (dataset.profile_json or {}).get("quality_score"),
        },
        "cleaned": {
            "exists": bool(dataset.cleaned_path and Path(dataset.cleaned_path).exists()),
            "row_count": dataset.cleaned_row_count if dataset.cleaned_row_count is not None else dataset.row_count,
            "col_count": dataset.cleaned_col_count if dataset.cleaned_col_count is not None else dataset.col_count,
            "completeness_pct": (dataset.cleaned_profile_json or dataset.profile_json or {}).get("completeness_pct"),
            "duplicate_row_count": (dataset.cleaned_profile_json or dataset.profile_json or {}).get("duplicate_row_count"),
            "quality_score": (dataset.cleaned_profile_json or dataset.profile_json or {}).get("quality_score"),
        },
        "steps": [
            {
                "id": s.id,
                "step_order": s.step_order,
                "operation": s.operation,
                "params": s.params_json,
                "summary": s.summary_json,
                "leakage_safe_for_ml": s.leakage_safe_for_ml,
                "created_at": s.created_at.isoformat(),
            }
            for s in steps
        ],
    })
