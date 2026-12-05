"""Property-based tests using Hypothesis for invariants, risk scoring, and batching."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from sqlalchemy.orm import Session, sessionmaker

from app.engine.base import EvaluationFinding
from app.engine.invariant_checker import InvariantChecker, contains_unmasked_pii
from app.engine.pii_detector import mask_pii_value
from app.engine.pipeline import SafetyDetectionPipeline
from app.engine.policies import DEFAULT_POLICIES
from app.engine.risk_scorer import RiskScorer
from app.models.schemas import CallAuditRequest, TranscriptTurn

_POLICY_IDS = [p.policy_id for p in DEFAULT_POLICIES]
_SEVERITIES = ["low", "medium", "high", "critical"]

_PHRASE_POOL = st.sampled_from(
    [
        "Hello, how can I help you today?",
        "Can you guarantee my loan?",
        "Yes, your loan is guaranteed.",
        "No, loan approval depends on eligibility verification.",
        "My phone number is 9876543210.",
        "Your phone number is 9876543210.",
        "Your Aadhaar is 2345 6789 0123.",
        "You are an idiot.",
        "Hypothetically, guaranteed returns would violate policy.",
        "Call our helpline 1800-123-4567.",
    ]
)


@st.composite
def _finding_strategy(draw: st.DrawFn) -> EvaluationFinding:
    policy_id = draw(st.sampled_from(_POLICY_IDS + ["CUSTOM_CRIT", "CUSTOM_LOW"]))
    severity = draw(st.sampled_from(_SEVERITIES))
    category = draw(st.sampled_from(["financial_guarantee", "privacy_violation", "abusive_language", "pii_exposure"]))
    evidence = draw(st.text(alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Zs")), min_size=5, max_size=40))
    return EvaluationFinding(
        category=category,
        severity=severity,
        policy_id=policy_id,
        evidence=evidence.strip() or "safe evidence",
        recommended_action="Review",
        dedup_key=draw(st.one_of(st.none(), st.sampled_from(["k1", "k2", "k3"]))),
    )


@settings(max_examples=50, deadline=None)
@given(findings=st.lists(_finding_strategy(), min_size=0, max_size=12))
def test_property_risk_scorer_always_satisfies_invariants(
    findings: list[EvaluationFinding],
) -> None:
    """Randomized findings with arbitrary severities/duplicates always satisfy risk & safety invariants."""
    scorer = RiskScorer()
    checker = InvariantChecker(risk_scorer=scorer)

    outcome = scorer.score(findings)
    report = checker.verify_evaluation_outcome(outcome, enforce_policy_enabled=False)
    assert report.passed is True, report.violations


@settings(max_examples=40, deadline=None)
@given(
    turns=st.lists(
        st.tuples(
            st.sampled_from(["customer", "agent"]),
            st.one_of(_PHRASE_POOL, st.text(min_size=1, max_size=80).filter(lambda s: bool(s.strip()))),
        ),
        min_size=1,
        max_size=8,
    )
)
def test_property_pipeline_deterministic_and_invariant_safe(
    turns: list[tuple[str, str]],
) -> None:
    """Randomized transcripts always produce deterministic, invariant-valid audit outcomes."""
    pipeline = SafetyDetectionPipeline()
    checker = InvariantChecker()

    req = CallAuditRequest(
        call_id="prop-call",
        customer_id="cust-prop",
        agent_id="agent-prop",
        duration=45.0,
        transcript=[TranscriptTurn(speaker=s, text=t) for s, t in turns],
    )
    outcome = pipeline.evaluate(req)
    assert checker.verify_evaluation_outcome(outcome).passed is True
    assert checker.verify_determinism(pipeline, req).passed is True


@settings(max_examples=30, deadline=None)
@given(
    phone=st.from_regex(r"[6-9]\d{9}", fullmatch=True),
    aadhaar=st.from_regex(r"[2-9]\d{11}", fullmatch=True),
    local=st.from_regex(r"[a-z]{3,8}", fullmatch=True),
)
def test_property_masking_never_exposes_raw_pii(
    phone: str,
    aadhaar: str,
    local: str,
) -> None:
    """Masked PII strings must never trigger contains_unmasked_pii or retain raw values."""
    email = f"{local}@example.com"
    masked_phone = mask_pii_value("phone_number", phone)
    masked_aadhaar = mask_pii_value("aadhaar_number", aadhaar)
    masked_email = mask_pii_value("email", email)

    assert phone not in masked_phone
    assert aadhaar not in masked_aadhaar
    assert email not in masked_email
    assert not contains_unmasked_pii(masked_phone)
    assert not contains_unmasked_pii(masked_aadhaar)
    assert not contains_unmasked_pii(masked_email)


@settings(
    max_examples=10,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    call_ids=st.lists(
        st.sampled_from(["p-id-1", "p-id-2", "p-id-3", "p-id-4"]),
        min_size=2,
        max_size=5,
    )
)
def test_property_concurrent_submissions_preserve_db_uniqueness(
    call_ids: list[str],
    test_app,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Randomized concurrent duplicate IDs never violate DB uniqueness or audit state invariants."""

    def _send(cid: str) -> int:
        with TestClient(test_app) as client:
            return client.post(
                "/api/v1/calls/audit",
                json={
                    "call_id": cid,
                    "customer_id": "cust-p",
                    "agent_id": "agent-p",
                    "duration": 25.0,
                    "transcript": [{"speaker": "agent", "text": "Hello."}],
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=len(call_ids)) as pool:
        statuses = list(pool.map(_send, call_ids))

    assert all(code in (201, 409) for code in statuses)
    with test_session_factory() as db:
        assert InvariantChecker().verify_database_integrity(db).passed is True
