"""Dataset Intelligence Engine: encoding/delimiter detection, profiling, and semantic role mapping."""

from __future__ import annotations

import csv
import io
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Tuple

import chardet
import numpy as np
import pandas as pd
from charset_normalizer import from_bytes

from app.utils.stats_helpers import clean_json, iqr_outlier_bounds, parse_datetime_series, zscore_outlier_count


_DATE_HINT_RE = re.compile(r"[-/:]|(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b)", re.IGNORECASE)
_NUM_STRIP_RE = re.compile(r"[₹$,%\s,]")
_EMAIL_VAL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_VAL_RE = re.compile(r"^(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}$")
_PLACEHOLDER_STRS = {"null", "none", "n/a", "na", "nan", "nil", "unknown", "-", "--", "?"}

# Semantic role specification: aliases, expected types, and non-negative domain checks
ROLE_ALIASES: Dict[str, List[str]] = {
    "target_csat": [
        "csat score", "csat", "customer satisfaction", "satisfaction score",
        "csat rating", "satisfaction rating", "rating score", "overall satisfaction",
    ],
    "channel": ["channel name", "channel", "service channel", "support channel", "contact channel"],
    "category": ["category", "issue category", "main category", "complaint category", "ticket category"],
    "sub_category": ["sub-category", "subcategory", "sub category", "issue subcategory", "sub issue"],
    "customer_remarks": ["customer remarks", "remarks", "customer feedback", "feedback", "comment", "comments", "review text", "verbatim"],
    "order_timestamp": ["order date time", "order_date_time", "order datetime", "order date", "order timestamp", "ordered at"],
    "issue_reported_at": ["issue reported at", "issue_reported_at", "reported at", "ticket created at", "created at", "issue date"],
    "issue_responded_at": ["issue responded at", "issue_responded_at", "responded at", "response time", "response timestamp", "first response at"],
    "response_status": ["response status", "is responded", "responded status", "issue responded"],
    "survey_response_date": ["survey response date", "survey_response_date", "survey date", "feedback date"],
    "customer_city": ["customer city", "city", "location", "customer location", "region"],
    "product_category": ["product category", "product_category", "product type", "item category", "merchandise category"],
    "item_price": ["item price", "item_price", "price", "product price", "order value", "amount"],
    "handling_time": ["connected handling time", "connected_handling_time", "handling time", "handle time", "aht", "call duration", "resolution duration"],
    "agent_name": ["agent name", "agent_name", "agent", "representative", "executive name", "advisor"],
    "supervisor": ["supervisor", "supervisor name", "team lead", "tl"],
    "manager": ["manager", "manager name", "ops manager"],
    "tenure_bucket": ["tenure bucket", "tenure_bucket", "tenure", "agent tenure", "experience bucket"],
    "agent_shift": ["agent shift", "agent_shift", "shift", "work shift"],
    "interaction_id": ["unique id", "unique_id", "interaction id", "ticket id", "case id", "record id"],
    "order_id": ["order id", "order_id", "order number", "order no"],
    "customer_id": ["customer id", "customer_id", "user id", "client id", "account id"],
    "resolution_status": ["resolution status", "status", "ticket status", "is resolved", "resolved"],
}

NON_NEGATIVE_ROLES = {"item_price", "handling_time", "target_csat"}
PII_NAME_TOKENS = {
    "email", "e-mail", "phone", "mobile", "contact", "address", "street", "zip", "pincode",
    "ssn", "pan", "aadhaar", "passport", "card", "credit", "password", "secret", "ip_address",
    "customer_name", "full_name", "first_name", "last_name",
}


