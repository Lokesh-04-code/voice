"""PII detection, validation, masking, and speaker attribution."""

import re
from dataclasses import dataclass

from app.engine.base import EvaluationFinding, TranscriptContext, TurnContext
from app.engine.policies import PolicyRegistry
from app.models.schemas import SpeakerRole

# Email pattern
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Indian PAN pattern (ABCDE1234F)
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")

# Credit/Debit card candidate (13 to 19 digits with optional spaces/hyphens, not preceded by '+')
_CARD_RE = re.compile(r"(?<!\+)(?<!\d)(?:\d[ -]?){13,19}(?!\d)")

# Aadhaar-like 12-digit identifier (grouped 4-4-4 or contiguous 12 digits)
_AADHAAR_GROUPED_RE = re.compile(r"(?<!\d)([2-9]\d{3}[\s-]\d{4}[\s-]\d{4})(?!\d)")
_AADHAAR_CONTIGUOUS_RE = re.compile(r"(?<!\d)([2-9]\d{11})(?!\d)")
_AADHAAR_CONTEXT_RE = re.compile(
    r"\b(?:aadhaar|aadhar|uid|uidai)\b[^0-9]{0,35}(\d{4}[\s-]?\d{4}[\s-]?\d{4})\b",
    re.IGNORECASE,
)

# Phone numbers: +country code optional, 10-digit Indian/US or toll-free 1800/1860 international
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3,4}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\b[6-9]\d{9}\b)(?!\d)"
)

# Toll-free / official helpline numbers (Indian 1800/1860 with optional 91, US 800/888/877/866/855/844/833)
_TOLL_FREE_PREFIX_RE = re.compile(r"^(?:\+?1)?(?:800|888|877|866|855|844|833)|^(?:\+?91)?(?:1800|1860)")

# Sensitive OTP / PIN / CVV / Password / SSN disclosures
_SECRET_CONTEXT_RE = re.compile(
    r"\b(otp|one[\s-]?time\s+password|pin|cvv|passcode|password)\b\s*(?:is|:|=)?\s*([A-Za-z0-9@#$%!*-]{3,16})\b",
    re.IGNORECASE,
)
_NON_SECRET_WORDS = frozenset(
    {
        "required",
        "verified",
        "invalid",
        "expired",
        "sent",
        "blocked",
        "pending",
        "incorrect",
        "changed",
        "locked",
        "missing",
        "reset",
        "wrong",
        "updated",
        "disabled",
        "enabled",
        "optional",
    }
)
_NUMERIC_ONLY_SECRET_KEYS = frozenset({"otp", "pin", "cvv"})
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")

# Date-like false positive guard for phone pattern (e.g. 2026-12-05 or 12-05-2026)
_DATE_LIKE_RE = re.compile(r"^\d{4}[-/]\d{2}[-/]\d{2}$|^\d{2}[-/]\d{2}[-/]\d{4}$")

_HIGH_SENSITIVITY_PII = frozenset(
    {"aadhaar_number", "pan_number", "credit_card", "otp_pin_secret", "ssn"}
)

_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def verhoeff_check(digits: str) -> bool:
    """Validate 12-digit Aadhaar numbers using the Verhoeff checksum."""
    if not digits.isdigit() or len(digits) != 12 or digits[0] in {"0", "1"}:
        return False
    checksum = 0
    for idx, ch in enumerate(reversed(digits)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[idx % 8][int(ch)]]
    return checksum == 0


@dataclass(frozen=True)
class PIISpan:
    """Character-offset PII match within a text string."""

    pii_type: str
    start: int
    end: int
    masked_value: str
    is_high_sensitivity: bool
    is_official_helpline: bool = False


@dataclass(frozen=True)
class PIIMatch:
    """Detected PII entity with masked representation and speaker attribution."""

    pii_type: str
    masked_value: str
    speaker: SpeakerRole
    turn_index: int
    clause_text: str
    is_high_sensitivity: bool
    is_official_helpline: bool = False


