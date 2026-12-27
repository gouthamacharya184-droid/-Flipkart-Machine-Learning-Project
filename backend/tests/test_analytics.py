"""Tests for Customer Satisfaction Intelligence, sample-size agent guard, NLP remarks, and offline Insights."""

from __future__ import annotations

from tests.conftest import build_realistic_support_csv


def test_csat_intelligence_agent_guard_nlp_and_insights(test_client):
    up = test_client.post(
        "/api/datasets/upload",
        files={"file": ("analytics_test.csv", build_realistic_support_csv(160), "text/csv")},
    )
    assert up.status_code == 200
    ds_id = up.json()["dataset"]["id"]

    intel_resp = test_client.post(
        f"/api/datasets/{ds_id}/analytics?min_agent_samples=15",
        json={"dataset_version": "original", "filters": {}},
    )
    assert intel_resp.status_code == 200
    intel = intel_resp.json()
    assert len(intel["channels"]) == 3
    assert len(intel["categories"]) == 5

    # Agent_LowSample has only 5 rows -> must be in low_sample, NOT reliable!
    reliable_names = {a["name"] for a in intel["agents"]["reliable"]}
    low_names = {a["name"] for a in intel["agents"]["low_sample"]}
    assert "Agent_LowSample" not in reliable_names
    assert "Agent_LowSample" in low_names
    assert all(a["interaction_count"] >= 15 for a in intel["agents"]["reliable"])

    # NLP feedback analysis
    nlp = intel["feedback_nlp"]
    assert nlp["available"] is True
    assert len(nlp["sentiment_distribution"]) == 3
    assert len(nlp["top_keywords"]) > 0

    # Offline Rule-Based Business Insights & Q&A
    ins_resp = test_client.post(
        f"/api/datasets/{ds_id}/insights?min_agent_samples=15",
        json={"dataset_version": "original", "filters": {}},
    )
    assert ins_resp.status_code == 200
    ins = ins_resp.json()
    assert ins["available"] is True
    assert ins["llm_used"] is False
    assert len(ins["summary_cards"]) >= 3

    ask_resp = test_client.post(
        f"/api/datasets/{ds_id}/insights/ask?min_agent_samples=15",
        json={"question": "Which service channel performs best?", "dataset_version": "original"},
    )
    assert ask_resp.status_code == 200
    assert "channel" in ask_resp.json()["answer"].lower()
