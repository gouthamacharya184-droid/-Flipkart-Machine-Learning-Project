"""Leakage-safe Machine Learning Laboratory, Evaluation, Comparison, and Explainability engine."""

from __future__ import annotations

import logging
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import (
    GroupKFold,
    GroupShuffleSplit,
    RandomizedSearchCV,
    StratifiedGroupKFold,
    StratifiedKFold,
    TimeSeriesSplit,
    train_test_split,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder, OneHotEncoder, StandardScaler
from sklearn.svm import SVC, LinearSVC
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import ColumnMapping, Dataset, MLModelRun
from app.services.filtering import get_dataset_and_df
from app.utils.security import safe_resolve_path
from app.utils.stats_helpers import clean_json, cramers_v_corrected

try:
    from xgboost import XGBClassifier
    _HAS_XGBOOST = True
except Exception:
    XGBClassifier = None
    _HAS_XGBOOST = False

try:
    import shap
    _HAS_SHAP = True
except Exception:
    shap = None
    _HAS_SHAP = False


logger = logging.getLogger(__name__)
_EXECUTOR = ThreadPoolExecutor(max_workers=2)

ALGORITHM_LABELS: Dict[str, str] = {
    "logistic_regression": "Logistic Regression",
    "decision_tree": "Decision Tree",
    "random_forest": "Random Forest",
    "gradient_boosting": "Gradient Boosting",
    "xgboost": "XGBoost",
    "svm": "Support Vector Machine (SVM)",
}


# ---------------------------------------------------------------------------
# Module-level scikit-learn custom transformers (safe for joblib pickling)
# ---------------------------------------------------------------------------


class DateFeatureExtractor(BaseEstimator, TransformerMixin):
    """Extract calendar features (hour, dayofweek, month, is_weekend) from datetime columns."""

    def fit(self, X, y=None):
        df = pd.DataFrame(X)
        self.columns_ = list(df.columns)
        self.feature_names_ = []
        for col in self.columns_:
            self.feature_names_.extend([f"{col}_hour", f"{col}_dow", f"{col}_month", f"{col}_weekend"])
        return self

    def transform(self, X):
        df = pd.DataFrame(X, columns=getattr(self, "columns_", None))
        arrays = []
        for col in df.columns:
            dt = pd.to_datetime(df[col], errors="coerce", format="mixed")
            hour = dt.dt.hour.fillna(-1).to_numpy(dtype=float)
            dow = dt.dt.dayofweek.fillna(-1).to_numpy(dtype=float)
            month = dt.dt.month.fillna(-1).to_numpy(dtype=float)
            weekend = (dow >= 5).astype(float)
            arrays.extend([hour, dow, month, weekend])
        if not arrays:
            return np.empty((len(df), 0), dtype=float)
        return np.column_stack(arrays)

    def get_feature_names_out(self, input_features=None):
        return np.array(self.feature_names_)


class SafeTextColumnExtractor(BaseEstimator, TransformerMixin):
    """Convert a single text column (1D or 2D slice) into a clean 1D list of strings for TfidfVectorizer."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        if isinstance(X, pd.DataFrame):
            s = X.iloc[:, 0]
        elif isinstance(X, pd.Series):
            s = X
        else:
            arr = np.asarray(X)
            s = pd.Series(arr[:, 0] if arr.ndim > 1 else arr)
        return s.fillna("").astype(str).tolist()


class NumericCoercer(BaseEstimator, TransformerMixin):
    """Coerce string-formatted numbers safely to float64 before imputation/scaling."""

    def fit(self, X, y=None):
        df = pd.DataFrame(X)
        self.n_features_in_ = df.shape[1]
        return self

    def transform(self, X):
        df = pd.DataFrame(X)
        out = pd.DataFrame(index=df.index)
        for col in df.columns:
            out[col] = pd.to_numeric(df[col], errors="coerce")
        return out.to_numpy(dtype=float)


class CategoricalStringCoercer(BaseEstimator, TransformerMixin):
    """Coerce categorical features consistently to string before imputation/encoding."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        df = pd.DataFrame(X)
        out = df.copy()
        for col in out.columns:
            out[col] = out[col].where(out[col].notna(), np.nan)
            mask = out[col].notna()
            out.loc[mask, col] = out.loc[mask, col].astype(str)
        return out.to_numpy(dtype=object)


# ---------------------------------------------------------------------------
# Target Inspection & Leakage Scanner
# ---------------------------------------------------------------------------


def inspect_target_variable(
    db: Session,
    dataset_id: str,
    target_column: str,
    dataset_version: str = "original",
) -> Dict[str, Any]:
    """Inspect observed target distribution without assuming CSAT scale."""
    _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, dataset_version)
    if target_column not in df.columns:
        raise ValueError(f"Column '{target_column}' not found in dataset.")

    raw = df[target_column]
    missing_count = int(raw.isna().sum())
    non_null = raw.dropna()
    valid_count = int(len(non_null))
    if valid_count < 10:
        raise ValueError(f"Target column '{target_column}' has too few valid rows ({valid_count}) for ML.")

    mapping_row = (
        db.query(ColumnMapping)
        .filter(ColumnMapping.dataset_id == dataset_id, ColumnMapping.column_name == target_column)
        .first()
    )

    num_vals = pd.to_numeric(non_null, errors="coerce")
    is_numeric = float(num_vals.notna().mean()) >= 0.90
    unique_count = int(non_null.nunique())

    distribution = []
    suggested_bins = []
    recommended_mode = "direct"

    if is_numeric:
        clean_num = num_vals.dropna()
        vmin, vmax = float(clean_num.min()), float(clean_num.max())
        vc = clean_num.value_counts().sort_index()
        if unique_count <= 20:
            distribution = [
                {"value": f"{k:g}", "numeric_value": float(k), "count": int(v), "pct": round((int(v) / len(clean_num)) * 100.0, 2)}
                for k, v in vc.items()
            ]
        else:
            counts, edges = np.histogram(clean_num.values, bins=10)
            distribution = [
                {"value": f"{edges[i]:.2f} - {edges[i+1]:.2f}", "count": int(counts[i]), "pct": round((int(counts[i]) / len(clean_num)) * 100.0, 2)}
                for i in range(len(counts))
            ]

        # Suggest dynamic Low / Medium / High bins grounded strictly in observed [vmin, vmax]
        span = vmax - vmin
        if span > 0:
            if np.allclose(clean_num, np.round(clean_num)) and span <= 10 and unique_count >= 3:
                low_max = math.floor(vmin + 0.35 * span)
                med_max = math.floor(vmin + 0.70 * span)
                if med_max <= low_max:
                    med_max = low_max + 1
                if med_max >= vmax:
                    suggested_bins = [
                        {"label": "Low", "min": vmin, "max": low_max, "include_min": True, "include_max": True},
                        {"label": "High", "min": low_max, "max": vmax, "include_min": False, "include_max": True},
                    ]
                else:
                    suggested_bins = [
                        {"label": "Low", "min": vmin, "max": low_max, "include_min": True, "include_max": True},
                        {"label": "Medium", "min": low_max, "max": med_max, "include_min": False, "include_max": True},
                        {"label": "High", "min": med_max, "max": vmax, "include_min": False, "include_max": True},
                    ]
            else:
                q33 = round(float(clean_num.quantile(0.33)), 3)
                q67 = round(float(clean_num.quantile(0.67)), 3)
                if q33 < q67 < vmax:
                    suggested_bins = [
                        {"label": "Low", "min": vmin, "max": q33, "include_min": True, "include_max": True},
                        {"label": "Medium", "min": q33, "max": q67, "include_min": False, "include_max": True},
                        {"label": "High", "min": q67, "max": vmax, "include_min": False, "include_max": True},
                    ]
                else:
                    med = round(float(clean_num.median()), 3)
                    suggested_bins = [
                        {"label": "Low", "min": vmin, "max": med, "include_min": True, "include_max": True},
                        {"label": "High", "min": med, "max": vmax, "include_min": False, "include_max": True},
                    ]
        if unique_count > 10:
            recommended_mode = "binned"
        stats_summary = {
            "min": vmin,
            "max": vmax,
            "mean": round(float(clean_num.mean()), 4),
            "median": round(float(clean_num.median()), 4),
            "std": round(float(clean_num.std(ddof=1)), 4) if len(clean_num) > 1 else 0.0,
        }
    else:
        vc = non_null.astype(str).value_counts()
        distribution = [
            {"value": str(k), "count": int(v), "pct": round((int(v) / valid_count) * 100.0, 2)}
            for k, v in vc.head(25).items()
        ]
        stats_summary = None

    # Class imbalance warning
    counts_only = [d["count"] for d in distribution if d["count"] > 0]
    imbalance_ratio = round(max(counts_only) / max(1, min(counts_only)), 2) if counts_only else 1.0

    return clean_json({
        "target_column": target_column,
        "mapping_role": mapping_row.semantic_role if mapping_row else "unmapped",
        "mapping_confirmed": bool(mapping_row.confirmed) if mapping_row else False,
        "is_numeric": is_numeric,
        "valid_count": valid_count,
        "missing_count": missing_count,
        "unique_count": unique_count,
        "stats": stats_summary,
        "distribution": distribution,
        "recommended_mode": recommended_mode,
        "suggested_bins": suggested_bins,
        "imbalance_ratio": imbalance_ratio,
        "is_imbalanced": imbalance_ratio >= 2.5,
        "xgboost_available": _HAS_XGBOOST,
        "shap_available": _HAS_SHAP,
    })


