"""Report sink port."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from xliff_ai.contracts.report import RunReport


class ReportSink(Protocol):
    """Persists the diagnostic report independently of output publication."""

    def write(self, path: Path, report: RunReport) -> None:
        """Write ``report`` to ``path``.

        :raises OutputFailure: If the report cannot be written.
        """
        ...
