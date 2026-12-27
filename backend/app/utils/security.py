"""Security utilities: upload validation, path traversal prevention, CSV injection sanitization, PII masking."""

from __future__ import annotations

import io
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd


_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_FORMULA_TRIGGER_RE = re.compile(r"^[\t\r\n ]*[=+\-@]")
_EMAIL_RE = re.compile(r"([a-zA-Z0-9_.+-]{1,3})[a-zA-Z0-9_.+-]*(@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")
_PHONE_RE = re.compile(r"\b(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?(\d{4})\b")


def sanitize_filename(filename: str, fallback: str = "dataset.csv") -> str:
    """Strip directory traversal and unsafe characters from uploaded filenames."""
    base = Path(filename or fallback).name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or fallback


def safe_resolve_path(base_dir: Path, filename: str) -> Path:
    """Resolve a target path strictly inside base_dir, raising ValueError on traversal."""
    base_resolved = base_dir.resolve()
    target = (base_resolved / Path(filename).name).resolve()
    if base_resolved != target.parent and base_resolved not in target.parents:
        raise ValueError("Invalid storage path outside allowed directory.")
    return target


def validate_csv_upload(filename: str, size_bytes: int, max_mb: int) -> None:
    """Validate uploaded file extension and size bounds."""
    if not filename or not filename.lower().endswith(".csv"):
        raise ValueError("Only .csv files are accepted.")
    if size_bytes <= 0:
        raise ValueError("Uploaded CSV file is empty (0 bytes).")
    max_bytes = max_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise ValueError(f"File exceeds maximum allowed size of {max_mb} MB.")


def _is_finite_number_str(val: str) -> bool:
    try:
        num = float(val)
        return math.isfinite(num)
    except ValueError:
        return False


def sanitize_csv_cell(value: Any) -> Any:
    """Protect exported CSV cells from Excel/Calc formula injection."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return value
    if isinstance(value, (int, float)):
        return value
    text = str(value)
    if not text:
        return text
    if _FORMULA_TRIGGER_RE.match(text) and not _is_finite_number_str(text.strip()):
        return "'" + text
    return text


def dataframe_to_safe_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialize DataFrame to UTF-8 CSV bytes with spreadsheet formula injection sanitization."""
    safe_df = df.copy()
    for col in safe_df.columns:
        if pd.api.types.is_object_dtype(safe_df[col]) or pd.api.types.is_string_dtype(safe_df[col]):
            safe_df[col] = safe_df[col].map(sanitize_csv_cell)
    # Also sanitize column header names
    safe_df.columns = [sanitize_csv_cell(str(c)) for c in safe_df.columns]
    buf = io.StringIO()
    safe_df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


def mask_pii_text(value: Any) -> Any:
    """Mask email addresses and phone numbers when rendering previews or diagnostics."""
    if value is None or not isinstance(value, str):
        return value
    masked = _EMAIL_RE.sub(r"\1***\2", value)
    masked = _PHONE_RE.sub(lambda m: "***-***-" + (m.group(2) or "****"), masked)
    return masked
