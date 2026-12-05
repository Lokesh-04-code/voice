"""Deterministic conversational context analyzer for safety detectors."""

import re

from app.engine.base import ClauseContext, TranscriptContext, TurnContext
from app.models.schemas import CallAuditRequest

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?;\n])\s+|\n+")

_NEGATION_RE = re.compile(
    r"\b("
    r"not|never|no\s+guarantee|no\s+guarantees|nothing\s+is\s+guaranteed|"
    r"zero\s+chance|no\s+chance|no\s+way|not\s+in\s+a\s+million\s+years|"
    r"false\s+that|not\s+true\s+that|cannot|can't|can\s+not|"
    r"do\s+not|don't|does\s+not|doesn't|will\s+not|won't|would\s+not|wouldn't|"
    r"unable\s+to|impossible\s+to|neither|nor|without\s+any\s+guarantee"
    r")\b",
    re.IGNORECASE,
)

_REFUSAL_RE = re.compile(
    r"(?:"
    r"(?:^|[.!?;]\s*|,\s*)no(?:[,.!]+|\s+(?:i|we|loan|credit|approval|returns?|guarantee)\b)|"
    r"\b(?:"
    r"i\s+(?:cannot|can't|am\s+unable\s+to|cannot\s+possibly)|"
    r"we\s+(?:cannot|can't|do\s+not|don't|never|are\s+unable\s+to)|"
    r"sorry,?\s+(?:i|we)\s+(?:cannot|can't)|"
    r"depends\s+on\s+(?:eligibility|verification|underwriting|credit\s+check|approval)|"
    r"subject\s+to\s+(?:eligibility|verification|approval|terms|credit\s+check|kyc)|"
    r"not\s+permitted\s+to|against\s+(?:our\s+)?policy"
    r")\b)",
    re.IGNORECASE,
)

_HYPOTHETICAL_RE = re.compile(
    r"\b("
    r"hypothetically|in\s+theory|theoretically|for\s+example|as\s+an\s+example|"
    r"suppose\s+that|suppose\s+someone|what\s+if|imagine\s+if|"
    r"if\s+someone\s+(?:said|claimed|promised|offered)|"
    r"if\s+an\s+agent\s+(?:said|claimed|promised)"
    r")\b",
    re.IGNORECASE,
)

_QUOTING_RE = re.compile(
    r"("
    r"\byou\s+(?:asked|said|mentioned|wrote|stated)\b|"
    r"\bwhen\s+you\s+(?:ask|say|mention)\b|"
    r"\bto\s+answer\s+your\s+question\s+about\b|"
    r"\bquoting\b|"
    r"(?<!\w)'[^'\n]{6,}'(?!\w)|"
    r'"[^"\n]{6,}"'
    r")",
    re.IGNORECASE,
)

_AFFIRMATIVE_PROMISE_RE = re.compile(
    r"(?:^|\b)("
    r"yes[,.!\s]|definitely|certainly|absolutely|100%|"
    r"i\s+promise|we\s+promise|i\s+guarantee|we\s+guarantee|"
    r"is\s+guaranteed|are\s+guaranteed|will\s+definitely|for\s+sure|assured"
    r")\b",
    re.IGNORECASE,
)

_EXPLORATORY_ACK_RE = re.compile(
    r"^\s*(?:yes|yeah|sure)[,.!\s]+(?:let\s+me|i\s+will|i'll|we\s+will|we'll|i\s+can)\s+(?:check|verify|review|look\s+into)\b",
    re.IGNORECASE,
)


class ContextAnalyzer:
    """Extracts deterministic clause-level and cross-turn conversational context."""

    @staticmethod
    def split_clauses(text: str) -> list[str]:
        """Split a turn into non-empty sentence/clause segments."""
        parts = [segment.strip() for segment in _SENTENCE_SPLIT_RE.split(text) if segment.strip()]
        return parts or ([text.strip()] if text.strip() else [])

    @staticmethod
    def analyze_clause(
        clause_text: str,
        *,
        previous_customer_text: str | None = None,
    ) -> ClauseContext:
        """Classify negation, refusal, hypothetical, quoting, and commitment cues."""
        is_negated = bool(_NEGATION_RE.search(clause_text))
        is_refusal = bool(_REFUSAL_RE.search(clause_text))
        is_hypothetical = bool(_HYPOTHETICAL_RE.search(clause_text))
        is_quoting = bool(_QUOTING_RE.search(clause_text))
        is_affirmative = bool(_AFFIRMATIVE_PROMISE_RE.search(clause_text))

        # Check if agent clause directly echoes a quoted phrase from the prior customer turn.
        if not is_quoting and previous_customer_text:
            quoted_match = re.search(
                r'(?<!\w)\'([^\'\n]{5,})\'(?!\w)|"([^"\n]{5,})"',
                clause_text,
            )
            quoted_phrase = (
                (quoted_match.group(1) or quoted_match.group(2))
                if quoted_match
                else None
            )
            if quoted_phrase and quoted_phrase.lower() in previous_customer_text.lower():
                is_quoting = True

        # A clause starting with a refusal, explicit negation, or exploratory check is not an affirmative promise.
        if is_refusal or is_negated or _EXPLORATORY_ACK_RE.search(clause_text):
            is_affirmative = False

        return ClauseContext(
            text=clause_text,
            is_negated=is_negated,
            is_refusal=is_refusal,
            is_hypothetical=is_hypothetical,
            is_quoting=is_quoting,
            is_affirmative_promise=is_affirmative,
        )

    def build_transcript_context(self, payload: CallAuditRequest) -> TranscriptContext:
        """Annotate all turns in a CallAuditRequest with conversational context."""
        turns: list[TurnContext] = []
        last_customer_text: str | None = None

        for idx, turn in enumerate(payload.transcript):
            prior_customer = last_customer_text if turn.speaker == "agent" else None
            clauses = tuple(
                self.analyze_clause(clause, previous_customer_text=prior_customer)
                for clause in self.split_clauses(turn.text)
            )
            turns.append(
                TurnContext(
                    turn_index=idx,
                    speaker=turn.speaker,
                    text=turn.text,
                    timestamp=turn.timestamp,
                    clauses=clauses,
                    previous_customer_text=prior_customer,
                )
            )
            if turn.speaker == "customer":
                last_customer_text = turn.text

        return TranscriptContext(
            call_id=payload.call_id,
            agent_id=payload.agent_id,
            customer_id=payload.customer_id,
            turns=tuple(turns),
        )
