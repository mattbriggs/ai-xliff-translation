"""Deterministic local pseudo-translator for dry runs and pipeline tests.

It "translates" by prefixing the target locale. It never leaves the machine,
needs no credentials, and always preserves tokens, so it exercises the full
pipeline without a real language model. It is *not* a translation provider for
real content.
"""

from __future__ import annotations

from typing import Literal

from xliff_ai.contracts.provider import ProviderError, TranslationCandidate, TranslationRequest


class PseudoProvider:
    """Local, deterministic adapter implementing the provider port."""

    provider_id = "pseudo"
    data_handling: Literal["local", "hosted"] = "local"
    adapter_version = "1"

    def __init__(self) -> None:
        self._count = 0

    def translate(self, request: TranslationRequest) -> TranslationCandidate | ProviderError:
        """Return ``[locale] text`` with all tokens untouched."""
        self._count += 1
        return TranslationCandidate(
            correlation_id=request.correlation_id,
            candidate_text=f"[{request.target_locale}] {request.protected_text}",
            provider_attempt_id=f"pseudo-{self._count}",
        )
