"""Structured, redacting logging (REQ-026, REQ-030, REQ-031).

The pipeline logs only counts, IDs, and codes - never source text, candidate
text, or credentials. :class:`RedactingFilter` is defence in depth: it scrubs
any registered secret value that reaches a log record anyway.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from typing import TextIO


class RedactingFilter(logging.Filter):
    """Replace every registered secret in a record's message with ``***``."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets = [s for s in secrets if s]

    def add_secret(self, secret: str) -> None:
        """Register another value to scrub."""
        if secret:
            self._secrets.append(secret)

    def filter(self, record: logging.LogRecord) -> bool:
        """Scrub in place and always keep the record."""
        message = record.getMessage()
        for secret in self._secrets:
            message = message.replace(secret, "***")
        record.msg, record.args = message, None
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line with level, logger, message, and ``extra`` fields."""

    _SKIP = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        """Render ``record`` as JSON."""
        payload = {"level": record.levelname, "logger": record.name,
                   "message": record.getMessage()}
        payload.update({k: v for k, v in record.__dict__.items() if k not in self._SKIP})
        return json.dumps(payload, default=str, sort_keys=True)


def configure_logging(level: str = "WARNING", secrets: Iterable[str] = (),
                      stream: TextIO | None = None) -> RedactingFilter:
    """Install a JSON stderr handler with redaction on the ``xliff_ai`` logger.

    :param level: Log level name.
    :param secrets: Secret values to scrub.
    :param stream: Output stream (default ``sys.stderr``).
    :return: The filter, so callers can register more secrets.
    """
    logger = logging.getLogger("xliff_ai")
    for h in list(logger.handlers):
        logger.removeHandler(h)
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    redactor = RedactingFilter(secrets)
    handler.addFilter(redactor)
    logger.addHandler(handler)
    logger.setLevel(level.upper())
    logger.propagate = False
    return redactor
