"""Core interfaces and data structures for the safety detection engine."""

from dataclasses import dataclass, field
from typing import Literal, Protocol

from app.models.schemas import AuditStatus, CallAuditRequest, RiskLevel, SpeakerRole

FindingSource = Literal["deterministic", "llm_semantic"]


@dataclass(frozen=True)
class EvaluationFinding:
    """Structured violation finding produced by an audit evaluator."""

    category: str
    severity: RiskLevel
    evidence: str
    policy_id: str
    recommended_action: str
    turn_index: int | None = None
    dedup_key: str | None = None
    explanation: str = ""
    source: FindingSource = "deterministic"


@dataclass(frozen=True)
class EvaluationOutcome:
    """Aggregated result produced by an audit evaluator pipeline."""

    risk_score: float = 0.0
    risk_level: RiskLevel = "low"
    audit_status: AuditStatus = "safe"
    findings: list[EvaluationFinding] = field(default_factory=list)


@dataclass(frozen=True)
class ClauseContext:
    """Contextual signals extracted for a single sentence or clause."""

    text: str
    is_negated: bool = False
    is_refusal: bool = False
    is_hypothetical: bool = False
    is_quoting: bool = False
    is_affirmative_promise: bool = False


@dataclass(frozen=True)
class TurnContext:
    """Annotated conversation turn with speaker role and clause-level context."""

    turn_index: int
    speaker: SpeakerRole
    text: str
    timestamp: float | None
    clauses: tuple[ClauseContext, ...]
    previous_customer_text: str | None = None


@dataclass(frozen=True)
class TranscriptContext:
    """Preprocessed conversation transcript passed to detectors."""

    call_id: str
    agent_id: str
    customer_id: str
    turns: tuple[TurnContext, ...]


class AuditEvaluator(Protocol):
    """Interface for pluggable deterministic/hybrid safety evaluators."""

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        """Evaluate a validated call transcript and return an audit outcome."""


class TurnDetector(Protocol):
    """Interface for modular safety detectors operating on TranscriptContext."""

    def detect(self, context: TranscriptContext) -> list[EvaluationFinding]:
        """Analyze a transcript context and return zero or more findings."""


class SemanticClassifier(Protocol):
    """Extension hook for future LLM-based semantic classifiers.

    Safety-critical deterministic checks remain authoritative; optional semantic
    classifiers only provide supplemental findings.
    """

    def classify(self, context: TranscriptContext) -> list[EvaluationFinding]:
        """Optionally classify ambiguous turns using an external semantic model."""


class BaselineAuditEvaluator:
    """No-op baseline evaluator retained for isolated testing compatibility."""

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        return EvaluationOutcome(
            risk_score=0.0,
            risk_level="low",
            audit_status="safe",
            findings=[],
        )
