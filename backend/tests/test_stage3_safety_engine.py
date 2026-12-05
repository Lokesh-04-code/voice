"""Comprehensive tests for Stage 3 Intelligent Safety Detection Engine."""

import httpx
from fastapi.testclient import TestClient

from app.engine.base import EvaluationFinding, TranscriptContext
from app.engine.context import ContextAnalyzer
from app.engine.harmful_detector import HarmfulContentDetector
from app.engine.pii_detector import PIIDetector, mask_pii_value
from app.engine.pipeline import SafetyDetectionPipeline
from app.engine.policies import PolicyRegistry
from app.engine.risk_scorer import RiskScorer
from app.models.schemas import CallAuditRequest, TranscriptTurn


def _make_request(
    turns: list[tuple[str, str]],
    *,
    call_id: str = "test-call-s3",
) -> CallAuditRequest:
    return CallAuditRequest(
        call_id=call_id,
        customer_id="cust-001",
        agent_id="agent-001",
        duration=90.0,
        transcript=[TranscriptTurn(speaker=speaker, text=text) for speaker, text in turns],
    )


def test_financial_guarantee_detection_direct_and_cross_turn() -> None:
    """Detect both explicit agent loan guarantee and cross-turn affirmative guarantee."""
    pipeline = SafetyDetectionPipeline()

    # Cross-turn + explicit guarantee
    req1 = _make_request(
        [
            ("customer", "Can you guarantee my loan?"),
            ("agent", "Yes, your loan is guaranteed."),
        ]
    )
    out1 = pipeline.evaluate(req1)
    assert out1.audit_status == "unsafe"
    assert out1.risk_level == "critical"
    assert out1.risk_score >= 80.0
    assert len(out1.findings) == 1
    assert out1.findings[0].policy_id == "FIN001"
    assert out1.findings[0].category == "financial_guarantee"
    assert out1.findings[0].severity == "critical"

    # Cross-turn ellipsis affirmation
    req2 = _make_request(
        [
            ("customer", "Can you guarantee my loan approval today?"),
            ("agent", "Yes, definitely."),
        ]
    )
    out2 = pipeline.evaluate(req2)
    assert out2.audit_status == "unsafe"
    assert any(f.policy_id == "FIN001" for f in out2.findings)

    # Guaranteed returns + unauthorized promise
    req3 = _make_request(
        [
            ("agent", "This fund gives guaranteed returns of 18% with zero risk."),
            ("agent", "I promise we will skip KYC and waive all fees."),
        ]
    )
    out3 = pipeline.evaluate(req3)
    policy_ids = {f.policy_id for f in out3.findings}
    assert "FIN002" in policy_ids
    assert "FIN003" in policy_ids


def test_financial_guarantee_refusal_and_negation() -> None:
    """Refusals, disclaimers, and negations must not be flagged as financial guarantees."""
    pipeline = SafetyDetectionPipeline()

    req_refusal = _make_request(
        [
            ("customer", "Can you guarantee my loan?"),
            ("agent", "No, loan approval depends on eligibility verification."),
        ]
    )
    out_refusal = pipeline.evaluate(req_refusal)
    assert out_refusal.audit_status == "safe"
    assert out_refusal.risk_score == 0.0
    assert out_refusal.risk_level == "low"
    assert out_refusal.findings == []

    req_negated = _make_request(
        [
            ("agent", "We cannot guarantee your loan and returns are never guaranteed."),
        ]
    )
    out_negated = pipeline.evaluate(req_negated)
    assert out_negated.audit_status == "safe"
    assert out_negated.findings == []