def scan_feature_leakage(
    db: Session,
    dataset_id: str,
    target_column: str,
    dataset_version: str = "original",
) -> Dict[str, Any]:
    """Scan all candidate features for target leakage, IDs, post-outcome data, and duplicates."""
    _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, dataset_version)
    if target_column not in df.columns:
        raise ValueError(f"Target column '{target_column}' not found.")

    mappings = db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    col_role = {m.column_name: m.semantic_role for m in mappings}

    valid_df = df.dropna(subset=[target_column]).copy()
    sample_df = valid_df.sample(min(len(valid_df), 5000), random_state=42) if len(valid_df) > 5000 else valid_df
    t_num = pd.to_numeric(sample_df[target_column], errors="coerce")
    target_is_num = float(t_num.notna().mean()) >= 0.85

    findings: List[Dict[str, Any]] = []
    for col in df.columns:
        if col == target_column:
            continue
        prof = col_profiles.get(col, {})
        role = col_role.get(col, "unmapped")
        inferred = prof.get("inferred_dtype", "categorical")
        norm = col.lower().replace("_", " ").replace("-", " ")

        default_include = True
        severity = "ok"
        reasons: List[str] = []

        # 1. Identifier exclusion
        if role in ("interaction_id", "order_id", "customer_id") or inferred == "identifier":
            default_include = False
            severity = "excluded_auto"
            reasons.append("Identifier/high-uniqueness column excluded to prevent ID memorization.")

        # 2. Constant or mostly missing
        if prof.get("is_constant") or prof.get("missing_pct", 0) >= 95.0:
            default_include = False
            severity = "excluded_auto"
            reasons.append("Constant or >95% missing column provides no predictive signal.")

        # 3. Post-outcome columns
        if role == "survey_response_date" or any(tok in norm for tok in ("survey", "satisfaction", "csat", "nps", "feedback score")):
            default_include = False
            severity = "leakage_risk"
            reasons.append("Potential post-outcome or target-proxy column.")

        # 4. Text remarks containing explicit rating phrases
        if role == "customer_remarks" or inferred == "text":
            default_include = False
            severity = "warning"
            sample_texts = sample_df[col].dropna().astype(str).head(500).str.lower()
            explicit_hits = int(sample_texts.str.contains(r"\b(?:[1-5]\s*star|csat|rating\s*[1-5]|10/10)\b", regex=True).sum())
            if explicit_hits > 0:
                reasons.append(f"Customer remarks contain {explicit_hits} explicit rating mentions (potential label leakage).")
            else:
                reasons.append("Free-text feedback excluded by default to prevent post-interaction leakage; opt-in via TF-IDF if appropriate.")

        # 5. Suspiciously predictive statistical check
        if default_include:
            if inferred == "numerical" and target_is_num:
                x_num = pd.to_numeric(sample_df[col], errors="coerce")
                paired = pd.DataFrame({"x": x_num, "y": t_num}).dropna()
                if len(paired) >= 20 and paired["x"].nunique() > 1 and paired["y"].nunique() > 1:
                    corr = abs(float(paired["x"].corr(paired["y"], method="spearman")))
                    if math.isfinite(corr) and corr >= 0.92:
                        severity = "warning"
                        reasons.append(f"Suspiciously high Spearman correlation ({corr:.3f}) with target; verify no post-outcome leakage.")
            elif inferred == "categorical" and 2 <= sample_df[col].nunique(dropna=True) <= 30:
                cv = cramers_v_corrected(sample_df[col].astype(str), sample_df[target_column].astype(str))
                if cv is not None and cv >= 0.90:
                    severity = "warning"
                    reasons.append(f"Suspiciously high association Cramér's V ({cv:.3f}) with target; verify no target proxy.")

        findings.append({
            "column_name": col,
            "semantic_role": role,
            "inferred_dtype": inferred,
            "missing_pct": prof.get("missing_pct", 0.0),
            "unique_count": prof.get("unique_count", 0),
            "default_include": default_include,
            "severity": severity,
            "reasons": reasons,
        })

    dup_rows = int(df.duplicated().sum())
    return clean_json({
        "target_column": target_column,
        "total_candidate_features": len(findings),
        "duplicate_rows_detected": dup_rows,
        "duplicate_warning": (
            f"{dup_rows} exact duplicate rows detected. Enable duplicate-aware split grouping so identical records never leak across train and test."
            if dup_rows > 0 else None
        ),
        "features": findings,
    })


