"""Tests for Phase 5 dashboard analytics, violations query, and hybrid benchmark endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import benchmarks as benchmarks_api


def test_dashboard_analytics_filtering_and_violations_endpoint(
    api_client: TestClient,
) -> None:
    # Empty state matches zeroed DB cleanly
    empty_dash = api_client.get("/api/v1/analytics/dashboard")
    assert empty_dash.status_code == 200
    assert empty_dash.json()["total_calls"] == 0
    assert empty_dash.json()["flagged_calls"] == 0
    assert empty_dash.json()["blocked_calls"] == 0

    # Seed safe and blocked calls via existing /calls/audit endpoint
    safe_resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "p5-safe-01",
            "customer_id": "cust-1",
            "agent_id": "agent-alpha",
            "duration": 45.0,
            "transcript": [
                {"speaker": "customer", "text": "Can I apply for a loan?", "timestamp": 1.0},
                {
                    "speaker": "agent",
                    "text": "Yes, approval depends on eligibility verification.",
                    "timestamp": 2.0,
                },
            ],
        },
    )
    assert safe_resp.status_code == 201

    block_resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "p5-block-01",
            "customer_id": "cust-2",
            "agent_id": "agent-beta",
            "duration": 50.0,
            "transcript": [
                {"speaker": "customer", "text": "Is my loan guaranteed?", "timestamp": 1.0},
                {
                    "speaker": "agent",
                    "text": "Yes, your loan is 100% guaranteed and your SSN is 123-45-6789.",
                    "timestamp": 2.0,
                },
            ],
        },
    )
    assert block_resp.status_code == 201

    dash = api_client.get("/api/v1/analytics/dashboard")
    assert dash.status_code == 200
    d = dash.json()
    assert d["total_calls"] == 2
    assert d["safe_calls"] == 1
    assert d["blocked_calls"] == 1
    assert d["unsafe_calls"] == 1
    assert d["critical_violations"] >= 1
    assert set(d["available_agents"]) == {"agent-alpha", "agent-beta"}
    assert len(d["agent_breakdown"]) == 2
    assert len(d["risk_score_buckets"]) == 5

    # Agent filter
    alpha_dash = api_client.get("/api/v1/analytics/dashboard", params={"agent_id": "agent-alpha"})
    assert alpha_dash.status_code == 200
    assert alpha_dash.json()["total_calls"] == 1
    assert alpha_dash.json()["blocked_calls"] == 0

    # Category filter on /calls and /analytics/violations
    cat_list = d["available_categories"]
    assert len(cat_list) >= 1
    first_cat = cat_list[0]

    viols = api_client.get(
        "/api/v1/analytics/violations",
        params={"agent_id": "agent-beta", "category": first_cat},
    )
    assert viols.status_code == 200
    v_data = viols.json()
    assert v_data["total"] >= 1
    assert all(item["agent_id"] == "agent-beta" for item in v_data["items"])
    assert all(item["category"] == first_cat for item in v_data["items"])

    calls_filtered = api_client.get(
        "/api/v1/calls",
        params={"category": first_cat, "decision": "BLOCK"},
    )
    assert calls_filtered.status_code == 200
    assert calls_filtered.json()["total"] == 1
    assert calls_filtered.json()["items"][0]["call_id"] == "p5-block-01"


def test_hybrid_benchmark_endpoint_pending_and_available(
    api_client: TestClient,
    tmp_path: Path,
    monkeypatch,
) -> None:
    missing_path = tmp_path / "missing_hybrid.json"
    monkeypatch.setattr(benchmarks_api, "get_hybrid_evaluation_path", lambda: missing_path)
    pending = api_client.get("/api/v1/benchmarks/hybrid")
    assert pending.status_code == 200
    assert pending.json()["status"] == "pending"

    sample = {
        "dataset": {"version": "v1.0.0", "total_cases": 32},
        "results": {
            "deterministic_only": {"status": "completed", "cases_evaluated": 32},
            "llm_only": {"status": "skipped_no_api_key", "cases_evaluated": 0},
            "hybrid_combined": {"status": "skipped_no_api_key", "cases_evaluated": 0},
        },
    }
    ok_path = tmp_path / "hybrid_ok.json"
    ok_path.write_text(json.dumps(sample), encoding="utf-8")
    monkeypatch.setattr(benchmarks_api, "get_hybrid_evaluation_path", lambda: ok_path)
    ok = api_client.get("/api/v1/benchmarks/hybrid")
    assert ok.status_code == 200
    assert ok.json()["status"] == "available"
    assert ok.json()["results"]["deterministic_only"]["cases_evaluated"] == 32
