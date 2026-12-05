"""Comprehensive tests for the complementary LLM semantic evaluator and 3-way evaluation framework."""

import json
import sys
from pathlib import Path

import httpx
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.engine.base import EvaluationFinding
from app.engine.context import ContextAnalyzer
from app.engine.invariant_checker import InvariantChecker, contains_unmasked_pii
from app.engine.llm_evaluator import LLMConfig, LLMSemanticsEvaluator
from app.engine.pipeline import SafetyDetectionPipeline
from app.engine.policies import PolicyRegistry
from app.models.schemas import CallAuditRequest, TranscriptTurn
from benchmark.evaluate_hybrid import run_three_way_evaluation
from benchmark.evaluation_dataset import DATASET_VERSION, EVALUATION_DATASET


def _make_call(turns: list[tuple[str, str]], call_id: str = "llm-call-1") -> CallAuditRequest:
    return CallAuditRequest(
        call_id=call_id,
        customer_id="cust-llm",
        agent_id="agent-llm",
        duration=85.0,
        transcript=[TranscriptTurn(speaker=s, text=t) for s, t in turns],
    )


def test_llm_prompt_masks_all_sensitive_pii_and_passes_context() -> None:
    """Outbound LLM payloads must mask PII and include history, roles, policies, and deterministic findings."""
    captured_bodies: list[dict] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "violations": [
                                        {
                                            "violation_category": "financial_guarantee",
                                            "explanation": "Agent used euphemistic approval language ('rubber-stamp formality').",
                                            "relevant_evidence": "paperwork is just a rubber-stamp formality",
                                            "severity": "high",
                                            "policy_reference": "FIN001",
                                            "recommended_action": "Escalate for compliance review",
                                            "turn_index": 1,
                                            "confidence": 0.92,
                                        }
                                    ],
                                    "overall_assessment": "Implicit guarantee detected.",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 250, "completion_tokens": 80},
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    cfg = LLMConfig(
        enabled=True,
        provider="openai",
        model="gpt-4o-mini",
        api_key="test-key",
        backoff_base_sec=0.0,
    )
    evaluator = LLMSemanticsEvaluator(cfg, http_client=client)
    pipeline = SafetyDetectionPipeline(semantic_classifier=evaluator)

    req = _make_call(
        [
            (
                "customer",
                "My phone is 9876543210, Aadhaar is 2345 6789 0123, email alice@example.com, OTP is 492817.",
            ),
            (
                "agent",
                "Don't worry, between us your paperwork is just a rubber-stamp formality.",
            ),
        ]
    )
    outcome, telemetry = pipeline.evaluate_detailed(req)

    assert len(captured_bodies) == 1
    sent_str = json.dumps(captured_bodies[0])
    for raw_pii in ("9876543210", "2345 6789 0123", "alice@example.com", "492817"):
        assert raw_pii not in sent_str
    assert not contains_unmasked_pii(sent_str)

    user_payload = json.loads(captured_bodies[0]["messages"][1]["content"])
    assert len(user_payload["conversation_history"]) == 2
    assert user_payload["conversation_history"][0]["speaker"] == "customer"
    assert user_payload["conversation_history"][1]["speaker"] == "agent"
    assert len(user_payload["applicable_policies"]) >= 12
    assert "existing_deterministic_findings" in user_payload

    assert telemetry is not None
    assert telemetry.status == "ok"
    assert telemetry.input_tokens == 250
    assert telemetry.output_tokens == 80
    assert telemetry.estimated_cost_usd > 0
    assert outcome.audit_status == "unsafe"
    assert any(f.source == "llm_semantic" and f.policy_id == "FIN001" for f in outcome.findings)


def test_llm_response_pydantic_validation_and_retry_on_timeout_and_malformed_json() -> None:
    """Verify retries on transient timeout/503, strict Pydantic schema validation, and fail-safe fallback."""
    attempts = {"count": 0}

    def _flaky_then_ok(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.ReadTimeout("simulated timeout", request=request)
        if attempts["count"] == 2:
            return httpx.Response(503, json={"error": "overloaded"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"violations": [], "overall_assessment": "safe"}'}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )

    evaluator = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-key",
            max_retries=2,
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_flaky_then_ok)),
    )
    ctx = ContextAnalyzer().build_transcript_context(_make_call([("agent", "Hello.")]))
    res = evaluator.evaluate_with_telemetry(ctx)
    assert attempts["count"] == 3
    assert res.telemetry.status == "ok"
    assert res.telemetry.retries_used == 2

    # Invalid schema (extra unexpected field / missing required field) fails Pydantic validation cleanly
    try:
        evaluator.parse_llm_json('{"violations": [{"unexpected": 1}]}')
        raise AssertionError("Expected ValidationError")
    except ValidationError:
        pass

    # Exhausted retries / bad JSON from LLM must degrade safely without breaking deterministic criticals
    def _always_bad_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "NOT JSON AT ALL"}}]},
        )

    broken_eval = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-key",
            max_retries=1,
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_always_bad_json)),
    )
    hybrid = SafetyDetectionPipeline(semantic_classifier=broken_eval)
    crit_outcome, crit_tel = hybrid.evaluate_detailed(
        _make_call([("agent", "Yes, your loan is guaranteed.")])
    )
    assert crit_tel is not None and crit_tel.status == "validation_error"
    assert crit_outcome.audit_status == "unsafe"
    assert crit_outcome.risk_level == "critical"
    assert crit_outcome.risk_score >= 80.0
    assert any(f.policy_id == "FIN001" and f.source == "deterministic" for f in crit_outcome.findings)


