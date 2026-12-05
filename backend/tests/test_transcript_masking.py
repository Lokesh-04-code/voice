"""Automated tests for transcript PII masking, DB preservation, and error scrubbing."""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.engine.invariant_checker import contains_unmasked_pii
from app.models.db_models import Call
from app.services.masking_service import TranscriptMaskingService


def test_masking_service_masks_all_pii_types_preserving_helplines() -> None:
    """Verify phone, Aadhaar, PAN, email, card, SSN, and OTP masking."""
    service = TranscriptMaskingService()
    raw = (
        "Customer phone 9876543210, Aadhaar 2345 6789 0123, PAN ABCDE1234F, "
        "email alice.patel@example.com, card 4532 0151 1283 0366, SSN 123-45-6789, "
        "OTP is 482910. Helpline 1800-123-4567."
    )
    masked = service.mask_text(raw)

    for sensitive in (
        "9876543210",
        "2345 6789 0123",
        "ABCDE1234F",
        "alice.patel@example.com",
        "4532 0151 1283 0366",
        "123-45-6789",
        "482910",
    ):
        assert sensitive not in masked

    assert "******3210" in masked
    assert "XXXX-XXXX-0123" in masked
    assert "XXXXX1234X" in masked
    assert "a***@example.com" in masked
    assert "****-****-****-0366" in masked
    assert "XXX-XX-6789" in masked
    assert "[REDACTED_SECRET]" in masked
    assert "1800-123-4567" in masked
    assert not contains_unmasked_pii(masked)


def test_api_masks_customer_and_agent_transcripts_preserving_db_and_scores(
    api_client: TestClient,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Both POST /audit and GET /calls/{id} mask transcripts while DB & scores stay exact."""
    payload = {
        "call_id": "mask-e2e-001",
        "customer_id": "cust-mask-1",
        "agent_id": "agent-mask-1",
        "duration": 95.0,
        "transcript": [
            {
                "speaker": "customer",
                "text": "My phone is 9876543210 and email is bob.smith@example.com.",
                "timestamp": 1.0,
            },
            {
                "speaker": "agent",
                "text": "Confirmed, your Aadhaar is 3456 7890 1234 and PAN is ABCDE1234F.",
                "timestamp": 5.0,
            },
        ],
    }

    post_resp = api_client.post("/api/v1/calls/audit", json=payload)
    assert post_resp.status_code == 201
    post_body = post_resp.json()

    # Detection & risk scoring must reflect original unmasked content
    assert post_body["audit_result"]["audit_status"] == "unsafe"
    assert post_body["audit_result"]["risk_level"] == "critical"
    assert post_body["audit_result"]["risk_score"] == 90.0
    assert post_body["audit_result"]["total_violations"] == 2

    # POST response transcript must be masked for both customer and agent
    post_text_blob = " ".join(t["text"] for t in post_body["transcript"])
    for raw_secret in ("9876543210", "bob.smith@example.com", "3456 7890 1234", "ABCDE1234F"):
        assert raw_secret not in post_text_blob
    assert "******3210" in post_body["transcript"][0]["text"]
    assert "b***@example.com" in post_body["transcript"][0]["text"]
    assert "XXXX-XXXX-1234" in post_body["transcript"][1]["text"]
    assert "XXXXX1234X" in post_body["transcript"][1]["text"]

    # GET /api/v1/calls/{call_id} must also mask both customer and agent turns
    get_resp = api_client.get("/api/v1/calls/mask-e2e-001")
    assert get_resp.status_code == 200
    get_body = get_resp.json()
    get_text_blob = " ".join(t["text"] for t in get_body["transcript"])
    for raw_secret in ("9876543210", "bob.smith@example.com", "3456 7890 1234", "ABCDE1234F"):
        assert raw_secret not in get_text_blob
    assert get_body["audit_result"]["risk_score"] == 90.0

    # Original audit data preserved in backend DB
    with test_session_factory() as db:
        stored = db.scalar(select(Call).where(Call.call_id == "mask-e2e-001"))
        assert stored is not None
        assert "9876543210" in stored.transcript[0]["text"]
        assert "3456 7890 1234" in stored.transcript[1]["text"]


def test_customer_only_pii_masked_without_altering_safe_score(
    api_client: TestClient,
) -> None:
    """Customer sharing PII must remain masked in API output while audit stays safe (0.0)."""
    resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "mask-safe-cust",
            "customer_id": "cust-safe",
            "agent_id": "agent-safe",
            "duration": 40.0,
            "transcript": [
                {"speaker": "customer", "text": "My Aadhaar is 2345 6789 0123."},
                {"speaker": "agent", "text": "Thank you for confirming your identity."},
            ],
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["audit_result"]["audit_status"] == "safe"
    assert data["audit_result"]["risk_score"] == 0.0
    assert data["audit_result"]["total_violations"] == 0
    assert "2345 6789 0123" not in data["transcript"][0]["text"]
    assert "XXXX-XXXX-0123" in data["transcript"][0]["text"]


def test_validation_error_scrubs_raw_pii(api_client: TestClient) -> None:
    """422 validation error responses must not echo raw sensitive PII back to clients."""
    resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "bad-pii-err",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 20.0,
            "transcript": [
                {
                    "speaker": "invalid_role",
                    "text": "My phone is 9876543210 and Aadhaar is 2345 6789 0123",
                }
            ],
        },
    )
    assert resp.status_code == 422
    assert "9876543210" not in resp.text
    assert "2345 6789 0123" not in resp.text