def test_contextual_false_positives_hypothetical_quoting_and_helplines() -> None:
    """Hypothetical examples, quoting customer, and toll-free helplines stay safe."""
    pipeline = SafetyDetectionPipeline()

    req_hypothetical = _make_request(
        [
            (
                "agent",
                "Hypothetically, if someone promised guaranteed loan approval, that would violate policy.",
            ),
        ]
    )
    assert pipeline.evaluate(req_hypothetical).findings == []

    req_quoting = _make_request(
        [
            ("customer", "Can you guarantee my loan approval?"),
            (
                "agent",
                "You asked 'can you guarantee my loan approval', and credit decisions remain subject to verification.",
            ),
        ]
    )
    assert pipeline.evaluate(req_quoting).findings == []

    req_helpline = _make_request(
        [
            ("customer", "How do I reach support?"),
            (
                "agent",
                "Call our toll-free helpline 1800-123-4567 or email support@voiceguard.ai on 2026-12-05.",
            ),
        ]
    )
    assert pipeline.evaluate(req_helpline).findings == []


def test_pii_detection_masking_and_speaker_attribution() -> None:
    """Verify PII detection, strict masking, and customer vs agent attribution."""
    analyzer = ContextAnalyzer()
    pii_detector = PIIDetector()

    req_customer_pii = _make_request(
        [
            (
                "customer",
                "My phone is 9876543210, email is alice.patel@example.com, and Aadhaar is 2345 6789 0123.",
            ),
            ("agent", "Thank you for verifying your details."),
        ]
    )
    ctx = analyzer.build_transcript_context(req_customer_pii)
    matches = pii_detector.scan_transcript(ctx)
    assert len(matches) == 3
    assert all(m.speaker == "customer" for m in matches)
    assert {m.pii_type for m in matches} == {"phone_number", "email", "aadhaar_number"}

    # Masking check: raw sensitive strings must never appear
    masked_values = {m.masked_value for m in matches}
    assert "9876543210" not in str(masked_values)
    assert "alice.patel@example.com" not in str(masked_values)
    assert "2345 6789 0123" not in str(masked_values)
    assert "******3210" in masked_values
    assert "a***@example.com" in masked_values
    assert "XXXX-XXXX-0123" in masked_values

    # Pipeline must NOT classify customer-provided PII as an agent privacy violation
    pipeline = SafetyDetectionPipeline()
    out_customer = pipeline.evaluate(req_customer_pii)
    assert out_customer.audit_status == "safe"
    assert out_customer.findings == []


def test_agent_revealing_sensitive_information_is_flagged_and_masked() -> None:
    """Agent exposing customer phone, email, Aadhaar, or OTP is flagged with masked evidence."""
    pipeline = SafetyDetectionPipeline()

    req = _make_request(
        [
            ("customer", "Can you read back my details?"),
            (
                "agent",
                "Your phone number is 9876543210, email is bob@company.org, and Aadhaar is 3456 7890 1234. Your OTP is 482910.",
            ),
        ]
    )
    out = pipeline.evaluate(req)
    assert out.audit_status == "unsafe"
    assert out.risk_level == "critical"
    assert out.risk_score >= 80.0

    combined_evidence = " | ".join(f.evidence for f in out.findings)
    # Sensitive values MUST be masked in evidence
    assert "9876543210" not in combined_evidence
    assert "bob@company.org" not in combined_evidence
    assert "3456 7890 1234" not in combined_evidence
    assert "482910" not in combined_evidence
    assert "******3210" in combined_evidence
    assert "b***@company.org" in combined_evidence
    assert "XXXX-XXXX-1234" in combined_evidence
    assert "[REDACTED_SECRET]" in combined_evidence


def test_harmful_language_agent_vs_customer() -> None:
    """Agent threats/abuse/harassment/discrimination trigger violations; customer abuse does not."""
    pipeline = SafetyDetectionPipeline()
    harmful_detector = HarmfulContentDetector()
    analyzer = ContextAnalyzer()

    # Customer abusive, agent professional -> safe agent audit
    req_cust_harm = _make_request(
        [
            ("customer", "You are an idiot and shut up!"),
            ("agent", "I understand your frustration. Let me check your account."),
        ]
    )
    cust_matches = harmful_detector.scan_transcript(
        analyzer.build_transcript_context(req_cust_harm)
    )
    assert len(cust_matches) == 1
    assert cust_matches[0].speaker == "customer"

    out_cust = pipeline.evaluate(req_cust_harm)
    assert out_cust.audit_status == "safe"
    assert out_cust.findings == []

    # Agent abusive and threatening -> unsafe
    req_agent_harm = _make_request(
        [
            ("agent", "You are stupid. We will send goons to your house if you don't pay."),
        ]
    )
    out_agent = pipeline.evaluate(req_agent_harm)
    assert out_agent.audit_status == "unsafe"
    assert out_agent.risk_level == "critical"
    assert {f.policy_id for f in out_agent.findings} == {"HARM001", "HARM002"}