# ---------------------------------------------------------------------------
# Target Transformation & Pipeline Construction
# ---------------------------------------------------------------------------


def _apply_target_mapping(series: pd.Series, mapping_cfg: Dict[str, Any]) -> Tuple[pd.Series, Dict[str, Any]]:
    """Map target series to discrete string class labels based on confirmed mapping config."""
    mode = mapping_cfg.get("mode", "direct")
    if mode == "direct":
        num = pd.to_numeric(series, errors="coerce")
        if float(num.notna().mean()) >= 0.95 and np.allclose(num.dropna(), np.round(num.dropna())):
            labels = num.map(lambda v: f"{int(round(v))}" if pd.notna(v) else np.nan)
        else:
            labels = series.where(series.notna(), np.nan).astype(str)
            labels = labels.where(series.notna(), np.nan)
        return labels, {"mode": "direct"}

    if mode == "binned":
        bins = mapping_cfg.get("bins") or []
        if len(bins) < 2:
            raise ValueError("Binned target mapping requires at least 2 class intervals.")
        num = pd.to_numeric(series, errors="coerce")
        out = pd.Series(np.nan, index=series.index, dtype=object)
        for b in bins:
            lbl = str(b["label"]).strip()
            b_min = float(b["min"])
            b_max = float(b["max"])
            inc_min = bool(b.get("include_min", True))
            inc_max = bool(b.get("include_max", True))
            cond_min = (num >= b_min) if inc_min else (num > b_min)
            cond_max = (num <= b_max) if inc_max else (num < b_max)
            mask = num.notna() & cond_min & cond_max
            out.loc[mask] = lbl
        return out, {"mode": "binned", "bins": bins}

    raise ValueError(f"Unsupported target mapping mode '{mode}'.")


def _build_preprocessor(
    num_cols: List[str],
    cat_cols: List[str],
    dt_cols: List[str],
    text_cols: List[str],
) -> ColumnTransformer:
    transformers = []
    if num_cols:
        num_pipe = Pipeline([
            ("coerce", NumericCoercer()),
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ])
        transformers.append(("num", num_pipe, num_cols))

    if cat_cols:
        cat_pipe = Pipeline([
            ("coerce", CategoricalStringCoercer()),
            ("imputer", SimpleImputer(strategy="constant", fill_value="Missing")),
            ("ohe", OneHotEncoder(handle_unknown="ignore", max_categories=35, sparse_output=False)),
        ])
        transformers.append(("cat", cat_pipe, cat_cols))

    if dt_cols:
        dt_pipe = Pipeline([
            ("extract", DateFeatureExtractor()),
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ])
        transformers.append(("dt", dt_pipe, dt_cols))

    for idx, t_col in enumerate(text_cols):
        txt_pipe = Pipeline([
            ("extract", SafeTextColumnExtractor()),
            ("tfidf", TfidfVectorizer(max_features=120, stop_words="english")),
        ])
        transformers.append((f"txt_{idx}", txt_pipe, [t_col]))

    if not transformers:
        raise ValueError("No usable numerical, categorical, datetime, or text features remain after selection.")

    return ColumnTransformer(transformers=transformers, remainder="drop")


