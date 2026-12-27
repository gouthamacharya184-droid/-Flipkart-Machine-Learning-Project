"""Tests for ML Laboratory: leakage detection, target confirmation, multiclass training, evaluation, and predictions."""

from __future__ import annotations

import io
import pandas as pd

from tests.conftest import build_realistic_support_csv


def test_ml_leakage_training_evaluation_and_prediction(test_client):
    up = test_client.post(
        "/api/datasets/upload",
        files={"file": ("ml_test.csv", build_realistic_support_csv(220, include_leakage_col=True), "text/csv")},
    )
    assert up.status_code == 200
    ds_id = up.json()["dataset"]["id"]

    # 1. Inspect target
    insp = test_client.get(
        f"/api/models/inspect-target?dataset_id={ds_id}&target_column=CSAT Score&dataset_version=original"
    )
    assert insp.status_code == 200
    assert len(insp.json()["suggested_bins"]) >= 2

    # 2. Leakage scan detects IDs, Survey_response_Date, Customer Remarks, and secret_csat_copy
    leak = test_client.get(
        f"/api/models/leakage-scan?dataset_id={ds_id}&target_column=CSAT Score&dataset_version=original"
    )
    assert leak.status_code == 200
    leak_body = leak.json()
    by_name = {f["column_name"]: f for f in leak_body["features"]}
    assert by_name["Unique id"]["severity"] == "excluded_auto"
    assert by_name["Survey_response_Date"]["severity"] == "leakage_risk"
    assert by_name["secret_csat_copy"]["severity"] == "leakage_risk"
    assert by_name["sneaky_proxy_metric"]["severity"] == "warning"
    assert leak_body["duplicate_rows_detected"] == 4

    # 3. Training without target confirmation must fail
    unconfirmed = test_client.post(
        "/api/models/train?async_mode=false",
        json={
            "dataset_id": ds_id,
            "target_column": "CSAT Score",
            "target_confirmed": False,
            "target_mapping": {"mode": "binned", "bins": insp.json()["suggested_bins"]},
            "feature_columns": ["Channel Name", "Category", "connected_handling_time", "Item_price"],
            "algorithms": ["logistic_regression"],
        },
    )
    assert unconfirmed.status_code == 400

    # 4. Train multiple algorithms with binned multiclass mapping
    train = test_client.post(
        "/api/models/train?async_mode=false",
        json={
            "dataset_id": ds_id,
            "target_column": "CSAT Score",
            "target_confirmed": True,
            "target_mapping": {"mode": "binned", "bins": insp.json()["suggested_bins"]},
            "feature_columns": [
                "Channel Name", "Category", "Sub-category", "Product_category",
                "Item_price", "connected_handling_time", "Tenure Bucket", "Agent Shift",
            ],
            "algorithms": ["logistic_regression", "random_forest", "decision_tree"],
            "test_size": 0.25,
            "cv_folds": 3,
            "class_balance": "balanced",
            "deduplicate_split": True,
        },
    )
    assert train.status_code == 200, train.text
    runs = train.json()["runs"]
    assert len(runs) == 3
    assert all(r["status"] == "completed" for r in runs)

    # Verify held-out evaluation and champion selection
    models_list = test_client.get(f"/api/models?dataset_id={ds_id}").json()["models"]
    selected = [m for m in models_list if m["is_selected"]]
    assert len(selected) == 1
    champ = selected[0]
    assert champ["metrics"]["evaluated_on"] == "held_out_test_set"
    assert champ["metrics"]["f1_macro"] >= 0.0
    assert len(champ["explainability"]["permutation_importance"]) > 0

    # 5. Single Prediction + missing feature imputation consistency
    pred = test_client.post(
        f"/api/models/{champ['id']}/predict",
        json={
            "features": {
                "Channel Name": "Inbound",
                "Category": "Order Related",
                "Sub-category": "Late Delivery",
                "Product_category": "Electronics",
                "Item_price": None,  # missing value handled via pipeline imputer
                "connected_handling_time": 210.0,
                "Tenure Bucket": ">90",
                "Agent Shift": "Morning",
            }
        },
    )
    assert pred.status_code == 200, pred.text
    pred_body = pred.json()
    assert pred_body["predicted_class"] in champ["metrics"]["class_names"]
    assert len(pred_body["probabilities"]) == len(champ["metrics"]["class_names"])
    assert len(pred_body["contributing_features"]) > 0

    # 6. Batch CSV prediction & safe download
    batch_df = pd.DataFrame([
        {
            "Channel Name": "Inbound", "Category": "Order Related", "Sub-category": "Late Delivery",
            "Product_category": "Electronics", "Item_price": 1200, "connected_handling_time": 200,
            "Tenure Bucket": ">90", "Agent Shift": "Morning",
        },
        {
            "Channel Name": "Email", "Category": "Refunds", "Sub-category": "Refund Pending",
            "Product_category": "Fashion", "Item_price": 500, "connected_handling_time": 490,
            "Tenure Bucket": "0-30", "Agent Shift": "Night",
        },
    ])
    batch_buf = io.StringIO()
    batch_df.to_csv(batch_buf, index=False)
    batch_resp = test_client.post(
        f"/api/models/{champ['id']}/predict-batch",
        files={"file": ("batch.csv", batch_buf.getvalue().encode("utf-8"), "text/csv")},
    )
    assert batch_resp.status_code == 200, batch_resp.text
    dl_name = batch_resp.json()["download_filename"]
    dl_resp = test_client.get(f"/api/models/batch-download/{dl_name}")
    assert dl_resp.status_code == 200
    assert "predicted_csat_class" in dl_resp.text
