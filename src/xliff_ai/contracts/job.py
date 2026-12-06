"""Job configuration and result records.

``JobConfig`` deliberately holds no credentials: provider secrets are resolved
by the provider factory from an environment variable *name* so that dumping or
fingerprinting a config can never leak a secret (REQ-031).
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_LOCALE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


def validate_locale_tag(value: str) -> str:
    """Return ``value`` if it is a plausible BCP 47 tag, else raise ``ValueError``.

    This is a syntax screen, not a registry lookup.
    """
    if not _LOCALE_RE.match(value):
        raise ValueError(f"not a valid BCP 47 style locale tag: {value!r}")
    return value


class SchemaProfile(StrEnum):
    """Which OASIS XLIFF 1.2 schema validates input and output (section 4.3)."""

    STRICT = "strict"
    TRANSITIONAL = "transitional"


class EmptyTargetPolicy(StrEnum):
    """How an existing but empty ``<target>`` is handled (open question 6)."""

    BLOCK = "block"
    FILL = "fill"


class ProcessingLimits(BaseModel):
    """Configurable limits (REQ-037).

    The defaults are placeholders (see ``site/decisions.md``);
    the SRS leaves real values to representative workloads.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_input_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_units: int = Field(default=5000, gt=0)
    max_response_chars: int = Field(default=20_000, gt=0)
    max_runtime_seconds: float = Field(default=3600.0, gt=0)


class JobConfig(BaseModel):
    """One run: one input, one locale, one provider, one profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    input_path: Path
    output_path: Path
    report_path: Path | None = None
    target_locale: str
    provider_id: str
    provider_options: dict[str, Any] = Field(default_factory=dict)
    credential_env: str | None = None
    validation_profile: SchemaProfile = SchemaProfile.TRANSITIONAL
    empty_target_policy: EmptyTargetPolicy = EmptyTargetPolicy.BLOCK
    block_unvalidated_extensions: bool = False
    retry_limit: int = Field(default=2, ge=0, le=20)
    retry_delay_seconds: float = Field(default=0.0, ge=0)
    limits: ProcessingLimits = Field(default_factory=ProcessingLimits)
    job_id: str | None = None

    @field_validator("target_locale")
    @classmethod
    def _locale(cls, value: str) -> str:
        return validate_locale_tag(value)

    @model_validator(mode="after")
    def _paths_distinct(self) -> JobConfig:
        resolved = {
            "input": self.input_path.resolve(),
            "output": self.output_path.resolve(),
            "report": self.effective_report_path().resolve(),
        }
        if len(set(resolved.values())) != len(resolved):
            raise ValueError("input, output, and report paths must all differ")
        return self

    def effective_report_path(self) -> Path:
        """Return the configured report path or ``<output>.report.json``."""
        if self.report_path is not None:
            return self.report_path
        return self.output_path.with_name(self.output_path.name + ".report.json")


class JobStatus(StrEnum):
    """Final disposition of a run."""

    SUCCEEDED = "SUCCEEDED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class JobResult(BaseModel):
    """What the CLI and API callers receive."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: JobStatus
    job_id: str
    output_published: bool
    output_path: Path
    report_path: Path
    report_written: bool
    translated: int
    skipped: int
    blocked: int
    blocker_summaries: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        """``0`` only when validated output was published and the report written."""
        if self.status is JobStatus.SUCCEEDED and self.output_published and self.report_written:
            return 0
        return 1