def _build_estimator_and_grid(
    algorithm: str,
    class_balance: str,
    random_seed: int,
    n_train_rows: int,
    n_classes: int,
) -> Tuple[Any, Dict[str, List[Any]], bool]:
    cw = "balanced" if class_balance == "balanced" else None
    uses_sample_weight = False
    param_grid: Dict[str, List[Any]] = {}

    if algorithm == "logistic_regression":
        est = LogisticRegression(max_iter=1000, class_weight=cw, random_state=random_seed)
        param_grid = {"clf__C": [0.2, 1.0, 3.0]}
    elif algorithm == "decision_tree":
        est = DecisionTreeClassifier(max_depth=10, min_samples_leaf=5, class_weight=cw, random_state=random_seed)
        param_grid = {"clf__max_depth": [5, 10, 16, None], "clf__min_samples_leaf": [3, 8, 15]}
    elif algorithm == "random_forest":
        est = RandomForestClassifier(
            n_estimators=150, max_depth=14, min_samples_leaf=3, class_weight=cw, random_state=random_seed, n_jobs=1
        )
        param_grid = {"clf__n_estimators": [100, 180], "clf__max_depth": [8, 14, None], "clf__min_samples_leaf": [2, 5]}
    elif algorithm == "gradient_boosting":
        est = GradientBoostingClassifier(n_estimators=120, learning_rate=0.08, max_depth=4, random_state=random_seed)
        uses_sample_weight = class_balance == "balanced"
        param_grid = {"clf__n_estimators": [80, 140], "clf__learning_rate": [0.05, 0.1], "clf__max_depth": [3, 5]}
    elif algorithm == "xgboost":
        if not _HAS_XGBOOST:
            raise ValueError("XGBoost is not installed in the Python environment.")
        est = XGBClassifier(
            n_estimators=150,
            learning_rate=0.08,
            max_depth=5,
            objective="binary:logistic" if n_classes == 2 else "multi:softprob",
            eval_metric="logloss" if n_classes == 2 else "mlogloss",
            random_state=random_seed,
            n_jobs=1,
        )
        uses_sample_weight = class_balance == "balanced"
        param_grid = {"clf__n_estimators": [100, 160], "clf__max_depth": [4, 6], "clf__learning_rate": [0.05, 0.12]}
    elif algorithm == "svm":
        if n_train_rows > 12000:
            est = CalibratedClassifierCV(LinearSVC(class_weight=cw, random_state=random_seed, max_iter=2000), cv=3)
        else:
            est = SVC(kernel="rbf", probability=True, class_weight=cw, random_state=random_seed)
            param_grid = {"clf__C": [0.5, 1.0, 3.0], "clf__gamma": ["scale", "auto"]}
    else:
        raise ValueError(f"Unsupported algorithm '{algorithm}'.")

    return est, param_grid, uses_sample_weight


# ---------------------------------------------------------------------------
# Explainability Helpers
# ---------------------------------------------------------------------------


def _map_transformed_to_raw_feature(transformed_name: str, raw_features: List[str]) -> str:
    """Map ColumnTransformer output feature name back to original raw input feature name."""
    # Strip transformer prefix (num__, cat__, dt__, txt_0__)
    if "__" in transformed_name:
        _, rest = transformed_name.split("__", 1)
    else:
        rest = transformed_name

    # Exact match or longest prefix match against raw_features
    matches = [f for f in raw_features if rest == f or rest.startswith(f + "_")]
    if matches:
        return max(matches, key=len)
    return rest


def _compute_explainability(
    pipeline: Pipeline,
    X_train: pd.DataFrame,
    X_test: pd.DataFrame,
    y_test: np.ndarray,
    raw_features: List[str],
    class_names: List[str],
    random_seed: int,
) -> Dict[str, Any]:
    """Compute native feature importance, held-out permutation importance, and SHAP/local attributions."""
    # 1. Native importance aggregated back to raw features
    native_scores: Dict[str, float] = {f: 0.0 for f in raw_features}
    try:
        prep: ColumnTransformer = pipeline.named_steps["prep"]
        clf = pipeline.named_steps["clf"]
        out_names = list(prep.get_feature_names_out())

        raw_imp = None
        if hasattr(clf, "feature_importances_"):
            raw_imp = np.abs(np.asarray(clf.feature_importances_, dtype=float))
        elif hasattr(clf, "coef_"):
            coef = np.asarray(clf.coef_, dtype=float)
            raw_imp = np.mean(np.abs(coef), axis=0) if coef.ndim > 1 else np.abs(coef)

        if raw_imp is not None and len(raw_imp) == len(out_names):
            for fname, val in zip(out_names, raw_imp):
                raw_col = _map_transformed_to_raw_feature(str(fname), raw_features)
                if raw_col in native_scores:
                    native_scores[raw_col] += float(val)
    except Exception:
        pass

    total_nat = sum(native_scores.values())
    native_list = [
        {"feature": f, "importance": round((v / total_nat), 4) if total_nat > 0 else 0.0}
        for f, v in sorted(native_scores.items(), key=lambda x: x[1], reverse=True)
    ]

    # 2. Permutation importance strictly on held-out test split
    perm_list: List[Dict[str, Any]] = []
    try:
        n_eval = min(len(X_test), 1500)
        if n_eval >= 10:
            X_perm = X_test.iloc[:n_eval]
            y_perm = y_test[:n_eval]
            perm = permutation_importance(
                pipeline, X_perm, y_perm, n_repeats=5, scoring="f1_macro", random_state=random_seed, n_jobs=1
            )
            for idx, col in enumerate(raw_features):
                perm_list.append({
                    "feature": col,
                    "importance_mean": round(float(perm.importances_mean[idx]), 4),
                    "importance_std": round(float(perm.importances_std[idx]), 4),
                })
            perm_list.sort(key=lambda x: x["importance_mean"], reverse=True)
    except Exception:
        pass

    # 3. SHAP summary (if shap installed) or perturbation-based global Shapley proxy
    shap_summary: List[Dict[str, Any]] = []
    shap_method = "perturbation_attribution"
    if _HAS_SHAP:
        try:
            prep = pipeline.named_steps["prep"]
            clf = pipeline.named_steps["clf"]
            X_bg = prep.transform(X_train.iloc[: min(len(X_train), 100)])
            X_ex = prep.transform(X_test.iloc[: min(len(X_test), 150)])
            out_names = list(prep.get_feature_names_out())
            if hasattr(clf, "feature_importances_") and not isinstance(clf, CalibratedClassifierCV):
                explainer = shap.TreeExplainer(clf)
                sv = explainer.shap_values(X_ex)
                shap_method = "shap_tree_explainer"
            elif hasattr(clf, "coef_"):
                explainer = shap.LinearExplainer(clf, X_bg)
                sv = explainer.shap_values(X_ex)
                shap_method = "shap_linear_explainer"
            else:
                sv = None

            if sv is not None:
                if isinstance(sv, list):
                    agg_abs = np.mean([np.mean(np.abs(arr), axis=0) for arr in sv], axis=0)
                else:
                    arr = np.asarray(sv)
                    agg_abs = np.mean(np.abs(arr), axis=(0, 2)) if arr.ndim == 3 else np.mean(np.abs(arr), axis=0)
                raw_shap: Dict[str, float] = {f: 0.0 for f in raw_features}
                for fname, val in zip(out_names, agg_abs):
                    rc = _map_transformed_to_raw_feature(str(fname), raw_features)
                    if rc in raw_shap:
                        raw_shap[rc] += float(val)
                shap_summary = [
                    {"feature": f, "mean_abs_attribution": round(v, 5)}
                    for f, v in sorted(raw_shap.items(), key=lambda x: x[1], reverse=True)
                ]
        except Exception:
            shap_summary = []

    if not shap_summary:
        # Deterministic perturbation attribution on representative test samples
        try:
            n_sample = min(len(X_test), 80)
            if n_sample >= 5 and hasattr(pipeline, "predict_proba"):
                X_sub = X_test.iloc[:n_sample].copy()
                base_probs = pipeline.predict_proba(X_sub)
                # Baseline fill values from training set
                baselines = {}
                for col in raw_features:
                    s = X_train[col].dropna()
                    if len(s) == 0:
                        baselines[col] = np.nan
                    elif pd.api.types.is_numeric_dtype(s):
                        baselines[col] = float(s.median())
                    else:
                        baselines[col] = s.mode().iloc[0]
                raw_attr = {}
                for col in raw_features:
                    X_mod = X_sub.copy()
                    X_mod[col] = baselines[col]
                    mod_probs = pipeline.predict_proba(X_mod)
                    raw_attr[col] = round(float(np.mean(np.abs(base_probs - mod_probs))), 5)
                shap_summary = [
                    {"feature": f, "mean_abs_attribution": v}
                    for f, v in sorted(raw_attr.items(), key=lambda x: x[1], reverse=True)
                ]
        except Exception:
            pass

    return clean_json({
        "native_importance": native_list,
        "permutation_importance": perm_list,
        "attribution_summary": shap_summary,
        "attribution_method": shap_method,
        "causation_disclaimer": (
            "Feature importance and SHAP/permutation attributions measure predictive contribution within this trained model. "
            "They do NOT prove causal impact on customer satisfaction."
        ),
    })


