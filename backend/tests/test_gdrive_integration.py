"""Google Drive integration tests: error handling, caching/fallback, and live real-source verification."""

from __future__ import annotations

import io
from contextlib import contextmanager

import httpx
import pandas as pd
import pytest

from app import config, database
from app.services import gdrive_service


class _FakeStreamResponse:
    def __init__(self, status_code: int, chunks: list[bytes], headers: dict[str, str] | None = None):
        self.status_code = status_code
        self._chunks = chunks
        self.headers = headers or {}
        self.request = httpx.Request("GET", "https://drive.google.com/uc?export=download&id=test")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=self.request, response=self)

    def iter_bytes(self, chunk_size: int = 65536):
        for c in self._chunks:
            yield c

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_gdrive_rejects_html_403_404_empty_and_oversize(test_client, monkeypatch):
    # 1. Permission denied (403)
    def fake_403(self, method, url, **kw):
        return _FakeStreamResponse(403, [b"Permission denied"], {"content-type": "text/html"})

    monkeypatch.setattr(httpx.Client, "stream", fake_403)
    with pytest.raises(gdrive_service.GoogleDriveDownloadError, match="permission denied"):
        gdrive_service.download_google_drive_csv_to_temp("bad_id", 15, 50, 1)

    # 2. Not found (404)
    def fake_404(self, method, url, **kw):
        return _FakeStreamResponse(404, [b"Not found"], {"content-type": "text/html"})

    monkeypatch.setattr(httpx.Client, "stream", fake_404)
    with pytest.raises(gdrive_service.GoogleDriveDownloadError, match="not found"):
        gdrive_service.download_google_drive_csv_to_temp("missing_id", 15, 50, 1)

    # 3. Preview HTML instead of CSV
    def fake_html(self, method, url, **kw):
        return _FakeStreamResponse(
            200,
            [b"<!DOCTYPE html><html><head><title>Google Drive</title></head><body>Sign in</body></html>"],
            {"content-type": "text/html"},
        )

    monkeypatch.setattr(httpx.Client, "stream", fake_html)
    with pytest.raises(gdrive_service.GoogleDriveDownloadError, match="permission denied|sign-in|HTML"):
        gdrive_service.download_google_drive_csv_to_temp("html_id", 15, 50, 1)

    # 4. Empty file (0 bytes)
    def fake_empty(self, method, url, **kw):
        return _FakeStreamResponse(200, [], {"content-type": "text/csv"})

    monkeypatch.setattr(httpx.Client, "stream", fake_empty)
    with pytest.raises(gdrive_service.GoogleDriveDownloadError, match="empty"):
        gdrive_service.download_google_drive_csv_to_temp("empty_id", 15, 50, 1)

    # 5. Exceeds max size limit during streaming (max_size_mb=1 MB)
    def fake_huge(self, method, url, **kw):
        return _FakeStreamResponse(200, [b"a,b\n"] + [b"1,2\n" * 100000] * 4, {"content-type": "text/csv"})

    monkeypatch.setattr(httpx.Client, "stream", fake_huge)
    with pytest.raises(gdrive_service.GoogleDriveDownloadError, match="exceeds max allowed size"):
        gdrive_service.download_google_drive_csv_to_temp("huge_id", 15, 1, 1)


