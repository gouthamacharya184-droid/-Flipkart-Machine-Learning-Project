"""Statistical helpers and JSON-safe serialization utilities."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats


_COMMON_DT_FORMATS = [
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d-%m-%Y %H:%M",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%d-%b-%y",
    "%d-%b-%Y",
    "%m/%d/%Y %H:%M",
    "%m/%d/%Y",
]
_SLASH_DASH_RE = re.compile(r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})")


def parse_datetime_series(series: pd.Series) -> pd.Series:
    """Fast, accurate datetime parser that detects DD/MM vs MM/DD across the series."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    non_null = series.dropna()
    if len(non_null) == 0:
        return pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

    str_vals = series.astype(str).str.strip()
    sample = non_null.astype(str).str.strip().head(500)

    # Check if DD/MM vs MM/DD can be inferred unambiguously from numeric tokens
    prefer_dayfirst = False
    matches = sample.str.extract(_SLASH_DASH_RE)
    if not matches.empty and matches[0].notna().any():
        p1 = pd.to_numeric(matches[0], errors="coerce")
        p2 = pd.to_numeric(matches[1], errors="coerce")
        p3 = pd.to_numeric(matches[2], errors="coerce")
        # If first part is not a 4-digit year and any row has first part > 12 while second <= 12 -> DD/MM
        if ((p1 > 12) & (p1 <= 31) & (p2 <= 12)).any():
            prefer_dayfirst = True
        elif ((p2 > 12) & (p2 <= 31) & (p1 <= 12)).any():
            prefer_dayfirst = False
        elif (p3 >= 1000).mean() > 0.5 or (p1 <= 31).all():
            # Probe full non-null sample briefly for day > 12 in position 1
            full_m = non_null.astype(str).str.strip().head(4000).str.extract(_SLASH_DASH_RE)
            fp1 = pd.to_numeric(full_m[0], errors="coerce")
            fp2 = pd.to_numeric(full_m[1], errors="coerce")
            if ((fp1 > 12) & (fp1 <= 31) & (fp2 <= 12)).any():
                prefer_dayfirst = True

    # Order candidate explicit formats prioritizing dayfirst consistency
    ordered_formats = list(_COMMON_DT_FORMATS)
    if not prefer_dayfirst:
        ordered_formats = [f for f in ordered_formats if not f.startswith("%d/")] + [
            f for f in ordered_formats if f.startswith("%d/")
        ]

    for fmt in ordered_formats:
        try:
            test_parsed = pd.to_datetime(sample, format=fmt, errors="coerce")
            if float(test_parsed.notna().mean()) >= 0.90:
                return pd.to_datetime(str_vals.where(series.notna(), None), format=fmt, errors="coerce")
        except Exception:
            continue

    return pd.to_datetime(
        str_vals.where(series.notna(), None),
        errors="coerce",
        format="mixed",
        dayfirst=prefer_dayfirst,
    )


def clean_json(obj: Any) -> Any:
    """Recursively sanitize numpy/pandas/NaN/Inf objects into JSON-compliant Python primitives."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return bool(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return obj.isoformat()
    if isinstance(obj, np.ndarray):
        return [clean_json(v) for v in obj.tolist()]
    if isinstance(obj, pd.Series):
        return [clean_json(v) for v in obj.tolist()]
    if isinstance(obj, dict):
        return {str(k): clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [clean_json(v) for v in obj]
    if pd.isna(obj):
        return None
    return obj


def iqr_outlier_bounds(series: pd.Series, factor: float = 1.5) -> tuple[float, float, int]:
    """Compute IQR lower/upper fences and outlier count for a numeric series."""
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if len(clean) < 4:
        return float("nan"), float("nan"), 0
    q1 = float(clean.quantile(0.25))
    q3 = float(clean.quantile(0.75))
    iqr = q3 - q1
    lower = q1 - factor * iqr
    upper = q3 + factor * iqr
    count = int(((clean < lower) | (clean > upper)).sum())
    return lower, upper, count


def zscore_outlier_count(series: pd.Series, threshold: float = 3.0) -> int:
    """Count values whose absolute Z-score exceeds threshold."""
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if len(clean) < 3:
        return 0
    std = float(clean.std(ddof=1))
    if std <= 1e-12:
        return 0
    z = (clean - float(clean.mean())) / std
    return int((z.abs() > threshold).sum())


def cramers_v_corrected(x: pd.Series, y: pd.Series) -> float | None:
    """Bias-corrected Cramér's V association statistic for two categorical series."""
    df = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(df) < 5:
        return None
    confusion = pd.crosstab(df["x"], df["y"])
    if confusion.shape[0] < 2 or confusion.shape[1] < 2:
        return None
    n = confusion.sum().sum()
    if n <= 1:
        return None
    chi2 = float(stats.chi2_contingency(confusion)[0])
    phi2 = chi2 / n
    r, k = confusion.shape
    phi2corr = max(0.0, phi2 - ((k - 1) * (r - 1)) / (n - 1))
    rcorr = r - ((r - 1) ** 2) / (n - 1)
    kcorr = k - ((k - 1) ** 2) / (n - 1)
    denom = min((kcorr - 1), (rcorr - 1))
    if denom <= 0:
        return None
    return float(math.sqrt(phi2corr / denom))


def correlation_ratio_eta(categories: pd.Series, measurements: pd.Series) -> float | None:
    """Compute correlation ratio (eta) measuring variance of numeric target explained by category."""
    df = pd.DataFrame({"cat": categories, "val": pd.to_numeric(measurements, errors="coerce")}).dropna()
    if len(df) < 5 or df["cat"].nunique() < 2:
        return None
    groups = [g["val"].values for _, g in df.groupby("cat", observed=True) if len(g) > 0]
    if len(groups) < 2:
        return None
    y_avg = float(df["val"].mean())
    ss_total = float(((df["val"] - y_avg) ** 2).sum())
    if ss_total <= 1e-12:
        return 0.0
    ss_between = sum(len(g) * ((float(np.mean(g)) - y_avg) ** 2) for g in groups)
    return float(math.sqrt(max(0.0, min(1.0, ss_between / ss_total))))


def group_difference_pvalue(categories: pd.Series, values: pd.Series) -> float | None:
    """Run Kruskal-Wallis H-test across groups with >= 5 samples to assess group difference significance."""
    df = pd.DataFrame({"cat": categories, "val": pd.to_numeric(values, errors="coerce")}).dropna()
    groups = [g["val"].values for _, g in df.groupby("cat", observed=True) if len(g) >= 5]
    if len(groups) < 2:
        return None
    try:
        _, pval = stats.kruskal(*groups)
        return float(pval) if math.isfinite(float(pval)) else None
    except Exception:
        return None
