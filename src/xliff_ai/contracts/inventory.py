"""Inventory records produced by the parse-and-classify stage (REQ-004)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Support(StrEnum):
    """Whether the active processing profile can safely handle a construct."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"


class ConstructFinding(_Strict):
    """One construct occurrence with its classification and location."""

    name: str
    support: Support
    file_key: str
    unit_id: str | None
    location: str
    detail: str = ""


class TargetState(StrEnum):
    """Existing ``<target>`` condition of a unit."""

    ABSENT = "absent"
    EMPTY = "empty"
    POPULATED = "populated"


class UnitRecord(_Strict):
    """Everything the eligibility service needs about one ``<trans-unit>``."""

    file_key: str
    unit_id: str | None
    location: str
    ordinal: int
    translate_attr: str | None
    ancestor_translate: tuple[str, ...] = ()
    has_source: bool = True
    source_empty: bool = False
    target_state: TargetState = TargetState.ABSENT
    duplicate_id: bool = False
    blocked_context: str | None = None
    constructs: tuple[ConstructFinding, ...] = ()


class FileRecord(_Strict):
    """One ``<file>`` element."""

    file_key: str
    index: int
    original: str
    source_language: str
    target_language: str | None
    location: str
    unit_count: int = 0


class Inventory(_Strict):
    """Complete inventory of a parsed document."""

    files: tuple[FileRecord, ...]
    units: tuple[UnitRecord, ...]
    constructs: tuple[ConstructFinding, ...] = ()
    group_count: int = 0
    existing_target_count: int = 0
    inline_code_counts: dict[str, int] = Field(default_factory=dict)
    extension_namespaces: tuple[str, ...] = ()


class Disposition(StrEnum):
    """Eligibility outcome before any provider call."""

    ELIGIBLE = "eligible"
    SKIPPED = "skipped"
    BLOCKED = "blocked"


class UnitDecision(_Strict):
    """Eligibility decision used before code protection or provider requests."""

    disposition: Disposition
    reason_code: str | None = None
    explanation: str = ""
