"""Provider port (REQ-013, REQ-036, REQ-041).

The port is intentionally tiny: one operation, typed in, typed out. It has no
method that accepts or returns XLIFF, so a provider *cannot* edit a document.
Provider-specific authentication, transport, and prompt handling live behind
it and know nothing about XLIFF serialization or importers.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from xliff_ai.contracts.provider import ProviderError, TranslationCandidate, TranslationRequest


@runtime_checkable
class TranslationProvider(Protocol):
    """Contract every translation adapter implements.

    :ivar provider_id: Stable identifier selected on the command line.
    :ivar data_handling: ``local`` if request text stays on this machine,
        ``hosted`` if it is sent to a remote service (REQ-032).
    :ivar adapter_version: Version of the adapter behavior, recorded in reports.
    """

    provider_id: str
    data_handling: Literal["local", "hosted"]
    adapter_version: str

    def translate(self, request: TranslationRequest) -> TranslationCandidate | ProviderError:
        """Translate one protected unit.

        Implementations should return a :class:`ProviderError` for expected
        failures (timeout, rate limit, authentication, unavailability). Any
        exception that escapes is mapped to ``INTERNAL`` by the pipeline.

        :param request: The bounded request. Never contains a full document.
        :return: A candidate string or a typed failure.
        """
        ...