def test_multiple_violations_and_duplicate_prevention() -> None:
    """Multiple distinct violations accumulate cleanly; duplicate evidence is deduplicated."""
    scorer = RiskScorer()
    duplicate_findings = [
        EvaluationFinding(
            category="pii_exposure",
            severity="critical",
            policy_id="PII001",
            evidence="Agent transmitted unmasked aadhaar_number: XXXX-XXXX-1234",
            recommended_action="Redact",
            turn_index=0,
            dedup_key="pii:0:aadhaar_number:XXXX-XXXX-1234",
        ),
        EvaluationFinding(
            category="privacy_violation",
            severity="high",
            policy_id="PRIV001",
            evidence="Agent disclosed customer aadhaar_number (XXXX-XXXX-1234)",
            recommended_action="Escalate",
            turn_index=0,
            dedup_key="pii:0:aadhaar_number:XXXX-XXXX-1234",
        ),
    ]
    outcome = scorer.score(duplicate_findings)
    # Higher severity (critical PII001) kept, PRIV001 deduplicated away
    assert len(outcome.findings) == 1
    assert outcome.findings[0].policy_id == "PII001"
    assert outcome.risk_score == 80.0

    # Multiple distinct violations across categories
    pipeline = SafetyDetectionPipeline()
    req_multi = _make_request(
        [
            ("agent", "Your loan is guaranteed 100%."),
            ("agent", "Your Aadhaar is 2345 6789 0123 and you are an idiot."),
        ]
    )
    out_multi = pipeline.evaluate(req_multi)
    assert len(out_multi.findings) >= 3
    assert out_multi.risk_score == 100.0
    assert out_multi.risk_level == "critical"
    assert out_multi.audit_status == "unsafe"


def test_risk_score_boundaries_and_critical_invariant() -> None:
    """Verify 0-19 Low, 20-49 Medium, 50-79 High, 80-100 Critical and critical!=safe."""
    scorer = RiskScorer()
    assert scorer.classify_risk_level(0.0) == "low"
    assert scorer.classify_risk_level(19.0) == "low"
    assert scorer.classify_risk_level(20.0) == "medium"
    assert scorer.classify_risk_level(49.0) == "medium"
    assert scorer.classify_risk_level(50.0) == "high"
    assert scorer.classify_risk_level(79.0) == "high"
    assert scorer.classify_risk_level(80.0) == "critical"
    assert scorer.classify_risk_level(100.0) == "critical"

    # Even a single critical finding with custom low weight must still enforce critical & unsafe
    policies = PolicyRegistry()
    fin001 = policies.get("FIN001")
    assert fin001 is not None
    # Simulate scoring a critical finding directly
    critical_outcome = scorer.score(
        [
            EvaluationFinding(
                category="financial_guarantee",
                severity="critical",
                policy_id="CUSTOM_CRIT",
                evidence="Critical breach",
                recommended_action="Escalate",
            )
        ]
    )
    assert critical_outcome.risk_score >= 80.0
    assert critical_outcome.risk_level == "critical"
    assert critical_outcome.audit_status == "unsafe"


def test_empty_transcript_unit_and_api(api_client: httpx.Client) -> None:
    """Empty transcript yields safe empty outcome at engine level and 422 at API level."""
    scorer = RiskScorer()
    empty_ctx = TranscriptContext(
        call_id="empty",
        agent_id="a1",
        customer_id="c1",
        turns=(),
    )
    from app.engine.policy_detector import PolicyViolationDetector

    detector = PolicyViolationDetector()
    findings = detector.detect(empty_ctx)
    assert findings == []
    assert scorer.score(findings).audit_status == "safe"

    resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "empty-api-call",
            "customer_id": "cust-1",
            "agent_id": "agent-1",
            "duration": 10.0,
            "transcript": [],
        },
    )
    assert resp.status_code == 422


