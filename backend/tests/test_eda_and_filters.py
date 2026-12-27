"""Tests for Exploratory Data Analysis, correlations, dynamic charts, and synchronized global filters."""

from __future__ import annotations

from tests.conftest import build_realistic_support_csv


def test_eda_stats_correlations_and_filters(test_client):
    up = test_client.post(
        "/api/datasets/upload",
        files={"file": ("eda_test.csv", build_realistic_support_csv(180), "text/csv")},
    )
    assert up.status_code == 200
    ds_id = up.json()["dataset"]["id"]

    eda_resp = test_client.get(f"/api/datasets/{ds_id}/eda")
    assert eda_resp.status_code == 200
    eda = eda_resp.json()
    assert eda["empty"] is False
    assert len(eda["numerical"]) >= 2
    assert len(eda["categorical"]) >= 3
    assert eda["correlations"]["pearson"] is not None
    assert eda["correlations"]["spearman"] is not None
    assert eda["correlations"]["categorical_cramers_v"] is not None
    assert len(eda["recommended_charts"]) > 0

    # Filtered EDA
    filt_resp = test_client.post(
        f"/api/datasets/{ds_id}/eda",
        json={
            "dataset_version": "original",
            "filters": {"Channel Name": ["Inbound"]},
            "csat_min": 3,
            "csat_max": 5,
        },
    )
    assert filt_resp.status_code == 200
    assert filt_resp.json()["row_count"] < eda["row_count"]

    # Empty filter result handled gracefully without crash
    empty_resp = test_client.post(
        f"/api/datasets/{ds_id}/eda",
        json={"dataset_version": "original", "filters": {"Channel Name": ["NonExistentChannel"]}},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["empty"] is True

    # Valid scatter chart vs invalid scatter chart rejection
    ok_chart = test_client.post(
        f"/api/datasets/{ds_id}/eda/chart",
        json={
            "dataset_version": "original",
            "chart_type": "scatter",
            "x_column": "Item_price",
            "y_column": "connected_handling_time",
        },
    )
    assert ok_chart.status_code == 200
    assert len(ok_chart.json()["data"]) > 0

    bad_chart = test_client.post(
        f"/api/datasets/{ds_id}/eda/chart",
        json={
            "dataset_version": "original",
            "chart_type": "scatter",
            "x_column": "Channel Name",
            "y_column": "Category",
        },
    )
    assert bad_chart.status_code == 400

    # Verify new EDA boxplot, time_series, csat_vs_numerical, and grouped_bar builder
    assert len(eda["boxplots"]) >= 2
    assert eda["time_series"] is not None
    assert len(eda["csat_vs_numerical"]) >= 1
    grouped = test_client.post(
        f"/api/datasets/{ds_id}/eda/chart",
        json={
            "dataset_version": "original",
            "chart_type": "grouped_bar",
            "x_column": "Channel Name",
            "group_column": "Agent Shift",
            "agg": "percentage",
        },
    )
    assert grouped.status_code == 200
    assert len(grouped.json()["groups"]) >= 2

    # Verify dayfirst DD/MM/YYYY parsing accuracy
    import pandas as pd
    from app.utils.stats_helpers import parse_datetime_series
    s = parse_datetime_series(pd.Series(["01/08/2023 11:13", "19/08/2023 14:20", "31/08/2023 23:55"]))
    assert all(dt.month == 8 for dt in s.dropna())