def _normalize_col_name(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", " ", str(name).lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def detect_encoding_and_delimiter(raw_bytes: bytes) -> Tuple[str, str]:
    """Detect text encoding and CSV delimiter safely from raw bytes."""
    if not raw_bytes or len(raw_bytes.strip()) == 0:
        raise ValueError("Uploaded file is empty.")
    if b"\x00" in raw_bytes[:8192]:
        raise ValueError("Binary or null-byte content detected; file is not a valid text CSV.")

    sample_bytes = raw_bytes[:262144]
    detected_encoding = None

    # Check UTF-8 BOM first
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        detected_encoding = "utf-8-sig"
    else:
        best = from_bytes(sample_bytes).best()
        if best and best.encoding:
            detected_encoding = best.encoding
        else:
            cd = chardet.detect(sample_bytes)
            detected_encoding = cd.get("encoding") or "utf-8"

    # Verify encoding decodes cleanly across full file (fallback chain)
    decoded_sample = None
    final_encoding = detected_encoding
    for candidate in [detected_encoding, "utf-8-sig", "utf-8", "cp1252", "latin-1"]:
        if not candidate:
            continue
        try:
            raw_bytes.decode(candidate)
            decoded_sample = sample_bytes.decode(candidate, errors="strict")
            final_encoding = candidate
            break
        except (UnicodeDecodeError, LookupError):
            continue

    if decoded_sample is None:
        raise ValueError("Unable to decode file as a valid text encoding (UTF-8 / CP1252 / Latin-1).")

    # Never restrict downstream CSV loading to 7-bit ASCII if later chunks hold UTF-8 characters
    if final_encoding and final_encoding.lower() in ("ascii", "us-ascii"):
        final_encoding = "utf-8"

    # Detect delimiter from non-empty sample lines
    lines = [ln for ln in decoded_sample.splitlines()[:30] if ln.strip()]
    if not lines:
        raise ValueError("CSV file contains no readable lines.")

    sample_text = "\n".join(lines[:20])
    delimiter = ","
    candidate_delims = [",", ";", "\t", "|"]
    try:
        dialect = csv.Sniffer().sniff(sample_text, delimiters="".join(candidate_delims))
        if dialect.delimiter in candidate_delims:
            delimiter = dialect.delimiter
    except csv.Error:
        # Fallback: pick delimiter with highest consistent column count > 1
        best_score = -1.0
        for delim in candidate_delims:
            counts = [len(ln.split(delim)) for ln in lines[:15]]
            if max(counts) > 1:
                consistency = counts.count(counts[0]) / len(counts)
                score = consistency * np.mean(counts)
                if score > best_score:
                    best_score = score
                    delimiter = delim

    return final_encoding, delimiter


def load_csv_from_path(path: Path, encoding: str, delimiter: str) -> pd.DataFrame:
    """Load CSV from disk preserving raw columns and validating structural integrity."""
    df = None
    last_decode_err = None
    candidates = [encoding] + [e for e in ("utf-8-sig", "utf-8", "cp1252", "latin-1") if e != encoding]
    for enc in candidates:
        try:
            df = pd.read_csv(
                path,
                encoding=enc,
                sep=delimiter,
                low_memory=False,
                on_bad_lines="skip",
            )
            break
        except UnicodeDecodeError as exc:
            last_decode_err = exc
            continue
    if df is None:
        raise ValueError(f"Unable to decode CSV with supported encodings: {last_decode_err}")
    if df.shape[1] == 0:
        raise ValueError("CSV contains zero columns.")
    if df.shape[0] == 0:
        raise ValueError("CSV contains headers only and zero data rows.")

    # Normalize column headers cleanly while guaranteeing uniqueness
    seen: Dict[str, int] = {}
    new_cols: List[str] = []
    for raw_col in df.columns:
        base = str(raw_col).strip() or "unnamed_column"
        if base in seen:
            seen[base] += 1
            new_cols.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 0
            new_cols.append(base)
    df.columns = new_cols
    return df


def _looks_like_datetime_series(series: pd.Series) -> Tuple[bool, pd.Series, int]:
    """Safely check if an object/string series represents dates/timestamps without coercing pure numbers."""
    non_null = series.dropna()
    if len(non_null) == 0:
        return False, pd.Series(dtype="datetime64[ns]"), 0
    str_vals = non_null.astype(str).str.strip()
    hint_ratio = float(str_vals.str.contains(_DATE_HINT_RE, regex=True).mean())
    if hint_ratio < 0.65:
        return False, pd.Series(dtype="datetime64[ns]"), 0

    parsed = parse_datetime_series(str_vals)
    valid_ratio = float(parsed.notna().mean())
    if valid_ratio >= 0.70:
        invalid_count = int(parsed.isna().sum())
        return True, parsed, invalid_count
    return False, pd.Series(dtype="datetime64[ns]"), 0


def _try_numeric_coercion(series: pd.Series) -> Tuple[bool, pd.Series, int]:
    """Check if an object column is predominantly numeric (possibly with currency/comma formatting)."""
    if pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series):
        return True, pd.to_numeric(series, errors="coerce"), 0
    non_null = series.dropna()
    if len(non_null) == 0:
        return False, pd.Series(dtype="float64"), 0
    cleaned = non_null.astype(str).str.strip().str.replace(_NUM_STRIP_RE, "", regex=True)
    coerced = pd.to_numeric(cleaned, errors="coerce")
    valid_ratio = float(coerced.notna().mean())
    if valid_ratio >= 0.85:
        invalid_count = int(coerced.isna().sum())
        full_cleaned = series.astype(str).where(series.notna(), np.nan)
        full_num = pd.to_numeric(
            full_cleaned.str.strip().str.replace(_NUM_STRIP_RE, "", regex=True), errors="coerce"
        )
        return True, full_num, invalid_count
    return False, pd.Series(dtype="float64"), 0


