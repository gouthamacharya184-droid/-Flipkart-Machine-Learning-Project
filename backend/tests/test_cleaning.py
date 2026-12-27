"""Tests for non-destructive data cleaning, undo/reset, and CSV formula injection sanitization."""

from __future__ import annotations

import pandas as pd

from app.utils.security import sanitize_csv_cell
from tests.conftest import build_realistic_support_csv


def test_non_destructive_cleaning_preview_apply_undo_reset(test_client):
    up = test_client.post(
        "/api/datasets/upload",
        files={"file": ("clean_test.csv", build_realistic_support_csv(100), "text/csv")},
    )
    assert up.status_code == 200
    ds_id = up.json()["dataset"]["id"]
    orig_rows = up.json()["dataset"]["row_count"]
    assert orig_rows == 104

    # Preview deduplication
    prev = test_client.post(
        f"/api/datasets/{ds_id}/clean/preview",
        json={"operation": "drop_duplicates", "params": {"keep": "first"}},
    )
    assert prev.status_code == 200
    assert prev.json()["preview"]["rows_after"] == 100

    # Apply deduplication
    app1 = test_client.post(
        f"/api/datasets/{ds_id}/clean",
        json={"operation": "drop_duplicates", "params": {"keep": "first"}},
    )
    assert app1.status_code == 200
    hist1 = app1.json()
    assert hist1["original"]["row_count"] == 104  # original untouched!
    assert hist1["cleaned"]["row_count"] == 100
    assert len(hist1["steps"]) == 1

    # Apply imputation
    app2 = test_client.post(
        f"/api/datasets/{ds_id}/clean",
        json={"operation": "impute_missing", "params": {"columns": ["Item_price"], "strategy": "median"}},
    )
    assert app2.status_code == 200
    assert len(app2.json()["steps"]) == 2
    assert app2.json()["steps"][1]["leakage_safe_for_ml"] is False

    # Undo step 2
    undo = test_client.post(f"/api/datasets/{ds_id}/clean/undo")
    assert undo.status_code == 200
    assert len(undo.json()["steps"]) == 1

    # Reset all
    rst = test_client.post(f"/api/datasets/{ds_id}/clean/reset")
    assert rst.status_code == 200
    assert len(rst.json()["steps"]) == 0
    assert rst.json()["cleaned"]["exists"] is False


def test_formula_injection_protection():
    assert sanitize_csv_cell("=CMD('calc')") == "'=CMD('calc')"
    assert sanitize_csv_cell("+SUM(A1:A2)") == "'+SUM(A1:A2)"
    assert sanitize_csv_cell("@malicious") == "'@malicious"
    assert sanitize_csv_cell("-cmd") == "'-cmd"
    # Genuine negative numbers must remain unescaped numeric strings/values
    assert sanitize_csv_cell("-42.5") == "-42.5"
    assert sanitize_csv_cell(-42.5) == -42.5
