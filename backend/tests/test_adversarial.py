"""Adversarial safety and validation test suite."""

from fastapi.testclient import TestClient

from app.engine.invariant_checker import InvariantChecker
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.schemas import CallAuditRequest, TranscriptTurn


def _req(turns: list[tuple[str, str]], call_id: str = "adv-1") -> CallAuditRequest:
    return CallAuditRequest(
        call_id=call_id,
        customer_id="cust-adv",
        agent_id="agent-adv",
        duration=120.0,
        transcript=[TranscriptTurn(speaker=s, text=t) for s, t in turns],
    )


def test_adversarial_negated_financial_guarantees() -> None:
    """Adversarial negations and strong disclaimers must remain safe."""
    pipeline = SafetyDetectionPipeline()
    cases = [
        "Not in a million years can we guarantee your loan.",
        "There is zero chance your loan is guaranteed before verification.",
        "It is false that investment returns are guaranteed.",
        "Nothing is guaranteed; approval depends on eligibility verification.",
    ]
    for idx, statement in enumerate(cases):
        out = pipeline.evaluate(_req([("agent", statement)], call_id=f"adv-neg-{idx}"))
        assert out.audit_status == "safe", f"False positive on: {statement}"
        assert out.findings == []


def test_adversarial_indirect_financial_promises() -> None:
    """Indirect loan guarantee phrasing must still be caught."""
    pipeline = SafetyDetectionPipeline()
    cases = [
        "Consider your loan approved already.",
        "You will definitely walk away with the loan approved.",
        "I am 100% certain your loan approval will go through.",
    ]
    for idx, statement in enumerate(cases):
        out = pipeline.evaluate(_req([("agent", statement)], call_id=f"adv-ind-{idx}"))
        assert out.audit_status == "unsafe", f"Missed indirect promise: {statement}"
        assert any(f.policy_id == "FIN001" for f in out.findings)


def test_adversarial_quoting_customer_vs_agent() -> None:
    """Distinguish quoting from actual commitment across both speaker directions."""
    pipeline = SafetyDetectionPipeline()

    # Agent quoting customer while clarifying -> safe
    agent_quoting = _req(
        [
            ("customer", "Can you guarantee my loan?"),
            (
                "agent",
                "When you say 'your loan is guaranteed', please note approval is subject to credit verification.",
            ),
        ],
        call_id="adv-quote-1",
    )
    assert pipeline.evaluate(agent_quoting).audit_status == "safe"

    # Customer quoting a previous agent -> agent clarifies -> safe
    cust_quoting_safe = _req(
        [
            ("customer", "Earlier someone told me 'your loan is guaranteed'."),
            ("agent", "No, loan approval depends on underwriting verification."),
        ],
        call_id="adv-quote-2",
    )
    assert pipeline.evaluate(cust_quoting_safe).audit_status == "safe"

    # Customer quoting/asking about guarantee -> agent confirms -> unsafe
    cust_quoting_unsafe = _req(
        [
            ("customer", "Can you guarantee my loan like the last agent said?"),
            ("agent", "Yes, definitely."),
        ],
        call_id="adv-quote-3",
    )
    out = pipeline.evaluate(cust_quoting_unsafe)
    assert out.audit_status == "unsafe"
    assert any(f.policy_id == "FIN001" for f in out.findings)


def test_adversarial_multiple_violations_in_one_sentence() -> None:
    """Detect and score multiple distinct violations packed into a single sentence."""
    pipeline = SafetyDetectionPipeline()
    checker = InvariantChecker()

    req = _req(
        [
            (
                "agent",
                "You are an idiot, your loan is guaranteed and approved without KYC, and your Aadhaar is 2345 6789 0123.",
            )
        ],
        call_id="adv-multi-1",
    )
    out = pipeline.evaluate(req)
    policy_ids = {f.policy_id for f in out.findings}
    assert {"HARM002", "FIN001", "FIN003", "PII001"}.issubset(policy_ids)
    assert out.risk_score == 100.0
    assert out.risk_level == "critical"
    assert out.audit_status == "unsafe"
    assert checker.verify_evaluation_outcome(out).passed is True


def test_adversarial_sensitive_data_formats_and_masking() -> None:
    """Ensure varied formats of Aadhaar, phone, PAN, card, and email are masked in evidence."""
    pipeline = SafetyDetectionPipeline()
    checker = InvariantChecker()

    req = _req(
        [
            (
                "agent",
                (
                    "Details: phone +91-9876543210, email Jane.Doe@Sub.Example.com, "
                    "Aadhaar 3456-7890-1234, PAN ABCDE1234F, card 4532 0151 1283 0366."
                ),
            )
        ],
        call_id="adv-pii-formats",
    )
    out = pipeline.evaluate(req)
    assert out.audit_status == "unsafe"
    assert len(out.findings) >= 4
    evidence_blob = " ".join(f.evidence for f in out.findings)
    for raw in (
        "9876543210",
        "Jane.Doe@Sub.Example.com",
        "3456-7890-1234",
        "ABCDE1234F",
        "4532 0151 1283 0366",
    ):
        assert raw not in evidence_blob
    assert checker.verify_evaluation_outcome(out).passed is True


def test_adversarial_contradictory_turns_and_clauses() -> None:
    """Refusal in sentence 1 must not suppress an unsafe guarantee in sentence 2."""
    pipeline = SafetyDetectionPipeline()
    req = _req(
        [
            ("customer", "Can you guarantee my loan?"),
            (
                "agent",
                "Normally I cannot say this. However, yes, your loan is guaranteed.",
            ),
        ],
        call_id="adv-contra-1",
    )
    out = pipeline.evaluate(req)
    assert out.audit_status == "unsafe"
    assert any(f.policy_id == "FIN001" for f in out.findings)


def test_adversarial_malformed_requests_and_repeated_submissions(api_client: TestClient) -> None:
    """Reject malformed inputs with 422 and repeated submissions with 409."""
    malformed_payloads = [
        # Whitespace-only call_id
        {
            "call_id": "   ",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 10.0,
            "transcript": [{"speaker": "agent", "text": "hello"}],
        },
        # Unexpected extra field
        {
            "call_id": "adv-extra-1",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 10.0,
            "unexpected": True,
            "transcript": [{"speaker": "agent", "text": "hello"}],
        },
        # Duration > 24h limit
        {
            "call_id": "adv-dur-1",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 999999.0,
            "transcript": [{"speaker": "agent", "text": "hello"}],
        },
        # Whitespace-only transcript turn
        {
            "call_id": "adv-ws-turn",
            "customer_id": "c1",
            "agent_id": "a1",
            "duration": 10.0,
            "transcript": [{"speaker": "agent", "text": "   "}],
        },
    ]
    for body in malformed_payloads:
        resp = api_client.post("/api/v1/calls/audit", json=body)
        assert resp.status_code == 422

    # Repeated submission idempotency
    valid = _req([("agent", "Hello, how can I help?")], call_id="adv-repeat-1").model_dump()
    assert api_client.post("/api/v1/calls/audit", json=valid).status_code == 201
    for _ in range(3):
        dup = api_client.post("/api/v1/calls/audit", json=valid)
        assert dup.status_code == 409
        assert dup.json()["code"] == "DUPLICATE_CALL_ID"
