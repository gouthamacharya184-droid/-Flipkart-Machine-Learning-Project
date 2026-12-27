"""Exploratory Data Analysis service: numerical/categorical stats, correlations, recommendations, dynamic charts."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy import stats

from app.services.filtering import get_parsed_dt
from app.utils.stats_helpers import (
    clean_json,
    correlation_ratio_eta,
    cramers_v_corrected,
    group_difference_pvalue,
    iqr_outlier_bounds,
    zscore_outlier_count,
)


def _compute_numerical_stats(df: pd.DataFrame, col: str) -> Dict[str, Any]:
    s = pd.to_numeric(df[col], errors="coerce").dropna()
    n = int(len(s))
    missing = int(df[col].isna().sum())
    if n == 0:
        return {"column": col, "count": 0, "missing": missing, "empty": True}

    q25, q50, q75 = float(s.quantile(0.25)), float(s.quantile(0.50)), float(s.quantile(0.75))
    iqr = q75 - q25
    mode_vals = s.mode()
    mode_val = float(mode_vals.iloc[0]) if len(mode_vals) > 0 else None
    iqr_low, iqr_high, iqr_outliers = iqr_outlier_bounds(s)
    z_outliers = zscore_outlier_count(s)

    whisker_low = float(s[s >= iqr_low].min()) if math.isfinite(iqr_low) and (s >= iqr_low).any() else float(s.min())
    whisker_high = float(s[s <= iqr_high].max()) if math.isfinite(iqr_high) and (s <= iqr_high).any() else float(s.max())

    bins_list: List[Dict[str, Any]] = []
    if s.nunique() <= 15:
        vc = s.value_counts().sort_index()
        for val, cnt in vc.items():
            bins_list.append({"label": f"{val:g}", "range_start": float(val), "range_end": float(val), "count": int(cnt)})
    else:
        counts, edges = np.histogram(s.values, bins=min(20, max(5, int(np.sqrt(n)))))
        for i in range(len(counts)):
            bins_list.append({
                "label": f"{edges[i]:.1f}-{edges[i+1]:.1f}",
                "range_start": float(edges[i]),
                "range_end": float(edges[i + 1]),
                "count": int(counts[i]),
            })

    return {
        "column": col,
        "count": n,
        "missing": missing,
        "mean": round(float(s.mean()), 4),
        "median": round(q50, 4),
        "mode": round(mode_val, 4) if mode_val is not None else None,
        "std": round(float(s.std(ddof=1)), 4) if n > 1 else 0.0,
        "variance": round(float(s.var(ddof=1)), 4) if n > 1 else 0.0,
        "min": round(float(s.min()), 4),
        "max": round(float(s.max()), 4),
        "q25": round(q25, 4),
        "q50": round(q50, 4),
        "q75": round(q75, 4),
        "iqr": round(iqr, 4),
        "whisker_low": round(whisker_low, 4),
        "whisker_high": round(whisker_high, 4),
        "skewness": round(float(stats.skew(s)), 4) if n > 2 and float(s.std(ddof=1)) > 0 else 0.0,
        "kurtosis": round(float(stats.kurtosis(s)), 4) if n > 3 and float(s.std(ddof=1)) > 0 else 0.0,
        "iqr_lower_fence": round(iqr_low, 4) if math.isfinite(iqr_low) else None,
        "iqr_upper_fence": round(iqr_high, 4) if math.isfinite(iqr_high) else None,
        "outlier_iqr_count": iqr_outliers,
        "outlier_zscore_count": z_outliers,
        "histogram": bins_list,
    }


def _compute_categorical_stats(df: pd.DataFrame, col: str) -> Dict[str, Any]:
    s = df[col].dropna().astype(str)
    n = int(len(s))
    missing = int(df[col].isna().sum())
    if n == 0:
        return {"column": col, "count": 0, "missing": missing, "empty": True}

    vc = s.value_counts()
    unique_count = int(len(vc))
    proportions = (vc / n) * 100.0

    top_cats = [
        {"category": str(k), "count": int(v), "pct": round(float(proportions[k]), 2)}
        for k, v in vc.head(15).items()
    ]
    rare_mask = (proportions < 1.0) | (vc <= 3)
    rare_cats = [
        {"category": str(k), "count": int(v), "pct": round(float(proportions[k]), 2)}
        for k, v in vc[rare_mask].head(15).items()
    ]

    return {
        "column": col,
        "count": n,
        "missing": missing,
        "unique_count": unique_count,
        "most_frequent": top_cats[0] if top_cats else None,
        "rare_count": int(rare_mask.sum()),
        "top_categories": top_cats,
        "rare_categories": rare_cats,
    }


def _recommend_charts(
    col_profiles: Dict[str, Dict[str, Any]],
    role_map: Dict[str, str],
) -> List[Dict[str, Any]]:
    """Recommend meaningful, statistically valid chart configurations based on actual column types."""
    recs: List[Dict[str, Any]] = []
    target_col = role_map.get("target_csat")
    num_cols = [c for c, p in col_profiles.items() if p.get("inferred_dtype") == "numerical"]
    cat_cols = [
        c for c, p in col_profiles.items()
        if p.get("inferred_dtype") == "categorical" and 2 <= p.get("unique_count", 0) <= 30
    ]
    dt_cols = [c for c, p in col_profiles.items() if p.get("inferred_dtype") == "datetime"]

    if target_col and target_col in col_profiles:
        if target_col in num_cols:
            recs.append({
                "title": f"Distribution of {target_col}",
                "chart_type": "histogram",
                "x_column": target_col,
                "reason": "Target variable distribution across observed scale",
            })
        for cat in cat_cols[:3]:
            recs.append({
                "title": f"{target_col} across {cat}",
                "chart_type": "bar" if target_col in num_cols else "heatmap",
                "x_column": cat,
                "y_column": target_col,
                "agg": "mean",
                "reason": f"Compare satisfaction across {cat} segments",
            })
        for num in num_cols:
            if num != target_col:
                recs.append({
                    "title": f"{num} vs {target_col} (Box Plot)",
                    "chart_type": "boxplot",
                    "x_column": target_col,
                    "y_column": num,
                    "reason": f"Examine {num} quartiles & outliers across {target_col} levels",
                })
                break

    if num_cols:
        recs.append({
            "title": f"Distribution of {num_cols[0]}",
            "chart_type": "histogram",
            "x_column": num_cols[0],
            "reason": "Inspect skewness and outliers of numerical metric",
        })
    if len(num_cols) >= 2:
        recs.append({
            "title": f"{num_cols[0]} vs {num_cols[1]}",
            "chart_type": "scatter",
            "x_column": num_cols[0],
            "y_column": num_cols[1],
            "reason": "Two numerical features suitable for relationship scatter plot",
        })
    if len(cat_cols) >= 2:
        recs.append({
            "title": f"{cat_cols[0]} grouped by {cat_cols[1]}",
            "chart_type": "grouped_bar",
            "x_column": cat_cols[0],
            "group_column": cat_cols[1],
            "agg": "count",
            "reason": "Compare distribution across two categorical segments",
        })
    if cat_cols:
        recs.append({
            "title": f"Proportions of {cat_cols[0]}",
            "chart_type": "donut" if col_profiles[cat_cols[0]].get("unique_count", 0) <= 8 else "bar",
            "x_column": cat_cols[0],
            "reason": "Categorical frequency breakdown",
        })
    if dt_cols:
        recs.append({
            "title": f"Trend over {dt_cols[0]}",
            "chart_type": "timeseries",
            "x_column": dt_cols[0],
            "y_column": target_col if target_col in num_cols else None,
            "agg": "mean" if target_col in num_cols else "count",
            "reason": "Chronological interaction volume and metric trend",
        })

    unique_recs: List[Dict[str, Any]] = []
    seen = set()
    for r in recs:
        key = (r["chart_type"], r["x_column"], r.get("y_column"), r.get("group_column"))
        if key not in seen:
            seen.add(key)
            unique_recs.append(r)
    return unique_recs[:10]


def generate_eda_report(
    df: pd.DataFrame,
    role_map: Dict[str, str],
    col_profiles: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute complete dynamic EDA report for filtered DataFrame."""
    if len(df) == 0:
        return clean_json({
            "empty": True,
            "row_count": 0,
            "numerical": [],
            "categorical": [],
            "boxplots": [],
            "quality": {"missing_columns": []},
            "correlations": {"pearson": None, "spearman": None, "categorical_cramers_v": None},
            "target_relationships": [],
            "domain_relationships": {},
            "csat_vs_numerical": [],
            "numerical_scatter_default": None,
            "time_series": None,
            "recommended_charts": [],
        })

    num_cols = [c for c, p in col_profiles.items() if c in df.columns and p.get("inferred_dtype") == "numerical"]
    cat_cols = [
        c for c, p in col_profiles.items()
        if c in df.columns and p.get("inferred_dtype") in ("categorical",)
    ]

    numerical_stats = [_compute_numerical_stats(df, c) for c in num_cols]
    categorical_stats = [_compute_categorical_stats(df, c) for c in cat_cols[:25]]

    # Box plots summary for outlier visualization
    boxplots = [
        {
            "column": n["column"],
            "count": n["count"],
            "min": n["min"],
            "whisker_low": n["whisker_low"],
            "q1": n["q25"],
            "median": n["median"],
            "mean": n["mean"],
            "q3": n["q75"],
            "whisker_high": n["whisker_high"],
            "max": n["max"],
            "iqr": n["iqr"],
            "outlier_iqr_count": n["outlier_iqr_count"],
            "outlier_zscore_count": n["outlier_zscore_count"],
        }
        for n in numerical_stats
        if not n.get("empty")
    ]

    # Exact missingness across 100% of rows
    dup_count = int(df.duplicated().sum())
    missing_summary = [
        {
            "column": c,
            "missing_count": int(df[c].isna().sum()),
            "present_count": int(df[c].notna().sum()),
            "missing_pct": round((int(df[c].isna().sum()) / len(df)) * 100.0, 2),
        }
        for c in df.columns
        if int(df[c].isna().sum()) > 0
    ]
    missing_summary.sort(key=lambda x: x["missing_pct"], reverse=True)

    # Sample up to 25,000 rows for expensive O(n^2) association tests while keeping exact counts above
    assoc_df = df.sample(25000, random_state=42) if len(df) > 25000 else df

    pearson_data = None
    spearman_data = None
    if len(num_cols) >= 2:
        num_df = assoc_df[num_cols].apply(pd.to_numeric, errors="coerce")
        valid_num_cols = [c for c in num_cols if num_df[c].dropna().nunique() > 1]
        if len(valid_num_cols) >= 2:
            p_corr = num_df[valid_num_cols].corr(method="pearson")
            s_corr = num_df[valid_num_cols].corr(method="spearman")
            pearson_data = {
                "columns": valid_num_cols,
                "matrix": [[round(float(p_corr.loc[r, c]), 4) if pd.notna(p_corr.loc[r, c]) else None for c in valid_num_cols] for r in valid_num_cols],
            }
            spearman_data = {
                "columns": valid_num_cols,
                "matrix": [[round(float(s_corr.loc[r, c]), 4) if pd.notna(s_corr.loc[r, c]) else None for c in valid_num_cols] for r in valid_num_cols],
            }

    cramers_data = None
    assoc_cats = [c for c in cat_cols if 2 <= assoc_df[c].nunique(dropna=True) <= 25][:8]
    if len(assoc_cats) >= 2:
        matrix: List[List[Optional[float]]] = []
        for r in assoc_cats:
            row_vals: List[Optional[float]] = []
            for c in assoc_cats:
                if r == c:
                    row_vals.append(1.0)
                else:
                    v = cramers_v_corrected(assoc_df[r], assoc_df[c])
                    row_vals.append(round(v, 4) if v is not None else None)
            matrix.append(row_vals)
        cramers_data = {"columns": assoc_cats, "matrix": matrix}

    target_col = role_map.get("target_csat")
    target_relationships: List[Dict[str, Any]] = []
    csat_vs_numerical: List[Dict[str, Any]] = []

    if target_col and target_col in df.columns:
        target_num = pd.to_numeric(assoc_df[target_col], errors="coerce")
        target_is_num = target_num.notna().mean() >= 0.8 and target_num.nunique() >= 2

        for col in num_cols:
            if col == target_col:
                continue
            x_num = pd.to_numeric(assoc_df[col], errors="coerce")
            if target_is_num:
                paired = pd.DataFrame({"x": x_num, "y": target_num}).dropna()
                if len(paired) >= 5 and paired["x"].nunique() > 1 and paired["y"].nunique() > 1:
                    pr, _ = stats.pearsonr(paired["x"], paired["y"])
                    sr, sp = stats.spearmanr(paired["x"], paired["y"])
                    target_relationships.append({
                        "feature": col,
                        "feature_type": "numerical",
                        "metric": "pearson_r / spearman_rho",
                        "pearson_r": round(float(pr), 4),
                        "spearman_rho": round(float(sr), 4),
                        "p_value": round(float(sp), 6),
                        "strength": abs(float(sr)),
                        "sample_size": int(len(paired)),
                    })
                    # Scatter sample + per-target summary for CSAT vs numerical scatter chart
                    scat_sample = paired.sample(min(len(paired), 450), random_state=42)
                    csat_vs_numerical.append({
                        "feature": col,
                        "target_column": target_col,
                        "spearman_rho": round(float(sr), 4),
                        "sample_size": int(len(paired)),
                        "points": [{"x": round(float(r["x"]), 3), "y": round(float(r["y"]), 3)} for _, r in scat_sample.iterrows()],
                    })

        for col in cat_cols:
            if col == target_col or assoc_df[col].nunique(dropna=True) > 40:
                continue
            if target_is_num:
                eta = correlation_ratio_eta(assoc_df[col], target_num)
                pval = group_difference_pvalue(assoc_df[col], target_num)
                if eta is not None:
                    target_relationships.append({
                        "feature": col,
                        "feature_type": "categorical",
                        "metric": "correlation_ratio_eta",
                        "eta": round(eta, 4),
                        "p_value": round(pval, 6) if pval is not None else None,
                        "strength": eta,
                        "sample_size": int(assoc_df[[col, target_col]].dropna().shape[0]),
                    })
            else:
                cv = cramers_v_corrected(assoc_df[col], assoc_df[target_col])
                if cv is not None:
                    target_relationships.append({
                        "feature": col,
                        "feature_type": "categorical",
                        "metric": "cramers_v",
                        "cramers_v": round(cv, 4),
                        "strength": cv,
                        "sample_size": int(assoc_df[[col, target_col]].dropna().shape[0]),
                    })

    target_relationships.sort(key=lambda x: x.get("strength", 0.0), reverse=True)

    # Default numerical-vs-numerical scatter plot
    numerical_scatter_default = None
    non_target_nums = [c for c in num_cols if c != target_col]
    if len(non_target_nums) >= 2:
        nx, ny = non_target_nums[0], non_target_nums[1]
        paired = pd.DataFrame({
            "x": pd.to_numeric(assoc_df[nx], errors="coerce"),
            "y": pd.to_numeric(assoc_df[ny], errors="coerce"),
        }).dropna()
        if len(paired) >= 5:
            pr = float(paired["x"].corr(paired["y"])) if paired["x"].nunique() > 1 and paired["y"].nunique() > 1 else 0.0
            samp = paired.sample(min(len(paired), 500), random_state=42)
            numerical_scatter_default = {
                "x_column": nx,
                "y_column": ny,
                "pearson_r": round(pr, 4) if math.isfinite(pr) else 0.0,
                "points": [{"x": round(float(r["x"]), 3), "y": round(float(r["y"]), 3)} for _, r in samp.iterrows()],
            }

    # Domain relationships + grouped Channel vs CSAT breakdown
    domain_rels: Dict[str, Any] = {}
    if target_col and target_col in df.columns:
        t_num = pd.to_numeric(df[target_col], errors="coerce")
        if t_num.notna().mean() >= 0.8:
            vmin, vmax = float(t_num.min()), float(t_num.max())
            span = vmax - vmin
            high_thr = math.ceil(vmin + 0.7 * span) if span > 0 else vmax
            low_thr = math.floor(vmin + 0.35 * span) if span > 0 else vmin

            for role in ("channel", "category", "tenure_bucket", "agent_shift"):
                dim_col = role_map.get(role)
                if dim_col and dim_col in df.columns:
                    tmp_d = pd.DataFrame({"dim": df[dim_col].fillna("Missing").astype(str), "csat": t_num}).dropna(subset=["csat"])
                    tmp_d["is_high"] = (tmp_d["csat"] >= high_thr).astype(float) * 100.0
                    tmp_d["is_low"] = (tmp_d["csat"] <= low_thr).astype(float) * 100.0
                    grouped = (
                        tmp_d.groupby("dim", observed=True)
                        .agg(
                            count=("csat", "count"),
                            mean=("csat", "mean"),
                            median=("csat", "median"),
                            std=("csat", "std"),
                            high_pct=("is_high", "mean"),
                            low_pct=("is_low", "mean"),
                        )
                        .reset_index()
                        .sort_values("count", ascending=False)
                        .head(20)
                    )
                    domain_rels[f"{role}_vs_csat"] = [
                        {
                            "group": str(row["dim"]),
                            "count": int(row["count"]),
                            "mean_csat": round(float(row["mean"]), 3),
                            "median_csat": round(float(row["median"]), 3),
                            "std_csat": round(float(row["std"]), 3) if pd.notna(row["std"]) else 0.0,
                            "high_csat_pct": round(float(row["high_pct"]), 2),
                            "low_csat_pct": round(float(row["low_pct"]), 2),
                        }
                        for _, row in grouped.iterrows()
                    ]

            ht_col = role_map.get("handling_time")
            if ht_col and ht_col in df.columns:
                ht_num = pd.to_numeric(df[ht_col], errors="coerce")
                grouped_ht = (
                    pd.DataFrame({"csat": t_num, "ht": ht_num})
                    .dropna()
                    .groupby("csat", observed=True)["ht"]
                    .agg(["count", "mean", "median"])
                    .reset_index()
                    .sort_values("csat")
                )
                domain_rels["handling_time_vs_csat"] = [
                    {
                        "csat": round(float(r["csat"]), 2),
                        "count": int(r["count"]),
                        "mean_handling_time": round(float(r["mean"]), 2),
                        "median_handling_time": round(float(r["median"]), 2),
                    }
                    for _, r in grouped_ht.iterrows()
                ]

    # Time-based line chart for EDA
    time_series_eda = None
    ts_col = role_map.get("issue_reported_at") or role_map.get("order_timestamp") or role_map.get("survey_response_date")
    if not ts_col:
        for c, p in col_profiles.items():
            if c in df.columns and p.get("inferred_dtype") == "datetime":
                ts_col = c
                break
    if ts_col and ts_col in df.columns:
        dt = get_parsed_dt(df, ts_col)
        valid_dt = dt.notna()
        if valid_dt.any():
            dt_sub = dt.loc[valid_dt]
            span_days = max(1, (dt_sub.max() - dt_sub.min()).days)
            freq = "D" if span_days <= 90 else ("W" if span_days <= 540 else "M")
            periods = dt_sub.dt.to_period(freq).astype(str)
            tmp_ts = pd.DataFrame({"period": periods})
            if target_col and target_col in df.columns:
                tmp_ts["target"] = pd.to_numeric(df.loc[valid_dt, target_col], errors="coerce")
                grp = tmp_ts.groupby("period", observed=True).agg(
                    interactions=("period", "count"),
                    avg_target=("target", "mean"),
                ).sort_index()
                ts_rows = [
                    {
                        "period": str(idx),
                        "interactions": int(r["interactions"]),
                        "avg_target": round(float(r["avg_target"]), 3) if pd.notna(r["avg_target"]) else None,
                    }
                    for idx, r in grp.iterrows()
                ]
            else:
                cnts = tmp_ts.groupby("period", observed=True).size().sort_index()
                ts_rows = [{"period": str(idx), "interactions": int(cnts[idx]), "avg_target": None} for idx in cnts.index]
            time_series_eda = {"source_column": ts_col, "granularity": freq, "data": ts_rows}

    return clean_json({
        "empty": False,
        "row_count": int(len(df)),
        "col_count": int(df.shape[1]),
        "numerical": numerical_stats,
        "categorical": categorical_stats,
        "boxplots": boxplots,
        "quality": {
            "duplicate_rows": dup_count,
            "duplicate_pct": round((dup_count / len(df)) * 100.0, 2),
            "missing_columns": missing_summary,
            "constant_columns": [c for c, p in col_profiles.items() if p.get("is_constant")],
            "total_outliers_iqr": sum(s.get("outlier_iqr_count", 0) for s in numerical_stats),
        },
        "correlations": {
            "pearson": pearson_data,
            "spearman": spearman_data,
            "categorical_cramers_v": cramers_data,
        },
        "target_relationships": target_relationships,
        "domain_relationships": domain_rels,
        "csat_vs_numerical": csat_vs_numerical,
        "numerical_scatter_default": numerical_scatter_default,
        "time_series": time_series_eda,
        "recommended_charts": _recommend_charts(col_profiles, role_map),
    })