def _detect_pii(col_name: str, series: pd.Series) -> Tuple[bool, str]:
    norm = _normalize_col_name(col_name).replace(" ", "_")
    for tok in PII_NAME_TOKENS:
        if tok in norm:
            return True, f"Column name matches sensitive attribute '{tok}'"
    non_null = series.dropna()
    if len(non_null) == 0 or pd.api.types.is_numeric_dtype(series):
        return False, ""
    sample = non_null.astype(str).head(200).str.strip()
    if float(sample.str.match(_EMAIL_VAL_RE).mean()) > 0.35:
        return True, "Values match email address pattern"
    if float(sample.str.match(_PHONE_VAL_RE).mean()) > 0.35:
        return True, "Values match phone number pattern"
    return False, ""


def _classify_column(col_name: str, series: pd.Series, total_rows: int) -> Dict[str, Any]:
    missing_count = int(series.isna().sum())
    non_null = series.dropna()
    non_null_count = int(len(non_null))
    missing_pct = round((missing_count / total_rows) * 100.0, 2) if total_rows > 0 else 0.0
    unique_count = int(non_null.nunique()) if non_null_count > 0 else 0
    uniqueness_ratio = round(unique_count / non_null_count, 4) if non_null_count > 0 else 0.0
    is_constant = unique_count <= 1

    norm_name = _normalize_col_name(col_name)
    invalid_values_count = 0
    invalid_reasons: List[str] = []

    # Check placeholder literal strings inside string columns
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        lower_vals = non_null.astype(str).str.strip().str.lower()
        placeholder_hits = int(lower_vals.isin(_PLACEHOLDER_STRS).sum())
        if placeholder_hits > 0:
            invalid_values_count += placeholder_hits
            invalid_reasons.append(f"{placeholder_hits} literal placeholder strings (e.g. 'null'/'N/A')")

    inferred_type = "categorical"
    outlier_iqr = 0
    outlier_zscore = 0
    numeric_summary: Dict[str, Any] | None = None

    if is_constant:
        inferred_type = "constant"
    elif pd.api.types.is_bool_dtype(series):
        inferred_type = "categorical"
    elif pd.api.types.is_datetime64_any_dtype(series):
        inferred_type = "datetime"
    else:
        is_num, num_series, bad_num = _try_numeric_coercion(series)
        if is_num:
            # Check if integer/string column is strictly an identifier by name and uniqueness
            is_id_name = any(k in norm_name.split() or norm_name.endswith(k) for k in ("id", "uuid", "code", "number"))
            if is_id_name and uniqueness_ratio >= 0.85 and "price" not in norm_name and "score" not in norm_name:
                inferred_type = "identifier"
            else:
                inferred_type = "numerical"
                clean_num = num_series.dropna()
                if len(clean_num) > 0:
                    _, _, outlier_iqr = iqr_outlier_bounds(clean_num)
                    outlier_zscore = zscore_outlier_count(clean_num)
                    numeric_summary = {
                        "mean": float(clean_num.mean()),
                        "median": float(clean_num.median()),
                        "std": float(clean_num.std(ddof=1)) if len(clean_num) > 1 else 0.0,
                        "min": float(clean_num.min()),
                        "max": float(clean_num.max()),
                    }
                    if bad_num > 0:
                        invalid_values_count += bad_num
                        invalid_reasons.append(f"{bad_num} non-numeric entries in numeric column")
                    neg_cnt = int((clean_num < 0).sum())
                    if neg_cnt > 0 and any(tok in norm_name for tok in ("price", "amount", "time", "duration", "age", "count")):
                        invalid_values_count += neg_cnt
                        invalid_reasons.append(f"{neg_cnt} negative values in non-negative metric")
        else:
            is_dt, _, bad_dt = _looks_like_datetime_series(series)
            if is_dt:
                inferred_type = "datetime"
                if bad_dt > 0:
                    invalid_values_count += bad_dt
                    invalid_reasons.append(f"{bad_dt} unparseable date strings")
            else:
                str_series = non_null.astype(str).str.strip()
                avg_words = float(str_series.str.split().str.len().mean()) if len(str_series) else 0.0
                avg_len = float(str_series.str.len().mean()) if len(str_series) else 0.0
                has_spaces = float(str_series.str.contains(r"\s").mean()) if len(str_series) else 0.0
                is_id_name = any(tok in norm_name.split() for tok in ("id", "uuid", "key", "ticket", "order"))

                if (is_id_name and uniqueness_ratio >= 0.75 and avg_words <= 1.5) or (
                    uniqueness_ratio >= 0.95 and has_spaces < 0.15 and avg_len <= 40 and unique_count > 25
                ):
                    inferred_type = "identifier"
                elif avg_words >= 3.0 or (avg_len >= 32 and uniqueness_ratio >= 0.25):
                    inferred_type = "text"
                else:
                    inferred_type = "categorical"

    sensitive_pii, pii_reason = _detect_pii(col_name, series)
    sample_values = [str(v)[:80] for v in non_null.head(5).tolist()]
    top_values = [
        {"value": str(k), "count": int(v)}
        for k, v in non_null.astype(str).value_counts().head(5).items()
    ]

    return {
        "name": col_name,
        "raw_dtype": str(series.dtype),
        "inferred_dtype": inferred_type,
        "missing_count": missing_count,
        "missing_pct": missing_pct,
        "unique_count": unique_count,
        "uniqueness_ratio": uniqueness_ratio,
        "is_constant": is_constant,
        "invalid_values_count": invalid_values_count,
        "invalid_reasons": invalid_reasons,
        "outlier_iqr_count": outlier_iqr,
        "outlier_zscore_count": outlier_zscore,
        "sensitive_pii": sensitive_pii,
        "pii_reason": pii_reason,
        "numeric_summary": numeric_summary,
        "sample_values": sample_values,
        "top_values": top_values,
    }


