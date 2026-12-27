"""Prediction Studio service: schema-driven single and batch CSV prediction with local explanations."""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import joblib
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from app.config import settings
from app.models import MLModelRun, PredictionRecord
from app.services.csv_profiler import detect_encoding_and_delimiter
from app.services.ml_service import explain_single_instance
from app.utils.security import dataframe_to_safe_csv_bytes, safe_resolve_path
from app.utils.stats_helpers import clean_json


def _load_bundle(db: Session, model_id: str) -> tuple[MLModelRun, Dict[str, Any]]:
    run = db.query(MLModelRun).filter(MLModelRun.id == model_id).first()
    if not run:
        raise KeyError(f"Model '{model_id}' not found.")
    if run.status != "completed" or not run.artifact_path:
        raise ValueError(f"Model '{model_id}' is not ready for prediction (status={run.status}).")
    artifact_file = safe_resolve_path(settings.models_dir, Path(run.artifact_path).name)
    if not artifact_file.exists():
        raise FileNotFoundError(f"Model artifact missing for '{model_id}'.")
    bundle = joblib.load(artifact_file)
    return run, bundle


def get_prediction_schema(db: Session, model_id: str) -> Dict[str, Any]:
    run, bundle = _load_bundle(db, model_id)
    return clean_json({
        "model_id": run.id,
        "dataset_id": run.dataset_id,
        "display_name": run.display_name,
        "algorithm": run.algorithm,
        "target_column": bundle["target_column"],
        "target_mapping": bundle["target_mapping"],
        "class_names": bundle["class_names"],
        "feature_schemas": bundle["feature_schemas"],
        "created_at": run.created_at.isoformat(),
    })


def predict_single_interaction(db: Session, model_id: str, features: Dict[str, Any]) -> Dict[str, Any]:
    """Validate single interaction inputs, run trained pipeline, and return prediction + local attributions."""
    run, bundle = _load_bundle(db, model_id)
    pipeline = bundle["pipeline"]
    feature_cols: List[str] = bundle["feature_columns"]
    schemas_by_name = {s["name"]: s for s in bundle["feature_schemas"]}
    class_names: List[str] = bundle["class_names"]

    row_data: Dict[str, Any] = {}
    missing_used: List[str] = []
    for col in feature_cols:
        val = features.get(col)
        schema = schemas_by_name.get(col, {})
        ftype = schema.get("type", "categorical")
        if val is None or (isinstance(val, str) and val.strip() == ""):
            row_data[col] = np.nan
            missing_used.append(col)
        elif ftype == "numerical":
            try:
                row_data[col] = float(val)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Feature '{col}' expects a numerical value, got '{val}'.") from exc
        else:
            row_data[col] = str(val)

    input_df = pd.DataFrame([row_data], columns=feature_cols)
    pred_idx = int(pipeline.predict(input_df)[0])
    predicted_class = class_names[pred_idx]

    probabilities: List[Dict[str, Any]] = []
    confidence = None
    confidence_level = "unavailable"
    if hasattr(pipeline, "predict_proba"):
        probs = pipeline.predict_proba(input_df)[0]
        probabilities = [
            {"class_label": cls_name, "probability": round(float(p), 4)}
            for cls_name, p in zip(class_names, probs)
        ]
        probabilities.sort(key=lambda x: x["probability"], reverse=True)
        top_p = float(np.max(probs))
        sorted_p = np.sort(probs)[::-1]
        margin = float(sorted_p[0] - sorted_p[1]) if len(sorted_p) > 1 else top_p
        confidence = round(top_p, 4)
        confidence_level = "high" if (top_p >= 0.70 and margin >= 0.25) else ("moderate" if top_p >= 0.50 else "low")

    contributing = explain_single_instance(bundle, input_df, pred_idx)
    ts = datetime.now(timezone.utc).isoformat()

    result = clean_json({
        "model_id": run.id,
        "model_name": run.display_name,
        "target_column": bundle["target_column"],
        "predicted_class": predicted_class,
        "confidence": confidence,
        "confidence_level": confidence_level,
        "probabilities": probabilities,
        "contributing_features": contributing,
        "missing_features_imputed": missing_used,
        "prediction_timestamp": ts,
    })

    rec = PredictionRecord(
        model_id=run.id,
        dataset_id=run.dataset_id,
        mode="single",
        input_summary_json=clean_json(features),
        output_summary_json=result,
    )
    db.add(rec)
    db.commit()
    return result


def predict_batch_csv(
    db: Session,
    model_id: str,
    raw_bytes: bytes,
    filename: str,
) -> Dict[str, Any]:
    """Run batch predictions on an uploaded CSV and persist safe downloadable CSV result."""
    run, bundle = _load_bundle(db, model_id)
    pipeline = bundle["pipeline"]
    feature_cols: List[str] = bundle["feature_columns"]
    class_names: List[str] = bundle["class_names"]

    encoding, delimiter = detect_encoding_and_delimiter(raw_bytes)
    df = pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding, sep=delimiter, low_memory=False)
    if len(df) == 0:
        raise ValueError("Uploaded batch CSV contains zero rows.")

    present_cols = [c for c in feature_cols if c in df.columns]
    missing_cols = [c for c in feature_cols if c not in df.columns]
    if not present_cols:
        raise ValueError(
            f"Uploaded CSV shares zero expected model feature columns. Expected: {', '.join(feature_cols)}"
        )

    X_batch = pd.DataFrame(index=df.index)
    for col in feature_cols:
        if col in df.columns:
            X_batch[col] = df[col]
        else:
            X_batch[col] = np.nan

    preds = pipeline.predict(X_batch)
    pred_labels = [class_names[int(i)] for i in preds]

    out_df = df.copy()
    out_df["predicted_csat_class"] = pred_labels

    confidences = None
    if hasattr(pipeline, "predict_proba"):
        probs = pipeline.predict_proba(X_batch)
        confidences = np.max(probs, axis=1)
        out_df["prediction_confidence"] = np.round(confidences, 4)
        for idx, cls_name in enumerate(class_names):
            out_df[f"prob_{cls_name}"] = np.round(probs[:, idx], 4)

    batch_id = str(uuid.uuid4())
    out_filename = f"predictions_{batch_id[:8]}.csv"
    out_path = safe_resolve_path(settings.temp_dir, out_filename)
    safe_bytes = dataframe_to_safe_csv_bytes(out_df)
    out_path.write_bytes(safe_bytes)

    class_counts = pd.Series(pred_labels).value_counts().to_dict()
    summary = clean_json({
        "batch_id": batch_id,
        "download_filename": out_filename,
        "model_id": run.id,
        "model_name": run.display_name,
        "total_rows": int(len(out_df)),
        "missing_expected_columns": missing_cols,
        "predicted_distribution": [{"class_label": str(k), "count": int(v)} for k, v in class_counts.items()],
        "mean_confidence": round(float(np.mean(confidences)), 4) if confidences is not None else None,
        "preview": out_df.head(15).fillna("").to_dict(orient="records"),
        "prediction_timestamp": datetime.now(timezone.utc).isoformat(),
    })

    rec = PredictionRecord(
        model_id=run.id,
        dataset_id=run.dataset_id,
        mode="batch",
        input_summary_json={"filename": filename, "rows": int(len(df))},
        output_summary_json=summary,
    )
    db.add(rec)
    db.commit()
    return summary
