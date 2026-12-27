"""Tests for authoritative active dataset resolution and stale UUID recovery."""

from __future__ import annotations

from app.services import gdrive_service


def test_active_dataset_clears_stale_in_memory_uuid_and_returns_valid_record(test_client):
    client = test_client
    csv_bytes = (
        "Unique id,channel_name,category,CSAT Score\n"
        "u1,Inbound,Order Related,5\n"
        "u2,Outcall,Returns,3\n"
        "u3,Email,Order Related,4\n"
    ).encode("utf-8")
    up = client.post("/api/datasets/upload", files={"file": ("sample.csv", csv_bytes, "text/csv")})
    assert up.status_code == 200
    real_id = up.json()["dataset"]["id"]

    # Simulate stale in-memory UUID left over from a deleted dataset record
    gdrive_service._set_state(
        status="ready",
        stage="dashboard_ready",
        dataset_id="a7ac1d4c-e0de-4d35-91a7-f3666673f93c",
    )

    active_resp = client.get("/api/datasets/active")
    assert active_resp.status_code == 200
    data = active_resp.json()
    assert data["active_dataset_id"] == real_id
    assert data["dataset"]["id"] == real_id

    status_resp = client.get("/api/datasets/default/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["dataset_id"] == real_id
    assert status_resp.json()["dataset_id"] != "a7ac1d4c-e0de-4d35-91a7-f3666673f93c"

    # Overview with real active ID succeeds and returns actual data
    ov = client.post(f"/api/datasets/{real_id}/overview", json={"dataset_version": "original"})
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_interactions"] == 3

    # Overview with stale UUID returns structured 404
    stale_ov = client.post(
        "/api/datasets/a7ac1d4c-e0de-4d35-91a7-f3666673f93c/overview",
        json={"dataset_version": "original"},
    )
    assert stale_ov.status_code == 404
    stale_body = stale_ov.json()
    assert "a7ac1d4c-e0de-4d35-91a7-f3666673f93c" in stale_body["detail"]
    assert stale_body["code"] == "DATASET_NOT_FOUND"
    assert stale_body["active_dataset_id"] == real_id

    # Concurrent/repeated active lookups remain consistent and do not duplicate records
    ids = [client.get("/api/datasets/active").json()["active_dataset_id"] for _ in range(5)]
    assert all(i == real_id for i in ids)
    assert len(client.get("/api/datasets").json()["datasets"]) == 1