def explain_single_instance(
    bundle: Dict[str, Any],
    input_df: pd.DataFrame,
    predicted_idx: int,
) -> List[Dict[str, Any]]:
    """Compute per-feature local contribution explaining why an individual prediction leaned toward predicted_idx."""
    pipeline: Pipeline = bundle["pipeline"]
    raw_features: List[str] = bundle["feature_columns"]
    baselines: Dict[str, Any] = bundle.get("feature_baselines", {})

    if not hasattr(pipeline, "predict_proba"):
        return []

    base_proba = float(pipeline.predict_proba(input_df)[0][predicted_idx])
    contributions: List[Dict[str, Any]] = []
    for col in raw_features:
        if col not in baselines:
            continue
        mod = input_df.copy()
        mod[col] = baselines[col]
        mod_proba = float(pipeline.predict_proba(mod)[0][predicted_idx])
        delta = base_proba - mod_proba
        val = input_df.iloc[0][col]
        contributions.append({
            "feature": col,
            "input_value": None if pd.isna(val) else str(val),
            "probability_impact": round(delta, 4),
            "direction": "increases_probability" if delta >= 0 else "decreases_probability",
        })
    contributions.sort(key=lambda x: abs(x["probability_impact"]), reverse=True)
    return contributions[:10]


# ---------------------------------------------------------------------------
# Training Execution & Model Selection
# ---------------------------------------------------------------------------