def test_real_google_drive_download_cache_fallback_and_restore(test_client, monkeypatch):
    """Test real download from the configured Google Drive ID, independent Pandas accuracy, caching, and offline fallback."""
    # Reset boot flag so this test exercises the real Google Drive fetch from scratch
    gdrive_service._CHECKED_THIS_BOOT = False

    # 1. Real Google Drive sync via /api/datasets/default/refresh?sync=true
    res = test_client.post("/api/datasets/default/refresh?sync=true")
    assert res.status_code == 200, res.text
    snap = res.json()
    assert snap["status"] == "ready", f"Expected ready, got: {snap}"
    assert snap["stage"] == "dashboard_ready"
    assert snap["dataset_id"] is not None
    assert snap["cache_status"] == "fresh"
    assert snap["checksum_sha256"] and len(snap["checksum_sha256"]) == 64

    ds_id = snap["dataset_id"]

    # 2. Verify exact 20-column schema and profile
    prof_resp = test_client.get(f"/api/datasets/{ds_id}/profile")
    assert prof_resp.status_code == 200
    prof = prof_resp.json()
    col_names = [c["name"] for c in prof["profile"]["columns"]]
    expected_20 = [
        "Unique id", "channel_name", "category", "Sub-category", "Customer Remarks",
        "Order_id", "order_date_time", "Issue_reported at", "issue_responded",
        "Survey_response_Date", "Customer_City", "Product_category", "Item_price",
        "connected_handling_time", "Agent_name", "Supervisor", "Manager",
        "Tenure Bucket", "Agent Shift", "CSAT Score",
    ]
    assert col_names == expected_20
    roles = {m["column_name"]: m["semantic_role"] for m in prof["mappings"]}
    assert roles["Unique id"] == "interaction_id"
    assert roles["Order_id"] == "order_id"
    assert roles["CSAT Score"] == "target_csat"

    # 3. Verify Overview KPIs match independent Pandas calculations on the downloaded CSV
    dl_csv = test_client.get(f"/api/datasets/{ds_id}/download?version=original")
    assert dl_csv.status_code == 200
    df_real = pd.read_csv(io.BytesIO(dl_csv.content), low_memory=False)
    ov_resp = test_client.post(f"/api/datasets/{ds_id}/overview", json={"dataset_version": "original", "filters": {}})
    assert ov_resp.status_code == 200
    ov = ov_resp.json()
    assert ov["kpis"]["total_interactions"] == len(df_real)
    assert ov["kpis"]["unique_orders"] == int(df_real["Order_id"].dropna().nunique())
    assert abs(ov["kpis"]["csat"]["avg_csat"] - float(df_real["CSAT Score"].mean())) < 0.01
    assert len(ov["charts"]["csat_distribution"]) == int(df_real["CSAT Score"].nunique())
    assert len(ov["charts"]["interactions_by_channel"]) == int(df_real["channel_name"].nunique())
    assert len(ov["charts"]["agent_performance"]) > 0

    # 4. Verify EDA and CSAT Intelligence populate automatically for the default dataset
    eda_resp = test_client.post(f"/api/datasets/{ds_id}/eda", json={"dataset_version": "original", "filters": {}})
    assert eda_resp.status_code == 200
    assert eda_resp.json()["row_count"] == len(df_real)
    assert len(eda_resp.json()["quality"]["missing_columns"]) > 0

    intel_resp = test_client.post(f"/api/datasets/{ds_id}/analytics", json={"dataset_version": "original", "filters": {}})
    assert intel_resp.status_code == 200
    assert len(intel_resp.json()["channels"]) == int(df_real["channel_name"].nunique())

    # 5. Verify subsequent status / refresh with same checksum reuses cache & preserves dataset ID
    status2 = test_client.get("/api/datasets/default/status").json()
    assert status2["dataset_id"] == ds_id
    assert status2["status"] == "ready"

    # 6. Verify offline cache fallback when Google Drive fails afterwards
    def fail_network(*args, **kwargs):
        raise httpx.ConnectError("Simulated offline network")

    monkeypatch.setattr(httpx.Client, "stream", fail_network)
    degraded = test_client.post("/api/datasets/default/refresh?sync=true").json()
    assert degraded["status"] == "degraded"
    assert degraded["stale"] is True
    assert degraded["cache_status"] == "stale_fallback"
    assert degraded["dataset_id"] == ds_id

    # 7. Verify manual upload + restore default keeps configured default source intact
    manual_csv = b"colA,colB\n1,x\n2,y\n"
    up_manual = test_client.post("/api/datasets/upload", files={"file": ("manual.csv", manual_csv, "text/csv")})
    assert up_manual.status_code == 200
    assert up_manual.json()["dataset"]["id"] != ds_id
    assert up_manual.json()["dataset"]["is_default"] is False

    # Restore default (without network, falls back cleanly to cached default dataset!)
    restored = test_client.post("/api/datasets/default/restore?sync=true").json()
    assert restored["dataset_id"] == ds_id
