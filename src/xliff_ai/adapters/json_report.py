"""JSON report sink (REQ-026, REQ-029)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from xliff_ai.adapters.atomic_files import atomic_write_bytes
from xliff_ai.contracts.report import RunReport


class JsonReportSink:
    """Writes :class:`RunReport` as indented UTF-8 JSON, atomically.

    The sink serializes report fields as given and performs no redaction.
    Callers must keep free-form findings free of source text and secrets.
    """

    def __init__(self, *, replace: Callable[[str, str], None] | None = None) -> None:
        self._replace = replace

    def write(self, path: Path, report: RunReport) -> None:
        """Serialize and atomically write ``report`` to ``path``."""
        payload = report.model_dump_json(indent=2).encode("utf-8") + b"\n"
        if self._replace is None:
            atomic_write_bytes(path, payload)
        else:
            atomic_write_bytes(path, payload, replace=self._replace)
