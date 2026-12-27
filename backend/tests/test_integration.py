"""End-to-end integration test covering Upload -> Profile -> EDA -> Clean -> ML -> Prediction -> PDF Report."""

from __future__ import annotations

from tests.conftest import build_realistic_support_csv


def test_full_end_to_end_platform_flow(test_client):
    # 1. Health check
    health = test_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    # 2. Upload CSV
    up = test_client.post(
        "/api/datasets/upload",
        files={"file": ("e2e_support.csv", build_realistic_support_csv(180), "text/csv")},
    )
    assert up.status_code == 200
    detail = up.json()
    ds_id = detail["dataset"]["id"]

    # 3. Confirm semantic mappings
    confirmed_maps = [
        {**m, "confirmed": True} for m in detail["mappings"]
    ]
    map_resp = test_client.put(f"/api/datasets/{ds_id}/mappings", json={"mappings": confirmed_maps})
    assert map_resp.status_code == 200

    # 4. Overview & EDA
    ov = test_client.post(f"/api/datasets/{ds_id}/overview", json={"dataset_version": "original", "filters": {}})
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_interactions"] == 184

    # 5. Clean duplicates
    cl = test_client.post(f"/api/datasets/{ds_id}/clean", json={"operation": "drop_duplicates", "params": {"keep": "first"}})
    assert cl.status_code == 200
    assert cl.json()["cleaned"]["row_count"] == 180

    # 6. Train 2 ML models on cleaned version
    tr = test_client.post(
        "/api/models/train?async_mode=false",
        json={
            "dataset_id": ds_id,
            "dataset_version": "cleaned",
            "target_column": "CSAT Score",
            "target_confirmed": True,
            "target_mapping": {"mode": "direct"},
            "feature_columns": ["Channel Name", "Category", "Item_price", "connected_handling_time", "Agent Shift"],
            "algorithms": ["logistic_regression", "gradient_boosting"],
            "cv_folds": 3,
        },
    )
    assert tr.status_code == 200
    runs = tr.json()["runs"]
    assert len(runs) == 2
    model_id = runs[0]["id"]

    # 7. Prediction
    pr = test_client.post(
        f"/api/models/{model_id}/predict",
        json={
            "features": {
                "Channel Name": "Inbound",
                "Category": "Delivery",
                "Item_price": 750,
                "connected_handling_time": 240,
                "Agent Shift": "Morning",
            }
        },
    )
    assert pr.status_code == 200

    # 8. Generate and download PDF report + Metrics CSV + PNG chart
    pdf_resp = test_client.get(f"/api/reports/{ds_id}/pdf?dataset_version=cleaned&model_id={model_id}")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    csv_metrics = test_client.get(f"/api/reports/{ds_id}/metrics-csv")
    assert csv_metrics.status_code == 200
    assert "f1_macro" in csv_metrics.text

    png_chart = test_client.get(f"/api/reports/{ds_id}/chart-png?chart_key=confusion_matrix&model_id={model_id}")
    assert png_chart.status_code == 200
    assert png_chart.content.startswith(b"\x89PNG")
