"""Repository port: the only place input is read and output is published."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class XliffRepository(Protocol):
    """Reads input and atomically publishes validated output (REQ-005, REQ-024)."""

    def read(self, path: Path, max_bytes: int) -> bytes:
        """Read ``path`` without modifying it.

        :raises RunRejected: ``INPUT_UNREADABLE`` or ``LIMIT_EXCEEDED``.
        """
        ...

    def publish(self, path: Path, data: bytes) -> str:
        """Atomically replace ``path`` with ``data``.

        :return: SHA-256 of the bytes read back from ``path`` after publication.
        :raises OutputFailure: If writing or read-back fails. A read-back failure
            may occur after the existing file has been replaced.
        """
        ...
