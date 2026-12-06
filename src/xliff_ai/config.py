"""Configuration loading helpers (REQ-027, REQ-031).

``JobConfig`` (a Pydantic model) is the validated configuration. This module
builds it from CLI-style arguments and reads provider options from a JSON file.
Secrets are never read here: only the *name* of an environment variable is.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from xliff_ai.contracts.job import JobConfig
from xliff_ai.domain.errors import ConfigError


def load_provider_options(path: Path | None) -> dict[str, Any]:
    """Read provider options from a JSON object file.

    :raises ConfigError: If the file is missing, unreadable, or not a JSON object.
    """
    if path is None:
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read provider config {path.name}: "
                          f"{exc.__class__.__name__}") from exc
    if not isinstance(data, dict):
        raise ConfigError("provider config must be a JSON object")
    return data


def build_job_config(**fields: Any) -> JobConfig:
    """Validate ``fields`` into a :class:`JobConfig`.

    :raises ConfigError: With a readable summary of every validation problem.
    """
    try:
        return JobConfig(**fields)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'config'}: {e['msg']}" for e in exc.errors()
        )
        raise ConfigError(problems) from exc