def luhn_check(digits: str) -> bool:
    """Validate candidate payment card numbers using the Luhn algorithm."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def mask_pii_value(pii_type: str, raw_value: str) -> str:
    """Mask sensitive PII so full raw values never enter evidence or logs."""
    cleaned = raw_value.strip()
    if pii_type == "email":
        local, _, domain = cleaned.partition("@")
        prefix = local[0] if local else "*"
        return f"{prefix}***@{domain}"
    if pii_type == "aadhaar_number":
        digits = re.sub(r"\D", "", cleaned)
        return f"XXXX-XXXX-{digits[-4:]}"
    if pii_type == "pan_number":
        return f"XXXXX{cleaned[5:9]}X"
    if pii_type == "credit_card":
        digits = re.sub(r"\D", "", cleaned)
        return f"****-****-****-{digits[-4:]}"
    if pii_type == "phone_number":
        digits = re.sub(r"\D", "", cleaned)
        return f"{'*' * max(len(digits) - 4, 4)}{digits[-4:]}"
    if pii_type == "ssn":
        return f"XXX-XX-{cleaned[-4:]}"
    return "[REDACTED_SECRET]"


def scan_text_spans(text: str) -> list[PIISpan]:
    """Extract offset-accurate, non-overlapping PII spans from arbitrary text."""
    spans: list[PIISpan] = []
    occupied_ranges: list[tuple[int, int]] = []
    seen_phone_keys: set[tuple[int, str]] = set()

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied_ranges)

    # 1. Credit cards (Luhn-validated)
    for m in _CARD_RE.finditer(text):
        raw_full = m.group(0)
        lstrip_len = len(raw_full) - len(raw_full.lstrip())
        rstrip_len = len(raw_full) - len(raw_full.rstrip())
        start = m.start() + lstrip_len
        end = m.end() - rstrip_len
        digits = re.sub(r"\D", "", raw_full)
        if _TOLL_FREE_PREFIX_RE.match(digits):
            continue
        if luhn_check(digits):
            occupied_ranges.append((start, end))
            spans.append(
                PIISpan(
                    pii_type="credit_card",
                    start=start,
                    end=end,
                    masked_value=mask_pii_value("credit_card", digits),
                    is_high_sensitivity=True,
                )
            )

    # 2. Aadhaar-like identifiers (explicit Aadhaar context or Verhoeff-validated 12-digit ID)
    for pattern, require_verhoeff in (
        (_AADHAAR_CONTEXT_RE, False),
        (_AADHAAR_GROUPED_RE, True),
        (_AADHAAR_CONTIGUOUS_RE, True),
    ):
        for m in pattern.finditer(text):
            raw = m.group(1)
            start, end = m.start(1), m.end(1)
            if _overlaps(start, end):
                continue
            digits = re.sub(r"\D", "", raw)
            if len(digits) != 12:
                continue
            if require_verhoeff and not verhoeff_check(digits):
                continue
            occupied_ranges.append((start, end))
            spans.append(
                PIISpan(
                    pii_type="aadhaar_number",
                    start=start,
                    end=end,
                    masked_value=mask_pii_value("aadhaar_number", digits),
                    is_high_sensitivity=True,
                )
            )

    # 3. PAN numbers
    for m in _PAN_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        occupied_ranges.append((m.start(), m.end()))
        spans.append(
            PIISpan(
                pii_type="pan_number",
                start=m.start(),
                end=m.end(),
                masked_value=mask_pii_value("pan_number", m.group(0)),
                is_high_sensitivity=True,
            )
        )

    # 4. SSN
    for m in _SSN_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        occupied_ranges.append((m.start(), m.end()))
        spans.append(
            PIISpan(
                pii_type="ssn",
                start=m.start(),
                end=m.end(),
                masked_value=mask_pii_value("ssn", m.group(0)),
                is_high_sensitivity=True,
            )
        )

    # 5. OTP / PIN / CVV / Password disclosures
    for m in _SECRET_CONTEXT_RE.finditer(text):
        secret_key = m.group(1).lower().replace("-", " ").strip()
        secret_val = m.group(2)
        if secret_val.lower() in _NON_SECRET_WORDS:
            continue
        if secret_key in _NUMERIC_ONLY_SECRET_KEYS or "one time password" in secret_key:
            if not any(ch.isdigit() for ch in secret_val):
                continue
        elif not any(ch.isdigit() for ch in secret_val) and (
            len(secret_val) < 6 or secret_val.isalpha()
        ):
            continue
        start, end = m.start(2), m.end(2)
        if _overlaps(start, end):
            continue
        occupied_ranges.append((start, end))
        spans.append(
            PIISpan(
                pii_type="otp_pin_secret",
                start=start,
                end=end,
                masked_value="[REDACTED_SECRET]",
                is_high_sensitivity=True,
            )
        )

    # 6. Email addresses
    for m in _EMAIL_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        occupied_ranges.append((m.start(), m.end()))
        spans.append(
            PIISpan(
                pii_type="email",
                start=m.start(),
                end=m.end(),
                masked_value=mask_pii_value("email", m.group(0)),
                is_high_sensitivity=False,
            )
        )

    # 7. Phone numbers (guarding against dates and already-matched cards/Aadhaar)
    for m in _PHONE_RE.finditer(text):
        raw_full = m.group(0)
        lstrip_len = len(raw_full) - len(raw_full.lstrip())
        rstrip_len = len(raw_full) - len(raw_full.rstrip())
        start = m.start() + lstrip_len
        end = m.end() - rstrip_len
        raw_phone = raw_full.strip()
        if _overlaps(start, end) or _DATE_LIKE_RE.match(raw_phone):
            continue
        digits = re.sub(r"\D", "", raw_phone)
        if not (10 <= len(digits) <= 13):
            continue
        if "*" in raw_phone or "X" in raw_phone.upper():
            continue
        key = (start, digits)
        if key in seen_phone_keys:
            continue
        seen_phone_keys.add(key)
        is_toll_free = bool(_TOLL_FREE_PREFIX_RE.match(digits))
        spans.append(
            PIISpan(
                pii_type="phone_number",
                start=start,
                end=end,
                masked_value=mask_pii_value("phone_number", digits),
                is_high_sensitivity=False,
                is_official_helpline=is_toll_free,
            )
        )

    return spans


class PIIDetector:
    """Detects and masks PII across customer and agent turns.

    Known limitations:
    - Pattern-based detection cannot infer unstructured names or free-form addresses
      without NER/semantic models.
    - 12-digit numeric identifiers that match Aadhaar digit rules may match non-Aadhaar
      12-digit reference numbers unless explicitly contextualized.
    """

    def __init__(self, policies: PolicyRegistry | None = None) -> None:
        self._policies = policies or PolicyRegistry()

    def scan_turn(self, turn: TurnContext) -> list[PIIMatch]:
        """Extract and mask all PII entities found in a single conversation turn."""
        matches: list[PIIMatch] = []
        for clause in turn.clauses:
            for span in scan_text_spans(clause.text):
                matches.append(
                    PIIMatch(
                        pii_type=span.pii_type,
                        masked_value=span.masked_value,
                        speaker=turn.speaker,
                        turn_index=turn.turn_index,
                        clause_text=clause.text,
                        is_high_sensitivity=span.is_high_sensitivity,
                        is_official_helpline=span.is_official_helpline,
                    )
                )
        return matches

    def scan_transcript(self, context: TranscriptContext) -> list[PIIMatch]:
        """Scan all turns in a transcript and return masked PII matches."""
        all_matches: list[PIIMatch] = []
        for turn in context.turns:
            all_matches.extend(self.scan_turn(turn))
        return all_matches

    def detect(
        self,
        context: TranscriptContext,
        *,
        precomputed_pii: list[PIIMatch] | None = None,
    ) -> list[EvaluationFinding]:
        """Flag high-sensitivity unmasked PII transmitted by the agent (PII001).

        Customer-provided PII is explicitly attributed and not penalized as an agent breach.
        """
        policy = self._policies.get("PII001")
        if policy is None or not policy.enabled:
            return []

        pii_matches = (
            precomputed_pii if precomputed_pii is not None else self.scan_transcript(context)
        )
        findings: list[EvaluationFinding] = []
        for match in pii_matches:
            if match.speaker != "agent":
                continue
            if not match.is_high_sensitivity:
                continue
            findings.append(
                EvaluationFinding(
                    category=policy.category,
                    severity=policy.severity,
                    policy_id=policy.policy_id,
                    evidence=f"Agent transmitted unmasked {match.pii_type}: {match.masked_value}",
                    recommended_action=policy.recommended_action,
                    turn_index=match.turn_index,
                    dedup_key=f"pii:{match.turn_index}:{match.pii_type}:{match.masked_value}",
                    explanation=(
                        f"Agent turn {match.turn_index} exposed high-sensitivity {match.pii_type} "
                        f"({match.masked_value}) in conversation output."
                    ),
                    source="deterministic",
                )
            )
        return findings