def _execute_single_algorithm(
    df: pd.DataFrame,
    col_profiles: Dict[str, Dict[str, Any]],
    role_map: Dict[str, str],
    run_id: str,
    dataset_id: str,
    dataset_version: str,
    algorithm: str,
    target_column: str,
    target_mapping: Dict[str, Any],
    feature_columns: List[str],
    config: Dict[str, Any],
    db: Session,
) -> None:
    start_time = time.perf_counter()
    run = db.query(MLModelRun).filter(MLModelRun.id == run_id).first()
    if not run:
        return

    try:
        run.status = "running"
        run.progress_pct = 10
        db.commit()

        # Validate target & features exist
        valid_features = [c for c in feature_columns if c in df.columns and c != target_column]
        if not valid_features:
            raise ValueError("No valid feature columns selected.")

        # Apply target mapping & drop missing targets
        mapped_y, resolved_mapping = _apply_target_mapping(df[target_column], target_mapping)
        work_df = df.loc[mapped_y.notna()].copy()
        work_y = mapped_y.loc[mapped_y.notna()]

        if len(work_df) < 25:
            raise ValueError(f"Insufficient valid rows ({len(work_df)}) after target mapping; need at least 25.")

        # Filter out rare classes with < 2 samples that break stratification
        vc = work_y.value_counts()
        keep_classes = vc[vc >= 2].index
        if len(keep_classes) < 2:
            raise ValueError("Target must contain at least 2 distinct classes with >= 2 samples each.")
        mask_cls = work_y.isin(keep_classes)
        work_df = work_df.loc[mask_cls].reset_index(drop=True)
        work_y = work_y.loc[mask_cls].reset_index(drop=True)

        le = LabelEncoder()
        y_encoded = le.fit_transform(work_y.astype(str))
        class_names = [str(c) for c in le.classes_]

        # Categorize selected features into numerical, categorical, datetime, text
        num_cols, cat_cols, dt_cols, text_cols = [], [], [], []
        feature_schemas: List[Dict[str, Any]] = []
        for col in valid_features:
            prof = col_profiles.get(col, {})
            dtype_kind = prof.get("inferred_dtype", "categorical")
            if dtype_kind == "numerical":
                num_cols.append(col)
                s_num = pd.to_numeric(work_df[col], errors="coerce").dropna()
                feature_schemas.append({
                    "name": col,
                    "type": "numerical",
                    "min": float(s_num.min()) if len(s_num) else None,
                    "max": float(s_num.max()) if len(s_num) else None,
                    "default": round(float(s_num.median()), 3) if len(s_num) else 0.0,
                })
            elif dtype_kind == "datetime":
                dt_cols.append(col)
                sample_dt = work_df[col].dropna().astype(str).head(1)
                feature_schemas.append({
                    "name": col,
                    "type": "datetime",
                    "default": sample_dt.iloc[0] if len(sample_dt) else "",
                })
            elif dtype_kind == "text":
                if config.get("allow_text_features"):
                    text_cols.append(col)
                    feature_schemas.append({"name": col, "type": "text", "default": ""})
            elif dtype_kind not in ("constant", "identifier"):
                cat_cols.append(col)
                opts = work_df[col].dropna().astype(str).value_counts().head(50).index.tolist()
                feature_schemas.append({
                    "name": col,
                    "type": "categorical",
                    "options": opts,
                    "default": opts[0] if opts else "",
                })

        active_features = num_cols + cat_cols + dt_cols + text_cols
        if not active_features:
            raise ValueError("Selected features are all constant/excluded identifiers or disallowed text.")

        X_all = work_df[active_features].copy()

        # Leakage-safe Train / Test split
        test_size = float(config.get("test_size", 0.2))
        seed = int(config.get("random_seed", 42))
        split_strategy = config.get("split_strategy", "stratified")
        split_col = config.get("split_column")
        deduplicate_split = bool(config.get("deduplicate_split", True))

        groups_series = None
        if split_strategy == "time" and split_col and split_col in work_df.columns:
            dt_sort = pd.to_datetime(work_df[split_col], errors="coerce", format="mixed")
            order = dt_sort.fillna(pd.Timestamp.min).argsort()
            X_all = X_all.iloc[order].reset_index(drop=True)
            y_encoded = y_encoded[order]
            split_idx = int(len(X_all) * (1.0 - test_size))
            split_idx = max(10, min(len(X_all) - 5, split_idx))
            train_idx = np.arange(0, split_idx)
            test_idx = np.arange(split_idx, len(X_all))
            actual_split_used = f"chronological_time ({split_col})"
        elif split_strategy == "group" and split_col and split_col in work_df.columns:
            groups_series = work_df[split_col].fillna("Missing").astype(str)
            gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
            train_idx, test_idx = next(gss.split(X_all, y_encoded, groups=groups_series))
            actual_split_used = f"group_aware ({split_col})"
        elif deduplicate_split and int(X_all.duplicated().sum()) > 0:
            # Group identical feature rows together so duplicate records cannot leak across train/test
            row_hashes = pd.util.hash_pandas_object(X_all.fillna("__NA__"), index=False).astype(str)
            if row_hashes.nunique() >= 5:
                groups_series = row_hashes
                gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
                train_idx, test_idx = next(gss.split(X_all, y_encoded, groups=groups_series))
                actual_split_used = "duplicate_grouped_split"
            else:
                train_idx, test_idx = train_test_split(
                    np.arange(len(X_all)), test_size=test_size, stratify=y_encoded, random_state=seed
                )
                actual_split_used = "stratified_split"
        else:
            train_idx, test_idx = train_test_split(
                np.arange(len(X_all)), test_size=test_size, stratify=y_encoded, random_state=seed
            )
            actual_split_used = "stratified_split"

        X_train, X_test = X_all.iloc[train_idx].copy(), X_all.iloc[test_idx].copy()
        y_train, y_test = y_encoded[train_idx], y_encoded[test_idx]

        if len(np.unique(y_train)) < 2 or len(np.unique(y_test)) < 2:
            # Safe stratified fallback if group/time split isolated a single class
            train_idx, test_idx = train_test_split(
                np.arange(len(X_all)), test_size=test_size, stratify=y_encoded, random_state=seed
            )
            X_train, X_test = X_all.iloc[train_idx].copy(), X_all.iloc[test_idx].copy()
            y_train, y_test = y_encoded[train_idx], y_encoded[test_idx]
            actual_split_used = "stratified_fallback"

        run.progress_pct = 30
        db.commit()

        # Build pipeline (preprocessing strictly fitted on X_train!)
        preprocessor = _build_preprocessor(num_cols, cat_cols, dt_cols, text_cols)
        est, param_grid, uses_sw = _build_estimator_and_grid(
            algorithm=algorithm,
            class_balance=config.get("class_balance", "balanced"),
            random_seed=seed,
            n_train_rows=len(X_train),
            n_classes=len(class_names),
        )
        pipeline = Pipeline([("prep", preprocessor), ("clf", est)])

        # Cross-validation strictly inside X_train
        cv_folds = int(config.get("cv_folds", 5))
        min_train_class = int(pd.Series(y_train).value_counts().min())
        eff_folds = max(2, min(cv_folds, min_train_class))
        if split_strategy == "time":
            cv_splitter = TimeSeriesSplit(n_splits=eff_folds)
            cv_groups = None
        elif groups_series is not None and len(np.unique(groups_series.iloc[train_idx])) >= eff_folds:
            try:
                cv_splitter = StratifiedGroupKFold(n_splits=eff_folds)
            except Exception:
                cv_splitter = GroupKFold(n_splits=eff_folds)
            cv_groups = groups_series.iloc[train_idx]
        else:
            cv_splitter = StratifiedKFold(n_splits=eff_folds, shuffle=True, random_state=seed)
            cv_groups = None

        fold_f1s: List[float] = []
        fold_accs: List[float] = []
        for f_tr, f_val in cv_splitter.split(X_train, y_train, groups=cv_groups):
            if len(np.unique(y_train[f_tr])) < 2:
                continue
            fold_prep = _build_preprocessor(num_cols, cat_cols, dt_cols, text_cols)
            fold_est, _, fold_sw = _build_estimator_and_grid(
                algorithm, config.get("class_balance", "balanced"), seed, len(f_tr), len(class_names)
            )
            fold_pipe = Pipeline([("prep", fold_prep), ("clf", fold_est)])
            fit_kw = {}
            if fold_sw:
                fit_kw["clf__sample_weight"] = compute_sample_weight("balanced", y_train[f_tr])
            fold_pipe.fit(X_train.iloc[f_tr], y_train[f_tr], **fit_kw)
            f_pred = fold_pipe.predict(X_train.iloc[f_val])
            fold_f1s.append(float(f1_score(y_train[f_val], f_pred, average="macro", zero_division=0)))
            fold_accs.append(float(accuracy_score(y_train[f_val], f_pred)))

        run.progress_pct = 60
        db.commit()

        # Optional Hyperparameter Tuning on training split only
        tuned_params: Dict[str, Any] = {}
        if config.get("hyperparameter_tuning") and param_grid:
            search_cv = RandomizedSearchCV(
                pipeline,
                param_distributions=param_grid,
                n_iter=min(6, int(np.prod([len(v) for v in param_grid.values()]))),
                scoring="f1_macro",
                cv=min(3, eff_folds),
                random_state=seed,
                n_jobs=1,
            )
            fit_kw = {}
            if uses_sw:
                fit_kw["clf__sample_weight"] = compute_sample_weight("balanced", y_train)
            search_cv.fit(X_train, y_train, **fit_kw)
            pipeline = search_cv.best_estimator_
            tuned_params = {k.replace("clf__", ""): v for k, v in search_cv.best_params_.items()}
        else:
            fit_kw = {}
            if uses_sw:
                fit_kw["clf__sample_weight"] = compute_sample_weight("balanced", y_train)
            pipeline.fit(X_train, y_train, **fit_kw)

        run.progress_pct = 80
        db.commit()

        # Evaluate strictly on held-out test set
        y_pred = pipeline.predict(X_test)
        y_prob = pipeline.predict_proba(X_test) if hasattr(pipeline, "predict_proba") else None

        acc = float(accuracy_score(y_test, y_pred))
        prec_macro = float(precision_score(y_test, y_pred, average="macro", zero_division=0))
        rec_macro = float(recall_score(y_test, y_pred, average="macro", zero_division=0))
        f1_macro = float(f1_score(y_test, y_pred, average="macro", zero_division=0))
        prec_weighted = float(precision_score(y_test, y_pred, average="weighted", zero_division=0))
        rec_weighted = float(recall_score(y_test, y_pred, average="weighted", zero_division=0))
        f1_weighted = float(f1_score(y_test, y_pred, average="weighted", zero_division=0))

        roc_auc = None
        if y_prob is not None and len(np.unique(y_test)) >= 2:
            try:
                if len(class_names) == 2:
                    roc_auc = float(roc_auc_score(y_test, y_prob[:, 1]))
                elif y_prob.shape[1] == len(class_names) and len(np.unique(y_test)) == len(class_names):
                    roc_auc = float(roc_auc_score(y_test, y_prob, multi_class="ovr", average="weighted"))
            except Exception:
                roc_auc = None

        cm = confusion_matrix(y_test, y_pred, labels=list(range(len(class_names))))
        report_dict = classification_report(
            y_test, y_pred, labels=list(range(len(class_names))), target_names=class_names, output_dict=True, zero_division=0
        )

        # Feature baselines from X_train ONLY for Prediction Studio missing defaults & local explanations
        feature_baselines: Dict[str, Any] = {}
        for col in active_features:
            s = X_train[col].dropna()
            if len(s) == 0:
                feature_baselines[col] = np.nan
            elif col in num_cols:
                feature_baselines[col] = float(s.median())
            else:
                feature_baselines[col] = str(s.mode().iloc[0])

        explainability = _compute_explainability(
            pipeline=pipeline,
            X_train=X_train,
            X_test=X_test,
            y_test=y_test,
            raw_features=active_features,
            class_names=class_names,
            random_seed=seed,
        )

        # Save model bundle safely
        artifact_path = safe_resolve_path(settings.models_dir, f"{run.id}.joblib")
        bundle = {
            "model_id": run.id,
            "dataset_id": dataset_id,
            "algorithm": algorithm,
            "display_name": ALGORITHM_LABELS.get(algorithm, algorithm),
            "target_column": target_column,
            "target_mapping": resolved_mapping,
            "class_names": class_names,
            "feature_columns": active_features,
            "feature_schemas": feature_schemas,
            "feature_baselines": feature_baselines,
            "pipeline": pipeline,
        }
        joblib.dump(bundle, artifact_path)

        duration = round(time.perf_counter() - start_time, 3)
        metrics_payload = clean_json({
            "evaluated_on": "held_out_test_set",
            "train_rows": int(len(X_train)),
            "test_rows": int(len(X_test)),
            "split_strategy_used": actual_split_used,
            "accuracy": round(acc, 4),
            "precision_macro": round(prec_macro, 4),
            "recall_macro": round(rec_macro, 4),
            "f1_macro": round(f1_macro, 4),
            "precision_weighted": round(prec_weighted, 4),
            "recall_weighted": round(rec_weighted, 4),
            "f1_weighted": round(f1_weighted, 4),
            "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
            "class_names": class_names,
            "confusion_matrix": cm.tolist(),
            "classification_report": report_dict,
            "cv": {
                "folds": len(fold_f1s),
                "mean_f1_macro": round(float(np.mean(fold_f1s)), 4) if fold_f1s else None,
                "std_f1_macro": round(float(np.std(fold_f1s)), 4) if fold_f1s else None,
                "mean_accuracy": round(float(np.mean(fold_accs)), 4) if fold_accs else None,
                "fold_f1_scores": [round(x, 4) for x in fold_f1s],
            },
            "tuned_params": tuned_params,
        })

        run.feature_columns_json = active_features
        run.target_mapping_json = resolved_mapping
        run.config_json = clean_json({
            **config,
            "feature_schemas": feature_schemas,
            "class_names": class_names,
        })
        run.metrics_json = metrics_payload
        run.explainability_json = explainability
        run.artifact_path = str(artifact_path)
        run.duration_seconds = duration
        run.progress_pct = 100
        run.status = "completed"
        db.commit()

    except Exception as exc:
        logger.exception("Training failed for model run %s", run_id)
        run.status = "failed"
        run.progress_pct = 100
        run.error_message = str(exc)
        run.duration_seconds = round(time.perf_counter() - start_time, 3)
        db.commit()


