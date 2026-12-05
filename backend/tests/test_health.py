"""Tests for health-check endpoints."""

from fastapi.testclient import TestClient

from app.main import create_app

client = TestClient(create_app())


def test_root_health_check() -> None:
    """Verify /health returns 200 and expected service metadata."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "VoiceGuard AI"
    assert data["database"] == "connected"
    assert "timestamp" in data


def test_v1_health_check() -> None:
    """Verify /api/v1/health mirrors health status."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"


def test_v1_health_cors_headers() -> None:
    """Verify CORS allows the Vite frontend development origin."""
    origin = "http://localhost:5173"
    response = client.get("/api/v1/health", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == origin

