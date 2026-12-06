"""Atomic publication and input reading (REQ-005, REQ-024, REQ-025, REQ-034).

Publication writes a same-directory temporary file, flushes and fsyncs it, and
swaps it in with :func:`os.replace`. Until that final call a pre-existing output
is untouched, so a crash, interrupt, or failure leaves either the old file or
the complete new file, never a partial one.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from xliff_ai.domain.errors import OutputFailure, ReasonCode, RunRejected


def atomic_write_bytes(
    path: Path,
    data: bytes,
    *,
    replace: Callable[[str, str], None] = os.replace,
    fsync: Callable[[int], None] = os.fsync,
) -> None:
    """Write ``data`` to ``path`` atomically.

    :param path: Final path. Missing parent directories are created.
    :param data: Complete file contents.
    :param replace: Injection point for the final swap (used by failure tests).
    :param fsync: Injection point for durability calls (used by failure tests).
    :raises OutputFailure: If creating, writing, syncing the file, or replacing
        the destination fails. Directory-sync errors are tolerated after replace.
        ``BaseException`` such as ``KeyboardInterrupt`` cleans up an uncommitted
        temporary file, then propagates.
    """
    mode = 0o644
    if path.exists():
        mode = path.stat().st_mode & 0o777
    tmp_name: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        replace(tmp_name, str(path))
        tmp_name = None
        _fsync_directory(path.parent, fsync)
    except OSError as exc:
        raise OutputFailure(f"could not write {path.name}: {exc.__class__.__name__}") from exc
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _fsync_directory(directory: Path, fsync: Callable[[int], None]) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


class FileXliffRepository:
    """Filesystem implementation of :class:`~xliff_ai.ports.repository.XliffRepository`."""

    def __init__(
        self,
        *,
        replace: Callable[[str, str], None] = os.replace,
        fsync: Callable[[int], None] = os.fsync,
    ) -> None:
        self._replace = replace
        self._fsync = fsync

    def read(self, path: Path, max_bytes: int) -> bytes:
        """Read ``path`` read-only, enforcing the input-size limit (REQ-037)."""
        try:
            with open(path, "rb") as handle:
                data = handle.read(max_bytes + 1)
        except OSError as exc:
            raise RunRejected(
                ReasonCode.INPUT_UNREADABLE,
                f"Input could not be read: {exc.__class__.__name__}.",
                check="input_read",
            ) from exc
        if len(data) > max_bytes:
            raise RunRejected(
                ReasonCode.LIMIT_EXCEEDED,
                f"Input exceeds the configured limit of {max_bytes} bytes.",
                check="limit_input_bytes",
            )
        return data

    def publish(self, path: Path, data: bytes) -> str:
        """Publish atomically and return the digest of the file as read back."""
        atomic_write_bytes(path, data, replace=self._replace, fsync=self._fsync)
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise OutputFailure("published output could not be read back") from exc
