"""Synchronized global dataset loading and filtering utilities."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy.orm import Session

from app.models import ColumnMapping, Dataset
from app.services.cache_service import get_cached_dataframe, get_cached_response, make_cache_key, set_cached_response
from app.services.csv_profiler import load_csv_from_path
from app.utils.stats_helpers import clean_json, parse_datetime_series


def get_dataset_and_df(
    db: Session,
    dataset_id: str,
    version: str = "original",
) -> Tuple[Dataset, pd.DataFrame, Dict[str, str], Dict[str, Dict[str, Any]]]:
    """Load requested dataset DataFrame (original or cleaned) plus role->column lookup and profiles."""
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise KeyError(f"Dataset '{dataset_id}' not found.")

    use_cleaned = version == "cleaned" and dataset.cleaned_path and Path(dataset.cleaned_path).exists()
    target_path = Path(dataset.cleaned_path) if use_cleaned else Path(dataset.original_path)
    if not target_path.exists():
        raise FileNotFoundError(f"Stored CSV file for dataset '{dataset_id}' is missing on disk.")

    eff_version = "cleaned" if use_cleaned else "original"
    profile = (dataset.cleaned_profile_json or dataset.profile_json) if use_cleaned else dataset.profile_json

    def _load() -> pd.DataFrame:
        if use_cleaned:
            loaded = load_csv_from_path(target_path, encoding="utf-8-sig", delimiter=",")
        else:
            loaded = load_csv_from_path(target_path, encoding=dataset.encoding, delimiter=dataset.delimiter)
        # Pre-parse datetime columns once and store as clean cached attributes on copy
        for c_prof in (profile or {}).get("columns", []):
            cname = c_prof.get("name")
            if cname in loaded.columns and c_prof.get("inferred_dtype") == "datetime":
                loaded[f"__parsed_dt__{cname}"] = parse_datetime_series(loaded[cname])
        return loaded

    cached_df = get_cached_dataframe(dataset_id, eff_version, target_path, _load)
    # Strip internal cached datetime columns from exposed DataFrame while passing helper lookup via attrs
    dt_cache: Dict[str, pd.Series] = {}
    visible_cols = []
    for c in cached_df.columns:
        if isinstance(c, str) and c.startswith("__parsed_dt__"):
            dt_cache[c[len("__parsed_dt__"):]] = cached_df[c]
        else:
            visible_cols.append(c)

    df = cached_df[visible_cols].copy(deep=False)
    df.attrs["parsed_datetimes"] = dt_cache

    mappings = db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    role_map: Dict[str, str] = {}
    for m in mappings:
        if m.semantic_role != "unmapped" and m.column_name in df.columns:
            if m.semantic_role not in role_map or m.confirmed:
                role_map[m.semantic_role] = m.column_name

    col_profiles = {c["name"]: c for c in (profile or {}).get("columns", [])}
    return dataset, df, role_map, col_profiles


def get_parsed_dt(df: pd.DataFrame, col: str) -> pd.Series:
    """Retrieve pre-parsed datetime Series for col (matching df.index) or parse on demand."""
    cached = df.attrs.get("parsed_datetimes", {}).get(col)
    if cached is not None:
        return cached.loc[df.index]
    return parse_datetime_series(df[col])


def apply_global_filters(
    df: pd.DataFrame,
    role_map: Dict[str, str],
    col_profiles: Dict[str, Dict[str, Any]],
    date_column: Optional[str] = None,
    date_start: Optional[str] = None,
    date_end: Optional[str] = None,
    filters: Optional[Dict[str, List[Any]]] = None,
    csat_min: Optional[float] = None,
    csat_max: Optional[float] = None,
    search_text: Optional[str] = None,
) -> pd.DataFrame:
    """Apply synchronized date, categorical, CSAT range, and text filters to DataFrame."""
    has_any = any([
        date_start,
        date_end,
        bool(filters and any(v for v in filters.values())),
        csat_min is not None,
        csat_max is not None,
        bool(search_text and search_text.strip()),
    ])
    if not has_any:
        return df

    mask = pd.Series(True, index=df.index)

    active_date_col = date_column
    if not active_date_col:
        for candidate_role in ("issue_reported_at", "order_timestamp", "survey_response_date", "issue_responded_at"):
            if candidate_role in role_map and role_map[candidate_role] in df.columns:
                active_date_col = role_map[candidate_role]
                break

    if active_date_col and active_date_col in df.columns and (date_start or date_end):
        dt_series = get_parsed_dt(df, active_date_col)
        mask &= dt_series.notna()
        if date_start:
            start_dt = pd.to_datetime(date_start, errors="coerce")
            if pd.notna(start_dt):
                mask &= dt_series >= start_dt
        if date_end:
            end_dt = pd.to_datetime(date_end, errors="coerce")
            if pd.notna(end_dt):
                if len(date_end.strip()) <= 10:
                    end_dt = end_dt + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
                mask &= dt_series <= end_dt

    if filters:
        for col, allowed_vals in filters.items():
            if col in df.columns and allowed_vals:
                allowed_strs = {str(v) for v in allowed_vals}
                mask &= df[col].astype(str).isin(allowed_strs)

    target_col = role_map.get("target_csat")
    if target_col and target_col in df.columns and (csat_min is not None or csat_max is not None):
        num_target = pd.to_numeric(df[target_col], errors="coerce")
        mask &= num_target.notna()
        if csat_min is not None:
            mask &= num_target >= float(csat_min)
        if csat_max is not None:
            mask &= num_target <= float(csat_max)

    if search_text and search_text.strip():
        needle = search_text.strip().lower()
        remarks_col = role_map.get("customer_remarks")
        if remarks_col and remarks_col in df.columns:
            mask &= df[remarks_col].fillna("").astype(str).str.lower().str.contains(needle, regex=False)
        else:
            obj_cols = [c for c in df.columns if pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c])]
            if obj_cols:
                combined_mask = pd.Series(False, index=df.index)
                for c in obj_cols[:8]:
                    combined_mask |= df[c].fillna("").astype(str).str.lower().str.contains(needle, regex=False)
                mask &= combined_mask

    filtered = df.loc[mask].copy(deep=False)
    filtered.attrs["parsed_datetimes"] = df.attrs.get("parsed_datetimes", {})
    return filtered


def build_available_filters(
    df: pd.DataFrame,
    role_map: Dict[str, str],
    col_profiles: Dict[str, Dict[str, Any]],
    cache_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return dynamic filter options derived strictly from the active dataset columns."""
    if cache_id:
        cached = get_cached_response(cache_id)
        if cached is not None:
            return cached

    date_columns: List[Dict[str, Any]] = []
    for col, prof in col_profiles.items():
        if col in df.columns and prof.get("inferred_dtype") == "datetime":
            dt = get_parsed_dt(df, col).dropna()
            if len(dt) > 0:
                date_columns.append({
                    "column": col,
                    "min_date": dt.min().date().isoformat(),
                    "max_date": dt.max().date().isoformat(),
                })

    priority_roles = [
        ("channel", "Channel"),
        ("category", "Category"),
        ("sub_category", "Subcategory"),
        ("product_category", "Product Category"),
        ("customer_city", "City"),
        ("agent_name", "Agent"),
        ("supervisor", "Supervisor"),
        ("manager", "Manager"),
        ("agent_shift", "Agent Shift"),
        ("tenure_bucket", "Tenure Bucket"),
    ]
    categorical_filters: List[Dict[str, Any]] = []
    seen_cols: set[str] = set()

    for role, label in priority_roles:
        col = role_map.get(role)
        if col and col in df.columns and col not in seen_cols:
            seen_cols.add(col)
            vals = df[col].dropna().astype(str).value_counts().head(100)
            categorical_filters.append({
                "column": col,
                "role": role,
                "label": f"{label} ({col})",
                "options": [{"value": str(k), "count": int(v)} for k, v in vals.items()],
            })

    for col, prof in col_profiles.items():
        if col in seen_cols or col not in df.columns:
            continue
        if prof.get("inferred_dtype") == "categorical" and 2 <= prof.get("unique_count", 0) <= 40:
            seen_cols.add(col)
            vals = df[col].dropna().astype(str).value_counts().head(40)
            categorical_filters.append({
                "column": col,
                "role": "categorical",
                "label": col,
                "options": [{"value": str(k), "count": int(v)} for k, v in vals.items()],
            })

    csat_range = None
    target_col = role_map.get("target_csat")
    if target_col and target_col in df.columns:
        num = pd.to_numeric(df[target_col], errors="coerce").dropna()
        if len(num) > 0:
            csat_range = {
                "column": target_col,
                "min": float(num.min()),
                "max": float(num.max()),
                "unique_values": sorted([float(x) for x in num.unique()[:30]]),
            }

    res = clean_json({
        "date_columns": date_columns,
        "categorical_filters": categorical_filters,
        "csat_range": csat_range,
    })
    if cache_id:
        set_cached_response(cache_id, res)
    return res
