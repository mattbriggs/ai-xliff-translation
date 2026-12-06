"""Report records: unit ledger, findings, attempts, checks, run report.

The models have no dedicated fields for source text, candidate text, or
credentials (REQ-026, REQ-030, REQ-031). Callers must also keep free-form
finding messages free of those values.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

REPORT_SCHEMA_VERSION = "1"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Severity(StrEnum):
    """Finding severity. Only ``ERROR`` blocks export."""

    ERROR = "ERROR"
    WARNING = "WARNING"


class UnitState(StrEnum):
    """Unit lifecycle states (SRS section 3.5 state diagram)."""

    INVENTORIED = "INVENTORIED"
    SKIPPED = "SKIPPED"
    REQUESTED = "REQUESTED"
    CANDIDATE = "CANDIDATE"
    ACCEPTED = "ACCEPTED"
    VALIDATED = "VALIDATED"
    EXPORTED = "EXPORTED"
    BLOCKED = "BLOCKED"


class ValidationFinding(_Strict):
    """An immutable diagnostic with a stable code and a human explanation."""

    code: str
    severity: Severity
    check: str
    message: str
    file_key: str | None = None
    unit_id: str | None = None
    location: str | None = None


class AttemptStatus(StrEnum):
    """Outcome of one provider attempt."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    PROVIDER_ERROR = "PROVIDER_ERROR"


class Attempt(_Strict):
    """One provider call for one unit (REQ-015)."""

    attempt_id: str
    status: AttemptStatus
    provider_attempt_id: str | None = None
    error_code: str | None = None
    findings: tuple[ValidationFinding, ...] = ()


class UnitResult(_Strict):
    """Report row for one ``<trans-unit>`` and all its provider attempts."""

    file_key: str
    unit_id: str | None
    location: str
    state: UnitState
    reason_code: str | None = None
    explanation: str = ""
    accepted_attempt_id: str | None = None
    attempts: tuple[Attempt, ...] = ()


class CheckStatus(StrEnum):
    """Result of a named validation check."""

    PASSED = "PASSED"
    FAILED = "FAILED"
    NOT_RUN = "NOT_RUN"
    NOT_VALIDATED = "NOT_VALIDATED"


class CheckResult(_Strict):
    """A named validation outcome.

    ``scope`` keeps core XLIFF schema validation distinct from extension
    vocabulary validation (REQ-023).
    """

    name: str
    scope: Literal["core_xliff", "extension", "local"]
    status: CheckStatus
    detail: str = ""


class StageReceipt(_Strict):
    """Stage outcome tied to the input digest, profile, and configuration."""

    schema_version: str = REPORT_SCHEMA_VERSION
    stage: str
    job_id: str
    input_sha256: str | None
    profile_id: str
    profile_version: str
    config_fingerprint: str
    upstream: tuple[str, ...] = ()
    outcome: Literal["ok", "blocked", "failed"]
    finding_count: int = 0
    artifact_sha256: str | None = None


class ProviderInfo(_Strict):
    """Selected provider and data handling (REQ-032). No credentials."""

    provider_id: str
    data_handling: Literal["local", "hosted"]
    adapter_version: str
    prompt_version: str


class ProfileInfo(_Strict):
    """Processing profile identity."""

    profile_id: str
    version: str
    schema_profile: str


class Counts(_Strict):
    """Concise result counts (REQ-029).

    ``translated`` counts units present in *published* output; accepted candidates
    of a run that did not publish are counted in ``accepted_unpublished``.
    """

    translated: int = 0
    skipped: int = 0
    blocked: int = 0
    accepted_unpublished: int = 0
    total_units: int = 0


class RunReport(_Strict):
    """Diagnostic report attempted on both successful and failed runs."""

    schema_version: str = REPORT_SCHEMA_VERSION
    job_id: str
    status: Literal["SUCCEEDED", "BLOCKED", "FAILED"]
    generated_at: str
    tool_version: str
    input_path: str
    input_sha256: str | None
    output_path: str
    output_published: bool
    output_sha256: str | None
    target_locale: str
    provider: ProviderInfo
    profile: ProfileInfo
    config_fingerprint: str
    counts: Counts
    units: tuple[UnitResult, ...] = ()
    findings: tuple[ValidationFinding, ...] = ()
    checks: tuple[CheckResult, ...] = ()
    receipts: tuple[StageReceipt, ...] = ()
    inventory_summary: dict[str, object] = Field(default_factory=dict)