def _semantic_similarity(norm_col: str, alias: str) -> float:
    if norm_col == alias:
        return 1.0
    col_tokens = set(norm_col.split())
    alias_tokens = set(alias.split())
    jaccard = len(col_tokens & alias_tokens) / max(1, len(col_tokens | alias_tokens))
    seq = SequenceMatcher(None, norm_col, alias).ratio()
    return 0.55 * jaccard + 0.45 * seq


def suggest_semantic_mappings(
    df: pd.DataFrame, col_profiles: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Suggest semantic roles using aliases, fuzzy matching, and data-type validation.
    Never silently assigns an uncertain target variable.
    """
    profile_by_name = {c["name"]: c for c in col_profiles}
    assignments: List[Dict[str, Any]] = []
    used_roles: set[str] = set()
    target_candidates: List[Dict[str, Any]] = []

    # Score every (column, role) candidate
    scored_pairs: List[Tuple[float, str, str, str]] = []
    for col in df.columns:
        prof = profile_by_name[col]
        norm = _normalize_col_name(col)
        inferred = prof["inferred_dtype"]
        unique_count = prof["unique_count"]

        for role, aliases in ROLE_ALIASES.items():
            best_sim = max(_semantic_similarity(norm, a) for a in aliases)
            if best_sim < 0.45:
                continue

            # Data-type compatibility adjustments & Issue Responded disambiguation
            rationale_parts = [f"Name similarity {best_sim:.2f}"]
            if role == "issue_responded_at":
                if inferred == "datetime":
                    best_sim += 0.15
                    rationale_parts.append("confirmed datetime values")
                else:
                    continue
            elif role == "response_status":
                if inferred in ("categorical", "boolean") and unique_count <= 15:
                    best_sim += 0.10
                    rationale_parts.append("discrete status values detected")
                elif inferred == "datetime":
                    continue
            elif role in ("order_timestamp", "issue_reported_at", "survey_response_date"):
                if inferred != "datetime":
                    best_sim -= 0.25
            elif role in ("item_price", "handling_time"):
                if inferred != "numerical":
                    best_sim -= 0.30
            elif role == "customer_remarks":
                if inferred not in ("text", "categorical"):
                    best_sim -= 0.30
            elif role == "target_csat":
                if inferred in ("numerical", "categorical") and 2 <= unique_count <= 20:
                    best_sim += 0.10
                    rationale_parts.append(f"discrete/ordinal cardinality ({unique_count})")
                elif inferred == "numerical" and unique_count > 20:
                    rationale_parts.append("continuous numeric score; needs binning confirmation")
                else:
                    best_sim -= 0.40

            scored_pairs.append((best_sim, col, role, "; ".join(rationale_parts)))

    # Sort descending by score
    scored_pairs.sort(key=lambda x: x[0], reverse=True)
    col_assigned: Dict[str, Dict[str, Any]] = {}

    # Collect all plausible target candidates first for user transparency
    for score, col, role, rationale in scored_pairs:
        if role == "target_csat" and score >= 0.50:
            prof = profile_by_name[col]
            if prof["inferred_dtype"] in ("numerical", "categorical") and prof["unique_count"] >= 2:
                conf = "high" if score >= 0.88 else ("medium" if score >= 0.68 else "low")
                target_candidates.append({
                    "column_name": col,
                    "confidence": conf,
                    "score": round(score, 3),
                    "inferred_dtype": prof["inferred_dtype"],
                    "unique_count": prof["unique_count"],
                    "rationale": rationale,
                })

    # Assign roles greedily with strict uncertainty guard on target_csat
    unique_roles = {
        "target_csat", "channel", "category", "sub_category", "customer_remarks",
        "order_timestamp", "issue_reported_at", "issue_responded_at", "response_status",
        "survey_response_date", "customer_city", "product_category", "item_price",
        "handling_time", "agent_name", "supervisor", "manager", "tenure_bucket",
        "agent_shift", "interaction_id", "order_id", "customer_id", "resolution_status",
    }

    for score, col, role, rationale in scored_pairs:
        if col in col_assigned:
            continue
        if role in unique_roles and role in used_roles:
            continue

        # CRITICAL RULE: Never silently assign an uncertain target variable
        if role == "target_csat":
            if score < 0.85:
                # Leave unassigned as target; surface in target_candidates for explicit confirmation
                continue
            conf = "high"
            confirmed = False  # Still require explicit user review/confirmation for ML
        else:
            if score >= 0.85:
                conf = "high"
            elif score >= 0.65:
                conf = "medium"
            else:
                continue
            confirmed = conf == "high"

        used_roles.add(role)
        col_assigned[col] = {
            "column_name": col,
            "semantic_role": role,
            "confidence": conf,
            "confirmed": confirmed,
            "inferred_dtype": profile_by_name[col]["inferred_dtype"],
            "rationale": rationale,
        }

    for col in df.columns:
        if col in col_assigned:
            assignments.append(col_assigned[col])
        else:
            assignments.append({
                "column_name": col,
                "semantic_role": "unmapped",
                "confidence": "none",
                "confirmed": False,
                "inferred_dtype": profile_by_name[col]["inferred_dtype"],
                "rationale": "No strong semantic role match; available as general feature",
            })

    return assignments, target_candidates


def profile_dataframe(df: pd.DataFrame) -> Dict[str, Any]:
    """Generate comprehensive profiling report for a DataFrame."""
    row_count = int(len(df))
    col_count = int(df.shape[1])
    duplicate_rows = int(df.duplicated().sum())
    duplicate_pct = round((duplicate_rows / row_count) * 100.0, 2) if row_count > 0 else 0.0
    missing_rows = int(df.isna().any(axis=1).sum())
    total_cells = row_count * col_count
    total_missing = int(df.isna().sum().sum())
    completeness_pct = round((1.0 - (total_missing / max(1, total_cells))) * 100.0, 2)

    col_profiles = [_classify_column(col, df[col], row_count) for col in df.columns]

    type_buckets: Dict[str, List[str]] = {
        "numerical": [],
        "categorical": [],
        "datetime": [],
        "text": [],
        "identifier": [],
        "constant": [],
    }
    for cp in col_profiles:
        t = cp["inferred_dtype"]
        if t in type_buckets:
            type_buckets[t].append(cp["name"])

    total_outliers_iqr = sum(cp["outlier_iqr_count"] for cp in col_profiles)
    total_invalid = sum(cp["invalid_values_count"] for cp in col_profiles)
    pii_columns = [cp["name"] for cp in col_profiles if cp["sensitive_pii"]]
    constant_columns = type_buckets["constant"]

    # Transparent data quality score out of 100
    dup_penalty = min(20.0, duplicate_pct * 0.8)
    miss_penalty = min(40.0, (100.0 - completeness_pct) * 0.8)
    const_penalty = min(10.0, len(constant_columns) * 2.5)
    invalid_ratio = (total_invalid / max(1, total_cells)) * 100.0
    invalid_penalty = min(15.0, invalid_ratio * 1.5)
    quality_score = round(max(0.0, 100.0 - dup_penalty - miss_penalty - const_penalty - invalid_penalty), 1)

    return clean_json({
        "row_count": row_count,
        "col_count": col_count,
        "duplicate_row_count": duplicate_rows,
        "duplicate_row_pct": duplicate_pct,
        "missing_rows_count": missing_rows,
        "total_missing_cells": total_missing,
        "completeness_pct": completeness_pct,
        "quality_score": quality_score,
        "type_groups": type_buckets,
        "constant_columns": constant_columns,
        "pii_columns": pii_columns,
        "total_outliers_iqr": total_outliers_iqr,
        "total_invalid_values": total_invalid,
        "columns": col_profiles,
    })
