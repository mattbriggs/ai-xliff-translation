"""Provider boundary records (REQ-012, REQ-013, section 4.2 and 8.1).

A provider receives a :class:`TranslationRequest` and returns either a
:class:`TranslationCandidate` or a :class:`ProviderError`. Neither record can
carry XLIFF: ``candidate_text`` is a plain string that may contain protected
tokens, never markup the pipeline would parse as XML.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_VERSION = "1"


class ProviderErrorCode(StrEnum):
    """Distinct provider failure classes (section 4.2)."""

    TIMEOUT = "TIMEOUT"
    RATE_LIMIT = "RATE_LIMIT"
    AUTHENTICATION = "AUTHENTICATION"
    UNAVAILABLE = "UNAVAILABLE"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    INTERNAL = "INTERNAL"

    @property
    def retryable(self) -> bool:
        """Whether a bounded retry is allowed (authentication is never retried)."""
        return self is not ProviderErrorCode.AUTHENTICATION


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TranslationRequest(_Strict):
    """One bounded unit translation request.

    :ivar correlation_id: Opaque ID; carries no unit identifier or text.
    :ivar protected_text: Source text with protected-code tokens.
    :ivar expected_tokens: Every token the candidate must contain exactly once.
    """

    contract_version: str = CONTRACT_VERSION
    correlation_id: str
    source_locale: str
    target_locale: str
    protected_text: str
    expected_tokens: frozenset[str] = Field(default_factory=frozenset)


class TranslationCandidate(_Strict):
    """Text returned by a provider before local validation."""

    correlation_id: str
    candidate_text: str
    provider_attempt_id: str


class ProviderError(_Strict):
    """Typed provider failure. Never contains credentials or request text."""

    correlation_id: str
    code: ProviderErrorCode
    message: str = ""