def build_custom_chart(
    df: pd.DataFrame,
    col_profiles: Dict[str, Dict[str, Any]],
    chart_type: str,
    x_column: str,
    y_column: Optional[str] = None,
    group_column: Optional[str] = None,
    agg: str = "mean",
    date_granularity: str = "auto",
) -> Dict[str, Any]:
    """Validate column compatibility and dynamically generate chart payloads for Visualization Builder."""
    if x_column not in df.columns:
        raise ValueError(f"Column '{x_column}' does not exist in dataset.")
    if y_column and y_column not in df.columns:
        raise ValueError(f"Column '{y_column}' does not exist in dataset.")
    if group_column and group_column not in df.columns:
        raise ValueError(f"Column '{group_column}' does not exist in dataset.")
    if len(df) == 0:
        return clean_json({"chart_type": chart_type, "empty": True, "data": []})

    x_type = col_profiles.get(x_column, {}).get("inferred_dtype", "categorical")
    y_type = col_profiles.get(y_column, {}).get("inferred_dtype") if y_column else None
    g_type = col_profiles.get(group_column, {}).get("inferred_dtype") if group_column else None

    if group_column and g_type in ("text", "identifier"):
        raise ValueError(f"Grouping column '{group_column}' has too many unique values ({g_type}). Choose a categorical column.")

    if chart_type == "histogram":
        if x_type != "numerical":
            raise ValueError(f"Histogram requires a numerical column; '{x_column}' is {x_type}.")
        s = pd.to_numeric(df[x_column], errors="coerce").dropna()
        if len(s) == 0:
            return clean_json({"chart_type": "histogram", "empty": True, "data": []})
        if s.nunique() <= 15:
            vc = s.value_counts().sort_index()
            data = [{"bin": f"{k:g}", "count": int(v)} for k, v in vc.items()]
        else:
            counts, edges = np.histogram(s.values, bins=min(24, max(6, int(np.sqrt(len(s))))))
            data = [{"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "count": int(counts[i])} for i in range(len(counts))]
        return clean_json({"chart_type": "histogram", "x_column": x_column, "empty": False, "data": data})

    if chart_type == "grouped_bar":
        if x_type in ("text", "identifier"):
            raise ValueError(f"Grouped bar chart cannot use '{x_type}' column '{x_column}' on X-axis.")
        if not group_column:
            raise ValueError("Grouped bar chart requires selecting a Grouping column.")
        top_x = df[x_column].fillna("Missing").astype(str).value_counts().head(12).index.tolist()
        top_g = df[group_column].fillna("Missing").astype(str).value_counts().head(6).index.tolist()
        sub = df[df[x_column].fillna("Missing").astype(str).isin(top_x) & df[group_column].fillna("Missing").astype(str).isin(top_g)].copy()
        sub["_x"] = sub[x_column].fillna("Missing").astype(str)
        sub["_g"] = sub[group_column].fillna("Missing").astype(str)
        if y_column and agg != "count":
            if y_type != "numerical":
                raise ValueError(f"Y-axis '{y_column}' must be numerical for '{agg}' aggregation.")
            sub["_y"] = pd.to_numeric(sub[y_column], errors="coerce")
            sub = sub.dropna(subset=["_y"])
            if agg == "percentage":
                piv = pd.crosstab(sub["_x"], sub["_g"], normalize="index") * 100.0
            else:
                piv = sub.groupby(["_x", "_g"], observed=True)["_y"].agg(agg).unstack(fill_value=0)
        else:
            if agg == "percentage":
                piv = pd.crosstab(sub["_x"], sub["_g"], normalize="index") * 100.0
            else:
                piv = pd.crosstab(sub["_x"], sub["_g"])

        rows = []
        for x_val in top_x:
            if x_val in piv.index:
                item: Dict[str, Any] = {"category": str(x_val)}
                for g_val in top_g:
                    v = piv.loc[x_val, g_val] if g_val in piv.columns else 0
                    item[str(g_val)] = round(float(v), 2) if pd.notna(v) else 0
                rows.append(item)
        return clean_json({
            "chart_type": "grouped_bar",
            "x_column": x_column,
            "y_column": y_column,
            "group_column": group_column,
            "groups": [str(g) for g in top_g],
            "agg": agg,
            "empty": len(rows) == 0,
            "data": rows,
        })

    if chart_type in ("bar", "donut", "pie", "countplot"):
        if x_type in ("text", "identifier"):
            raise ValueError(f"{chart_type.title()} is unsuitable for high-cardinality '{x_type}' column '{x_column}'.")
        if y_column and chart_type not in ("countplot", "donut", "pie") and agg not in ("count", "percentage"):
            if y_type != "numerical":
                raise ValueError(f"Aggregated bar chart Y-axis requires a numerical column; '{y_column}' is {y_type}.")
            tmp = pd.DataFrame({
                "x": df[x_column].fillna("Missing").astype(str),
                "y": pd.to_numeric(df[y_column], errors="coerce"),
            }).dropna(subset=["y"])
            grp = tmp.groupby("x", observed=True)["y"]
            agg_series = {"mean": grp.mean(), "median": grp.median(), "sum": grp.sum()}[agg]
            counts = grp.count()
            combined = pd.DataFrame({"value": agg_series, "count": counts}).sort_values("count", ascending=False).head(25)
            data = [
                {"category": str(idx), "value": round(float(row["value"]), 3), "count": int(row["count"])}
                for idx, row in combined.iterrows()
            ]
            return clean_json({
                "chart_type": chart_type, "x_column": x_column, "y_column": y_column, "agg": agg, "empty": False, "data": data
            })
        else:
            vc = df[x_column].fillna("Missing").astype(str).value_counts().head(20)
            total = max(1, int(len(df)))
            data = [
                {
                    "category": str(k),
                    "value": round((int(v) / total) * 100.0, 2) if agg == "percentage" else int(v),
                    "count": int(v),
                    "pct": round((int(v) / total) * 100.0, 2),
                }
                for k, v in vc.items()
            ]
            return clean_json({"chart_type": chart_type, "x_column": x_column, "agg": agg, "empty": False, "data": data})

    if chart_type in ("boxplot", "violin"):
        if not y_column or y_type != "numerical":
            raise ValueError(f"{chart_type.title()} requires a numerical Y-axis column.")
        if x_type in ("text", "identifier"):
            raise ValueError(f"Grouping column '{x_column}' has too many unique values ({x_type}).")
        tmp = pd.DataFrame({
            "x": df[x_column].fillna("Missing").astype(str),
            "y": pd.to_numeric(df[y_column], errors="coerce"),
        }).dropna(subset=["y"])
        top_groups = tmp["x"].value_counts().head(12).index.tolist()
        tmp = tmp[tmp["x"].isin(top_groups)]
        stats_rows = []
        for grp_name in top_groups:
            vals = tmp.loc[tmp["x"] == grp_name, "y"]
            if len(vals) == 0:
                continue
            q1, med, q3 = float(vals.quantile(0.25)), float(vals.quantile(0.5)), float(vals.quantile(0.75))
            iqr = q3 - q1
            low_w = float(vals[vals >= q1 - 1.5 * iqr].min()) if len(vals) else q1
            high_w = float(vals[vals <= q3 + 1.5 * iqr].max()) if len(vals) else q3
            stats_rows.append({
                "group": str(grp_name),
                "count": int(len(vals)),
                "min": round(float(vals.min()), 3),
                "whisker_low": round(low_w, 3),
                "q1": round(q1, 3),
                "median": round(med, 3),
                "mean": round(float(vals.mean()), 3),
                "q3": round(q3, 3),
                "whisker_high": round(high_w, 3),
                "max": round(float(vals.max()), 3),
            })
        return clean_json({
            "chart_type": chart_type, "x_column": x_column, "y_column": y_column, "empty": False, "data": stats_rows
        })

    if chart_type == "scatter":
        if not y_column or x_type != "numerical" or y_type != "numerical":
            raise ValueError("Scatter plot requires two numerical columns (X and Y).")
        cols = [x_column, y_column] + ([group_column] if group_column else [])
        tmp = df[cols].copy()
        tmp[x_column] = pd.to_numeric(tmp[x_column], errors="coerce")
        tmp[y_column] = pd.to_numeric(tmp[y_column], errors="coerce")
        tmp = tmp.dropna(subset=[x_column, y_column])
        if len(tmp) > 800:
            tmp = tmp.sample(800, random_state=42)
        points = []
        for _, r in tmp.iterrows():
            pt: Dict[str, Any] = {"x": float(r[x_column]), "y": float(r[y_column])}
            if group_column:
                pt["group"] = str(r[group_column])
            points.append(pt)
        return clean_json({
            "chart_type": "scatter", "x_column": x_column, "y_column": y_column, "group_column": group_column, "empty": False, "data": points
        })

    if chart_type == "heatmap":
        if not y_column:
            raise ValueError("Heatmap requires both X and Y categorical columns.")
        if x_type in ("text", "identifier") or y_type in ("text", "identifier"):
            raise ValueError("Heatmap requires low/moderate-cardinality categorical columns.")
        top_x = df[x_column].fillna("Missing").astype(str).value_counts().head(10).index
        top_y = df[y_column].fillna("Missing").astype(str).value_counts().head(10).index
        sub = df[df[x_column].fillna("Missing").astype(str).isin(top_x) & df[y_column].fillna("Missing").astype(str).isin(top_y)]
        ct = pd.crosstab(sub[y_column].fillna("Missing").astype(str), sub[x_column].fillna("Missing").astype(str))
        cells = []
        for y_val in ct.index:
            for x_val in ct.columns:
                cells.append({"x": str(x_val), "y": str(y_val), "count": int(ct.loc[y_val, x_val])})
        return clean_json({
            "chart_type": "heatmap",
            "x_column": x_column,
            "y_column": y_column,
            "x_labels": [str(c) for c in ct.columns],
            "y_labels": [str(r) for r in ct.index],
            "empty": False,
            "data": cells,
        })

    if chart_type in ("timeseries", "line", "area"):
        if x_type != "datetime":
            raise ValueError(f"{chart_type.title()} chart requires a datetime X-axis column; '{x_column}' is {x_type}.")
        dt = get_parsed_dt(df, x_column)
        valid_mask = dt.notna()
        valid = df.loc[valid_mask].copy()
        if len(valid) == 0:
            return clean_json({"chart_type": chart_type, "empty": True, "data": []})
        valid["_dt"] = dt.loc[valid_mask]
        span_days = max(1, (valid["_dt"].max() - valid["_dt"].min()).days)
        if date_granularity == "day":
            freq = "D"
        elif date_granularity == "week":
            freq = "W"
        elif date_granularity == "month":
            freq = "M"
        else:
            freq = "D" if span_days <= 90 else ("W" if span_days <= 540 else "M")

        valid["_period"] = valid["_dt"].dt.to_period(freq).astype(str)

        if group_column:
            top_g = valid[group_column].fillna("Missing").astype(str).value_counts().head(5).index.tolist()
            valid["_g"] = valid[group_column].fillna("Missing").astype(str)
            valid = valid[valid["_g"].isin(top_g)]
            if y_column and y_type == "numerical" and agg != "count":
                valid["_y"] = pd.to_numeric(valid[y_column], errors="coerce")
                piv = valid.dropna(subset=["_y"]).groupby(["_period", "_g"], observed=True)["_y"].agg(
                    "mean" if agg == "percentage" else agg
                ).unstack(fill_value=None)
            else:
                piv = pd.crosstab(valid["_period"], valid["_g"])
            data = []
            for p_idx in sorted(piv.index):
                item: Dict[str, Any] = {"period": str(p_idx)}
                for g_val in top_g:
                    v = piv.loc[p_idx, g_val] if g_val in piv.columns else None
                    item[str(g_val)] = round(float(v), 3) if v is not None and pd.notna(v) else None
                data.append(item)
            return clean_json({
                "chart_type": chart_type,
                "x_column": x_column,
                "y_column": y_column,
                "group_column": group_column,
                "groups": [str(g) for g in top_g],
                "freq": freq,
                "empty": False,
                "data": data,
            })

        if y_column and y_type == "numerical" and agg not in ("count", "percentage"):
            valid["_y"] = pd.to_numeric(valid[y_column], errors="coerce")
            grp = valid.dropna(subset=["_y"]).groupby("_period", observed=True)["_y"]
            series = grp.mean() if agg == "mean" else (grp.median() if agg == "median" else grp.sum())
            cnts = grp.count()
            data = [
                {"period": str(idx), "value": round(float(series[idx]), 3), "count": int(cnts[idx])}
                for idx in sorted(series.index)
            ]
        else:
            cnts = valid.groupby("_period", observed=True).size()
            tot = max(1, int(cnts.sum()))
            data = [
                {
                    "period": str(idx),
                    "value": round((int(cnts[idx]) / tot) * 100.0, 2) if agg == "percentage" else int(cnts[idx]),
                    "count": int(cnts[idx]),
                }
                for idx in sorted(cnts.index)
            ]
        return clean_json({
            "chart_type": chart_type, "x_column": x_column, "y_column": y_column, "freq": freq, "empty": False, "data": data
        })

    raise ValueError(f"Unsupported chart type '{chart_type}'.")
