"""Reusable PII masking service for conversation transcripts and error outputs."""

from typing import Any

from app.engine.pii_detector import scan_text_spans
from app.models.schemas import CallDetailResponse, TranscriptTurn


class TranscriptMaskingService:
    """Masks sensitive PII in transcript messages without altering audit scores or DB records."""

    @staticmethod
    def mask_text(text: str, *, mask_official_helplines: bool = False) -> str:
        """Replace detected sensitive PII spans in text with masked tokens."""
        if not text:
            return text

        spans = scan_text_spans(text)
        if not mask_official_helplines:
            spans = [span for span in spans if not span.is_official_helpline]

        if not spans:
            return text

        # Apply replacements from right to left so earlier character offsets remain valid.
        masked = text
        for span in sorted(spans, key=lambda s: s.start, reverse=True):
            masked = masked[: span.start] + span.masked_value + masked[span.end :]
        return masked

    def mask_turns(self, turns: list[TranscriptTurn]) -> list[TranscriptTurn]:
        """Return new TranscriptTurn objects with PII masked across all speakers."""
        return [
            TranscriptTurn(
                speaker=turn.speaker,
                text=self.mask_text(turn.text),
                timestamp=turn.timestamp,
            )
            for turn in turns
        ]

    def mask_call_detail(self, detail: CallDetailResponse) -> CallDetailResponse:
        """Return a copy of CallDetailResponse with transcript PII masked for display."""
        return detail.model_copy(update={"transcript": self.mask_turns(detail.transcript)})

    def scrub_value(self, value: Any) -> Any:
        """Recursively mask any string values inside validation error structures."""
        if isinstance(value, str):
            return self.mask_text(value)
        if isinstance(value, list):
            return [self.scrub_value(item) for item in value]
        if isinstance(value, dict):
            return {k: self.scrub_value(v) for k, v in value.items()}
        return value
