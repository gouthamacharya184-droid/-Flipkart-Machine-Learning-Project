"""Tests for Dataset Intelligence Engine: CSV parsing, encodings, delimiters, profiling, and mapping."""

from __future__ import annotations

import io
import time

import pandas as pd

from tests.conftest import build_realistic_support_csv


def test_upload_valid_csv_and_profile(test_client):
    csv_bytes = build_realistic_support_csv(120)
    resp = test_client.post(
        "/api/datasets/upload",
        files={"file": ("support_sample.csv", csv_bytes, "text/csv")},
        data={"name": "Support Sample"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dataset"]["row_count"] == 124  # 120 + 4 duplicates
    assert body["profile"]["duplicate_row_count"] == 4
    assert body["profile"]["total_missing_cells"] > 0

    roles = {m["column_name"]: m["semantic_role"] for m in body["mappings"]}
    assert roles["Channel Name"] == "channel"
    assert roles["Category"] == "category"
    assert roles["Issue_responded"] == "issue_responded_at"
    assert roles["CSAT Score"] == "target_csat"


def test_reject_invalid_and_empty_csvs(test_client):
    # Wrong extension
    r1 = test_client.post("/api/datasets/upload", files={"file": ("bad.txt", b"a,b\n1,2\n", "text/plain")})
    assert r1.status_code == 400

    # Empty bytes
    r2 = test_client.post("/api/datasets/upload", files={"file": ("empty.csv", b"", "text/csv")})
    assert r2.status_code == 400

    # Header-only CSV
    r3 = test_client.post("/api/datasets/upload", files={"file": ("header_only.csv", b"col1,col2\n", "text/csv")})
    assert r3.status_code == 400

    # Binary bytes disguised as .csv
    r4 = test_client.post("/api/datasets/upload", files={"file": ("bin.csv", b"\x00\x01\x02\x03", "text/csv")})
    assert r4.status_code == 400


def test_semicolon_delimiter_cp1252_and_status_disambiguation(test_client):
    df = pd.DataFrame({
        "Ticket Ref": ["T1", "T2", "T3", "T4", "T5", "T6"],
        "Channel": ["Chat", "Phone", "Chat", "Email", "Phone", "Chat"],
        "Issue Responded": ["Yes", "No", "Yes", "Yes", "No", "Yes"],
        "Amount": [100.0, 120.0, 110.0, 9999.0, 105.0, 102.0],
        "ConstantCol": ["Same"] * 6,
        "Customer Email": ["alice@example.com", "bob@test.org", "c@d.in", "e@f.com", "g@h.io", "i@j.co"],
        "MysteryRating": [1, 5, 4, 2, 5, 3],
    })
    csv_text = df.to_csv(index=False, sep=";")
    raw = ("Ticket Ref" + csv_text[len("Ticket Ref"):]).encode("cp1252")

    resp = test_client.post(
        "/api/datasets/upload",
        files={"file": ("semi_cp1252.csv", raw, "text/csv")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dataset"]["delimiter"] == ";"
    roles = {m["column_name"]: m for m in body["mappings"]}
    assert roles["Issue Responded"]["semantic_role"] == "response_status"
    # Uncertain target column 'MysteryRating' must NOT be silently auto-assigned as target_csat
    assert roles["MysteryRating"]["semantic_role"] != "target_csat"
    assert "ConstantCol" in body["profile"]["constant_columns"]
    assert "Customer Email" in body["profile"]["pii_columns"]


def test_large_dataset_performance(test_client):
    csv_bytes = build_realistic_support_csv(12000)
    t0 = time.perf_counter()
    resp = test_client.post(
        "/api/datasets/upload",
        files={"file": ("large_support.csv", csv_bytes, "text/csv")},
    )
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 200, resp.text
    assert resp.json()["dataset"]["row_count"] == 12004
    assert elapsed < 25.0