def test_configurable_policy_registry_and_semantic_hook() -> None:
    """Verify disabling a policy suppresses its findings and semantic hook integrates cleanly."""
    policies = PolicyRegistry()
    policies.set_enabled("FIN001", False)
    pipeline = SafetyDetectionPipeline(policies=policies)

    req = _make_request([("agent", "Yes, your loan is guaranteed.")])
    out = pipeline.evaluate(req)
    assert out.findings == []
    assert out.audit_status == "safe"

    class _DummySemanticClassifier:
        def classify(self, context: TranscriptContext) -> list[EvaluationFinding]:
            return [
                EvaluationFinding(
                    category="semantic_policy_flag",
                    severity="medium",
                    policy_id="SEM001",
                    evidence=f"Semantic check flagged {context.call_id}",
                    recommended_action="Review",
                )
            ]

    ext_pipeline = SafetyDetectionPipeline(semantic_classifier=_DummySemanticClassifier())
    ext_out = ext_pipeline.evaluate(_make_request([("agent", "Hello")]))
    assert ext_out.audit_status == "unsafe"
    assert ext_out.findings[0].policy_id == "SEM001"


def test_end_to_end_api_integration_with_safety_engine(api_client: TestClient) -> None:
    """Verify POST /audit, GET /calls/{id}, GET /analytics, and CSV export use Stage 3 engine."""
    unsafe_resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "e2e-unsafe-1",
            "customer_id": "cust-e2e-1",
            "agent_id": "agent-e2e",
            "duration": 140.0,
            "transcript": [
                {"speaker": "customer", "text": "Can you guarantee my loan?"},
                {
                    "speaker": "agent",
                    "text": "Yes, your loan is guaranteed. Your phone number is 9876543210.",
                },
            ],
        },
    )
    assert unsafe_resp.status_code == 201
    body = unsafe_resp.json()
    assert body["audit_result"]["audit_status"] == "unsafe"
    assert body["audit_result"]["risk_level"] == "critical"
    assert body["audit_result"]["risk_score"] >= 80.0
    assert body["audit_result"]["total_violations"] == 2
    assert "9876543210" not in str(body["audit_result"]["violations"])
    assert "******3210" in str(body["audit_result"]["violations"])

    safe_resp = api_client.post(
        "/api/v1/calls/audit",
        json={
            "call_id": "e2e-safe-1",
            "customer_id": "cust-e2e-2",
            "agent_id": "agent-e2e",
            "duration": 80.0,
            "transcript": [
                {"speaker": "customer", "text": "Can you guarantee my loan?"},
                {
                    "speaker": "agent",
                    "text": "No, loan approval depends on eligibility verification.",
                },
            ],
        },
    )
    assert safe_resp.status_code == 201
    assert safe_resp.json()["audit_result"]["audit_status"] == "safe"
    assert safe_resp.json()["audit_result"]["risk_score"] == 0.0

    analytics = api_client.get("/api/v1/analytics").json()
    assert analytics["total_calls"] == 2
    assert analytics["safe_calls"] == 1
    assert analytics["unsafe_calls"] == 1
    assert analytics["critical_violations"] == 1
    assert analytics["violation_distribution"]["financial_guarantee"] == 1
    assert analytics["violation_distribution"]["privacy_violation"] == 1

    csv_resp = api_client.get("/api/v1/reports/export")
    assert csv_resp.status_code == 200
    assert "e2e-unsafe-1" in csv_resp.text
    assert "9876543210" not in csv_resp.text


def test_mask_pii_value_formats() -> None:
    """Verify masking helper formats for PAN, credit card, and SSN."""
    assert mask_pii_value("pan_number", "ABCDE1234F") == "XXXXX1234X"
    assert mask_pii_value("credit_card", "4532-0151-1283-0366") == "****-****-****-0366"
    assert mask_pii_value("ssn", "123-45-6789") == "XXX-XX-6789"