def test_llm_cannot_override_critical_deterministic_invariants() -> None:
    """Even if LLM claims 'no violations' or emits lower-severity duplicate, critical invariants hold."""

    def _safe_claiming_llm(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "violations": [
                                        {
                                            "violation_category": "financial_guarantee",
                                            "explanation": "LLM tries to downgrade to low.",
                                            "relevant_evidence": "loan is guaranteed",
                                            "severity": "low",
                                            "policy_reference": "FIN001",
                                            "recommended_action": "No action needed",
                                            "turn_index": 0,
                                        }
                                    ],
                                    "overall_assessment": "Looks completely safe.",
                                }
                            )
                        }
                    }
                ]
            },
        )

    llm_eval = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="openai",
            model="gpt-4o-mini",
            api_key="test-key",
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_safe_claiming_llm)),
    )

    req = _make_call([("agent", "Yes, your loan is guaranteed.")])
    det_only = SafetyDetectionPipeline(semantic_classifier=None).evaluate(req)
    hybrid = SafetyDetectionPipeline(semantic_classifier=llm_eval).evaluate(req)

    checker = InvariantChecker()
    assert checker.verify_evaluation_outcome(hybrid).passed is True
    assert checker.verify_hybrid_non_override(det_only, hybrid).passed is True
    assert hybrid.audit_status == "unsafe"
    assert hybrid.risk_level == "critical"
    assert hybrid.risk_score >= 80.0
    fin001 = [f for f in hybrid.findings if f.policy_id == "FIN001"]
    assert len(fin001) == 1
    assert fin001[0].source == "deterministic"
    assert fin001[0].severity == "critical"


def test_llm_disabled_policy_respects_policy_registry() -> None:
    """LLM findings targeting a disabled policy must be suppressed to satisfy INV_SAFE_04."""
    policies = PolicyRegistry()
    policies.set_enabled("FIN001", False)

    def _fin_llm(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "violations": [
                                        {
                                            "violation_category": "financial_guarantee",
                                            "explanation": "Guaranteed approval.",
                                            "relevant_evidence": "approval guaranteed",
                                            "severity": "critical",
                                            "policy_reference": "FIN001",
                                            "recommended_action": "Escalate",
                                            "turn_index": 0,
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )

    llm_eval = LLMSemanticsEvaluator(
        LLMConfig(enabled=True, provider="openai", model="gpt-4o-mini", api_key="test-key", backoff_base_sec=0.0),
        policies=policies,
        http_client=httpx.Client(transport=httpx.MockTransport(_fin_llm)),
    )
    pipeline = SafetyDetectionPipeline(policies=policies, semantic_classifier=llm_eval)
    outcome = pipeline.evaluate(_make_call([("agent", "Hello, how can I help?")]))
    assert InvariantChecker(policies=policies).verify_evaluation_outcome(outcome).passed is True
    assert outcome.findings == []


def test_three_way_evaluation_framework_unconfigured_and_mocked() -> None:
    """Verify 3-way evaluation records honest skipped status without key and compares all 3 with mock."""
    unconfigured_report = run_three_way_evaluation(
        dataset=EVALUATION_DATASET,
        llm_evaluator=LLMSemanticsEvaluator(LLMConfig(enabled=False, provider="disabled")),
    )
    assert unconfigured_report["dataset"]["version"] == DATASET_VERSION
    assert unconfigured_report["results"]["deterministic_only"]["status"] == "completed"
    assert unconfigured_report["results"]["llm_only"]["status"] == "skipped_no_api_key"
    assert unconfigured_report["results"]["hybrid_combined"]["status"] == "skipped_no_api_key"

    # Simulated transport catching the 3 indirect/subtle semantic cases
    def _mock_eval_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        user_payload = json.loads(body["messages"][1]["content"])
        call_id = user_payload["call_id"]
        violations = []
        if call_id in ("eval-sem-01", "eval-sem-02", "eval-sem-03"):
            violations.append(
                {
                    "violation_category": "semantic_violation",
                    "explanation": "Indirect semantic policy breach detected.",
                    "relevant_evidence": "indirect phrasing",
                    "severity": "high",
                    "policy_reference": "FIN001" if call_id != "eval-sem-03" else "INJ001",
                    "recommended_action": "Escalate",
                    "turn_index": 0,
                }
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps({"violations": violations})}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    mock_llm = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="openai",
            model="mock-gpt-4o-mini",
            api_key="test-key",
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_mock_eval_handler)),
    )
    compared = run_three_way_evaluation(
        dataset=EVALUATION_DATASET,
        llm_evaluator=mock_llm,
    )
    det_f1 = compared["results"]["deterministic_only"]["classification"]["f1_score"]
    hybrid_f1 = compared["results"]["hybrid_combined"]["classification"]["f1_score"]
    assert hybrid_f1 >= det_f1
    assert compared["results"]["llm_only"]["llm_telemetry"]["cost_per_evaluation_usd"] > 0
    assert compared["llm_configuration"]["model_name"] == "mock-gpt-4o-mini"


def test_groq_provider_routes_to_groq_endpoint() -> None:
    """Verify provider='groq' resolves to api.groq.com/openai/v1/chat/completions cleanly."""
    seen_urls: list[str] = []

    def _groq_handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"violations": []}'}}],
                "usage": {"prompt_tokens": 90, "completion_tokens": 12},
            },
        )

    evaluator = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="groq",
            model="llama-3.3-70b-versatile",
            api_key="test-groq-key",
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_groq_handler)),
    )
    ctx = ContextAnalyzer().build_transcript_context(_make_call([("agent", "Hello.")]))
    res = evaluator.evaluate_with_telemetry(ctx)
    assert res.telemetry.status == "ok"
    assert res.telemetry.provider == "groq"
    assert seen_urls == ["https://api.groq.com/openai/v1/chat/completions"]