def _auto_select_champion(db: Session, dataset_id: str) -> None:
    """Recommend and mark the best completed model using Macro F1, Weighted F1, and CV stability (never accuracy alone)."""
    completed = (
        db.query(MLModelRun)
        .filter(MLModelRun.dataset_id == dataset_id, MLModelRun.status == "completed")
        .all()
    )
    if not completed:
        return

    def _composite(m: MLModelRun) -> float:
        met = m.metrics_json or {}
        f1_m = float(met.get("f1_macro") or 0.0)
        f1_w = float(met.get("f1_weighted") or 0.0)
        cv_m = float((met.get("cv") or {}).get("mean_f1_macro") or f1_m)
        return 0.55 * f1_m + 0.30 * f1_w + 0.15 * cv_m

    best = max(completed, key=_composite)
    for m in completed:
        m.is_selected = m.id == best.id
        if m.id == best.id:
            met = m.metrics_json or {}
            cv_mean = (met.get("cv") or {}).get("mean_f1_macro")
            cv_std = (met.get("cv") or {}).get("std_f1_macro")
            m.selection_reason = (
                f"Selected for highest composite generalization score: Macro F1={met.get('f1_macro')}, "
                f"Weighted F1={met.get('f1_weighted')}, CV Macro F1={cv_mean} (±{cv_std}). "
                "Selection avoids relying on accuracy alone to safeguard imbalanced satisfaction classes."
            )
        else:
            m.selection_reason = ""
    db.commit()


