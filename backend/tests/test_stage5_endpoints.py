"""Tests for additive Stage 5 backend endpoints (call search, trends, policies)."""

from fastapi.testclient import TestClient


def test_call_id_search_filter(api_client: TestClient) -> None:
    """Verify GET /api/v1/calls?search=... matches call_id substrings."""
    for cid in ("alpha-loan-101", "alpha-loan-102", "beta-card-201"):
        resp = api_client.post(
            "/api/v1/calls/audit",
            json={
                "call_id": cid,
                "customer_id": "cust-s",
                "agent_id": "agent-s",
                "duration": 30.0,
                "transcript": [{"speaker": "agent", "text": "Hello, how can I help?"}],
            },
        )
        assert resp.status_code == 201

    search_resp = api_client.get("/api/v1/calls", params={"search": "loan"})
    assert search_resp.status_code == 200
    data = search_resp.json()
    assert data["total"] == 2
    assert {item["call_id"] for item in data["items"]} == {
        "alpha-loan-101",
        "alpha-loan-102",
    }


def test_analytics_trends_endpoint(api_client: TestClient) -> None:
    """Verify GET /api/v1/analytics/trends returns real daily SQL aggregations."""
    empty = api_client.get("/api/v1/analytics/trends")
    assert empty.status_code == 200
    assert empty.json() == {"total_violations": 0, "daily_trends": []}

    api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "trend-safe",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 40.0,
            "transcript": [{"speaker": "agent", "text": "Approval depends on verification."}],
        },
    )
    api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "trend-unsafe",
            "customer_id": "c2",
            "agent_id": "a1",
            "duration": 40.0,
            "transcript": [{"speaker": "agent", "text": "Yes, your loan is guaranteed."}],
        },
    )

    trends = api_client.get("/api/v1/analytics/trends", params={"days": 7})
    assert trends.status_code == 200
    body = trends.json()
    assert body["total_violations"] == 1
    assert len(body["daily_trends"]) == 1
    point = body["daily_trends"][0]
    assert point["total_calls"] == 2
    assert point["safe_calls"] == 1
    assert point["unsafe_calls"] == 1
    assert point["average_risk_score"] == 40.0


def test_policies_read_only_endpoint(api_client: TestClient) -> None:
    """Verify GET /api/v1/policies returns configured PolicyRegistry policies."""
    resp = api_client.get("/api/v1/policies")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == len(data["policies"])
    assert data["total"] >= 10
    ids = {p["policy_id"] for p in data["policies"]}
    assert {"FIN001", "PII001", "PRIV001", "HARM001"}.issubset(ids)
