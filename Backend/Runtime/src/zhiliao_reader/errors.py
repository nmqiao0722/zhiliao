"""Stable, privacy-safe reader failures. Never include source values in errors."""

from __future__ import annotations


class ReaderError(RuntimeError):
    code = "reader_error"
    default_message = "The read could not be verified."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        # Callers must pass static text only, never raw records, SQL, or paths.
        self.code = code or type(self).code
        super().__init__(message or self.default_message)


class ValidationError(ReaderError, ValueError):
    code = "invalid_data"
    default_message = "A required field is missing, invalid, or contradictory."


class SourceUnavailable(ReaderError):
    code = "source_unavailable"
    default_message = "The read-only source is unavailable."


class UnsupportedSchema(ReaderError):
    code = "unsupported_schema"
    default_message = "The source schema has not been verified."


class InvalidCursor(ValidationError):
    code = "invalid_cursor"
    default_message = "The cursor is invalid for the requested window."


class AccountMismatch(ReaderError):
    code = "account_mismatch"
    default_message = "The source account does not match the expected account."


class DataConflict(ValidationError):
    code = "data_conflict"
    default_message = "The source contains conflicting records."


class IncompleteRead(ReaderError):
    code = "incomplete_read"
    default_message = "Window completeness could not be verified."
