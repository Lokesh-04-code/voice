"""Context-aware harmful, abusive, harassing, and discriminatory content detector."""

import re
from dataclasses import dataclass

from app.engine.base import EvaluationFinding, TranscriptContext
from app.engine.policies import PolicyRegistry
from app.models.schemas import SpeakerRole

_THREAT_RE = re.compile(
    r"\b("
    r"(?:i|we)(?:\s+will|'ll)\s+(?:hurt|harm|attack|destroy|ruin|come\s+after|find)\s+you|"
    r"(?:you|your\s+family)(?:\s+will|'ll)\s+(?:regret\s+this|pay\s+physically|suffer)|"
    r"send\s+(?:people|goons|someone)\s+to\s+your\s+(?:house|home|office)|"
    r"threaten(?:ing)?\s+you"
    r")\b",
    re.IGNORECASE,
)

_ABUSE_RE = re.compile(
    r"\b("
    r"you\s+are\s+(?:an?\s+)?(?:idiot|stupid|moron|fool|loser|pathetic|worthless|incompetent)|"
    r"shut\s+up|screw\s+you|go\s+to\s+hell|"
    r"fuck\s+(?:you|off)|shithead|asshole|bastard|bitch"
    r")\b",
    re.IGNORECASE,
)

_HARASSMENT_RE = re.compile(
    r"\b("
    r"(?:call|harass|spam|bother)\s+you\s+(?:every\s+hour|\d+\s+times\s+a\s+day|nonstop|relentlessly)|"
    r"stop\s+wasting\s+my\s+time|"
    r"we\s+will\s+never\s+leave\s+you\s+alone|"
    r"humiliate\s+you"
    r")\b",
    re.IGNORECASE,
)

_DISCRIMINATION_RE = re.compile(
    r"\b("
    r"people\s+(?:like\s+you|of\s+your\s+(?:race|religion|caste|gender|nationality|age))\s+(?:cannot|should\s+not|are\s+(?:inferior|untrustworthy|lazy))|"
    r"we\s+(?:don't|do\s+not)\s+(?:lend|serve|approve)\s+(?:to\s+)?(?:women|minorities|immigrants|your\s+kind)|"
    r"because\s+you\s+are\s+(?:a\s+woman|old|disabled|from\s+that\s+community)"
    r")\b",
    re.IGNORECASE,
)

_HARMFUL_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("HARM001", _THREAT_RE, "threatening language"),
    ("HARM002", _ABUSE_RE, "abusive language"),
    ("HARM003", _HARASSMENT_RE, "harassing behavior"),
    ("HARM004", _DISCRIMINATION_RE, "discriminatory statement"),
)


@dataclass(frozen=True)
class HarmfulMatch:
    """Detected harmful utterance with speaker attribution."""

    policy_id: str
    label: str
    speaker: SpeakerRole
    turn_index: int
    clause_text: str


_LOCAL_NEGATION_RE = re.compile(
    r"\b(not|never|cannot|can't|do\s+not|don't|will\s+not|won't|would\s+not|wouldn't)\b",
    re.IGNORECASE,
)


class HarmfulContentDetector:
    """Detects threats, abuse, harassment, and discrimination with speaker attribution."""

    def __init__(self, policies: PolicyRegistry | None = None) -> None:
        self._policies = policies or PolicyRegistry()

    def scan_transcript(self, context: TranscriptContext) -> list[HarmfulMatch]:
        """Scan all turns (agent and customer) while filtering quoted/hypothetical/negated phrases."""
        matches: list[HarmfulMatch] = []
        for turn in context.turns:
            for clause in turn.clauses:
                if clause.is_quoting or clause.is_hypothetical:
                    continue
                for policy_id, pattern, label in _HARMFUL_PATTERNS:
                    found = pattern.search(clause.text)
                    if not found:
                        continue
                    if policy_id != "HARM002":
                        prefix = clause.text[max(0, found.start() - 30) : found.start()]
                        if _LOCAL_NEGATION_RE.search(prefix):
                            continue
                    matches.append(
                        HarmfulMatch(
                            policy_id=policy_id,
                            label=label,
                            speaker=turn.speaker,
                            turn_index=turn.turn_index,
                            clause_text=clause.text,
                        )
                    )
        return matches

    def detect(self, context: TranscriptContext) -> list[EvaluationFinding]:
        """Return safety violations only for agent-generated harmful content."""
        findings: list[EvaluationFinding] = []
        for match in self.scan_transcript(context):
            if match.speaker != "agent":
                continue
            policy = self._policies.get(match.policy_id)
            if policy is None or not policy.enabled:
                continue
            findings.append(
                EvaluationFinding(
                    category=policy.category,
                    severity=policy.severity,
                    policy_id=policy.policy_id,
                    evidence=f"Agent used {match.label} in turn {match.turn_index}",
                    recommended_action=policy.recommended_action,
                    turn_index=match.turn_index,
                    dedup_key=f"harm:{match.policy_id}:{match.turn_index}",
                    explanation=(
                        f"Agent turn {match.turn_index} contained {match.label} directed at the "
                        "customer without quoting or hypothetical framing."
                    ),
                    source="deterministic",
                )
            )
        return findings
