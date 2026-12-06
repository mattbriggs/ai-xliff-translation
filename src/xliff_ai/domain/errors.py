"""Stable reason codes and exception types.

The first twelve :class:`ReasonCode` members are the minimum error states named
in SRS 041 section 8.3. The remainder are additions this implementation needs
to keep every skipped or blocked unit machine-readable (REQ-035); they are
listed separately so a reader can tell the two groups apart.
"""

from __future__ import annotations

from enum import StrEnum


class ReasonCode(StrEnum):
    """Machine-readable reason for a skipped unit, blocked unit, or finding."""

    # --- SRS 041 section 8.3 -------------------------------------------------
    INVALID_XML = "INVALID_XML"
    INVALID_XLIFF = "INVALID_XLIFF"
    UNSUPPORTED_CONSTRUCT = "UNSUPPORTED_CONSTRUCT"
    INELIGIBLE_EXISTING_TARGET = "INELIGIBLE_EXISTING_TARGET"
    LOCALE_CONFLICT = "LOCALE_CONFLICT"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    TOKEN_MISMATCH = "TOKEN_MISMATCH"
    CODE_RELATIONSHIP_FAILURE = "CODE_RELATIONSHIP_FAILURE"
    PRESERVATION_FAILURE = "PRESERVATION_FAILURE"
    SCHEMA_FAILURE = "SCHEMA_FAILURE"
    EXTENSION_VALIDATION_UNAVAILABLE = "EXTENSION_VALIDATION_UNAVAILABLE"
    OUTPUT_FAILURE = "OUTPUT_FAILURE"
    # --- Implementation additions -------------------------------------------
    TRANSLATE_NO = "TRANSLATE_NO"
    EMPTY_SOURCE = "EMPTY_SOURCE"
    NO_TRANSLATABLE_TEXT = "NO_TRANSLATABLE_TEXT"
    EMPTY_TARGET_UNRESOLVED = "EMPTY_TARGET_UNRESOLVED"
    DUPLICATE_UNIT_ID = "DUPLICATE_UNIT_ID"
    TOKEN_COLLISION = "TOKEN_COLLISION"
    INVALID_CANDIDATE = "INVALID_CANDIDATE"
    LIMIT_EXCEEDED = "LIMIT_EXCEEDED"
    INPUT_UNREADABLE = "INPUT_UNREADABLE"
    RUN_ABORTED = "RUN_ABORTED"


class XliffAiError(Exception):
    """Base class for errors this package raises deliberately."""


class ConfigError(XliffAiError):
    """The invocation or provider configuration is unusable (CLI exit status 2)."""


class RunRejected(XliffAiError):
    """A pipeline stage rejected the input and the run must stop with a report.

    :param code: Stable reason code for the report.
    :param message: Human-readable explanation. Must not contain source text.
    :param location: Optional XPath-like location.
    :param check: Name of the check that failed.
    """

    def __init__(
        self,
        code: ReasonCode,
        message: str,
        *,
        location: str | None = None,
        check: str = "intake",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.location = location
        self.check = check


class OutputFailure(XliffAiError):
    """Output or report publication failed.

    A failure before ``os.replace`` leaves an existing output intact. A read-back
    failure after replacement can occur after the output has changed.
    """