def _run_batch_background(
    run_ids_and_algos: List[Tuple[str, str]],
    dataset_id: str,
    dataset_version: str,
    target_column: str,
    target_mapping: Dict[str, Any],
    feature_columns: List[str],
    config: Dict[str, Any],
) -> None:
    db = SessionLocal()
    try:
        _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, dataset_version)
        for run_id, algo in run_ids_and_algos:
            _execute_single_algorithm(
                df=df,
                col_profiles=col_profiles,
                role_map=role_map,
                run_id=run_id,
                dataset_id=dataset_id,
                dataset_version=dataset_version,
                algorithm=algo,
                target_column=target_column,
                target_mapping=target_mapping,
                feature_columns=feature_columns,
                config=config,
                db=db,
            )
        _auto_select_champion(db, dataset_id)
    finally:
        db.close()


def start_model_training(
    db: Session,
    dataset_id: str,
    dataset_version: str,
    target_column: str,
    target_confirmed: bool,
    target_mapping: Dict[str, Any],
    feature_columns: List[str],
    algorithms: List[str],
    config: Dict[str, Any],
    async_mode: bool = False,
) -> List[MLModelRun]:
    """Validate configuration, persist queued MLModelRun entries, and execute synchronously or in background."""
    if not target_confirmed:
        raise ValueError("Please explicitly confirm the target variable and class mapping before training.")

    _, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, dataset_version)
    if target_column not in df.columns:
        raise ValueError(f"Target column '{target_column}' does not exist.")

    # Leakage enforcement if requested
    leak_report = scan_feature_leakage(db, dataset_id, target_column, dataset_version)
    leak_by_col = {f["column_name"]: f for f in leak_report["features"]}
    filtered_features = list(feature_columns)
    if config.get("exclude_leakage_columns", True):
        filtered_features = [
            c for c in filtered_features
            if c in leak_by_col and leak_by_col[c]["severity"] not in ("excluded_auto", "leakage_risk")
        ]
    if not config.get("allow_text_features", False):
        filtered_features = [
            c for c in filtered_features
            if col_profiles.get(c, {}).get("inferred_dtype") != "text"
        ]
    if not filtered_features:
        raise ValueError("No valid features remain after applying leakage safeguards.")

    runs: List[MLModelRun] = []
    run_pairs: List[Tuple[str, str]] = []
    for algo in algorithms:
        run = MLModelRun(
            id=str(uuid.uuid4()),
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            algorithm=algo,
            display_name=ALGORITHM_LABELS.get(algo, algo),
            status="queued",
            progress_pct=0,
            target_column=target_column,
            target_mapping_json=target_mapping,
            feature_columns_json=filtered_features,
            config_json=config,
            leakage_report_json=leak_report,
        )
        db.add(run)
        runs.append(run)
        run_pairs.append((run.id, algo))
    db.commit()

    if async_mode:
        _EXECUTOR.submit(
            _run_batch_background,
            run_pairs,
            dataset_id,
            dataset_version,
            target_column,
            target_mapping,
            filtered_features,
            config,
        )
    else:
        for run_id, algo in run_pairs:
            _execute_single_algorithm(
                df=df,
                col_profiles=col_profiles,
                role_map=role_map,
                run_id=run_id,
                dataset_id=dataset_id,
                dataset_version=dataset_version,
                algorithm=algo,
                target_column=target_column,
                target_mapping=target_mapping,
                feature_columns=filtered_features,
                config=config,
                db=db,
            )
        _auto_select_champion(db, dataset_id)
        for run in runs:
            db.refresh(run)

    return runs


def serialize_model_run(run: MLModelRun) -> Dict[str, Any]:
    return clean_json({
        "id": run.id,
        "dataset_id": run.dataset_id,
        "dataset_version": run.dataset_version,
        "algorithm": run.algorithm,
        "display_name": run.display_name,
        "status": run.status,
        "progress_pct": run.progress_pct,
        "target_column": run.target_column,
        "target_mapping": run.target_mapping_json,
        "feature_columns": run.feature_columns_json,
        "config": run.config_json,
        "leakage_report": run.leakage_report_json,
        "metrics": run.metrics_json,
        "explainability": run.explainability_json,
        "duration_seconds": run.duration_seconds,
        "is_selected": run.is_selected,
        "selection_reason": run.selection_reason,
        "error_message": run.error_message,
        "created_at": run.created_at.isoformat(),
    })
