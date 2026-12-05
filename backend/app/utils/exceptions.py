"""Domain-specific exceptions for structured HTTP error handling."""

from typing import Any


class VoiceGuardError(Exception):
    """Base application exception mapped to structured HTTP error responses."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: str = "INTERNAL_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}


class DuplicateCallError(VoiceGuardError):
    """Raised when attempting to ingest a call_id that already exists."""

    def __init__(self, call_id: str) -> None:
        super().__init__(
            message=f"Call with call_id '{call_id}' has already been audited.",
            status_code=409,
            error_code="DUPLICATE_CALL_ID",
            details={"call_id": call_id},
        )


class CallNotFoundError(VoiceGuardError):
    """Raised when a requested call_id cannot be located."""

    def __init__(self, call_id: str) -> None:
        super().__init__(
            message=f"Call with call_id '{call_id}' was not found.",
            status_code=404,
            error_code="CALL_NOT_FOUND",
            details={"call_id": call_id},
        )


class SessionNotFoundError(VoiceGuardError):
    """Raised when a requested real-time conversation_id cannot be located."""

    def __init__(self, conversation_id: str) -> None:
        super().__init__(
            message=f"Realtime session '{conversation_id}' was not found.",
            status_code=404,
            error_code="SESSION_NOT_FOUND",
            details={"conversation_id": conversation_id},
        )


class BatchLimitExceededError(VoiceGuardError):
    """Raised when a batch request exceeds the configured maximum batch size."""

    def __init__(self, submitted: int, max_allowed: int) -> None:
        super().__init__(
            message=f"Batch size {submitted} exceeds maximum allowed size of {max_allowed}.",
            status_code=422,
            error_code="BATCH_LIMIT_EXCEEDED",
            details={"submitted": submitted, "max_allowed": max_allowed},
        )


class DatabaseOperationError(VoiceGuardError):
    """Raised when a persistence operation fails unexpectedly."""

    def __init__(self, message: str = "Database operation failed.") -> None:
        super().__init__(
            message=message,
            status_code=503,
            error_code="DATABASE_ERROR",
        )


class InvariantViolationError(VoiceGuardError):
    """Raised when an internal audit safety or state invariant fails."""

    def __init__(self, failures: list[dict[str, object]]) -> None:
        super().__init__(
            message="Internal safety invariant verification failed; audit aborted.",
            status_code=500,
            error_code="INVARIANT_VIOLATION",
            details={"invariant_failures": failures},
        )
