"""Eligibility rules (REQ-007 to REQ-011).

Everything here is pure: it consumes :class:`~xliff_ai.contracts.inventory.UnitRecord`
and returns a :class:`~xliff_ai.contracts.inventory.UnitDecision`. Decisions are
made before any provider call so unsupported content never reaches a provider.
"""

from __future__ import annotations

from collections.abc import Sequence

from xliff_ai.contracts.inventory import (
    Disposition,
    Support,
    TargetState,
    UnitDecision,
    UnitRecord,
)
from xliff_ai.contracts.job import EmptyTargetPolicy
from xliff_ai.domain.errors import ReasonCode


def resolve_translate(unit_value: str | None, ancestors_nearest_first: Sequence[str]) -> bool:
    """Resolve the effective ``translate`` value (REQ-008).

    Precedence: the unit's own value, then the nearest enclosing group that
    sets one explicitly, then the XLIFF default ``yes``.

    :param unit_value: ``translate`` on the ``<trans-unit>``, if present.
    :param ancestors_nearest_first: Explicit ``translate`` values on enclosing
        groups, nearest group first. Groups without the attribute are omitted.
    :return: ``True`` when the unit is translatable.
    """
    if unit_value is not None:
        return unit_value == "yes"
    if ancestors_nearest_first:
        return ancestors_nearest_first[0] == "yes"
    return True


def decide_unit(record: UnitRecord, empty_target_policy: EmptyTargetPolicy) -> UnitDecision:
    """Classify a unit as eligible, skipped, or blocked.

    The order matters: units that will be left untouched (``translate="no"``,
    no source, existing target) are skipped *before* construct checks, so an
    unsupported construct inside content we never touch does not block export.

    :param record: Inventory row for the unit.
    :param empty_target_policy: Phase 0 decision for empty ``<target/>`` elements.
    :return: The decision with a stable reason code where not eligible.
    """
    if record.blocked_context is not None:
        return UnitDecision(
            disposition=Disposition.BLOCKED,
            reason_code=ReasonCode.UNSUPPORTED_CONSTRUCT,
            explanation=f"Unit is inside a {record.blocked_context}, which the profile "
            "does not support.",
        )
    if record.duplicate_id:
        return UnitDecision(
            disposition=Disposition.BLOCKED,
            reason_code=ReasonCode.DUPLICATE_UNIT_ID,
            explanation="Unit ID is missing or not unique within its file.",
        )
    if not resolve_translate(record.translate_attr, record.ancestor_translate):
        return UnitDecision(
            disposition=Disposition.SKIPPED,
            reason_code=ReasonCode.TRANSLATE_NO,
            explanation="Effective translate value is no; unit left unchanged.",
        )
    if not record.has_source or record.source_empty:
        return UnitDecision(
            disposition=Disposition.SKIPPED,
            reason_code=ReasonCode.EMPTY_SOURCE,
            explanation="Unit has no source content.",
        )
    if record.target_state is TargetState.POPULATED:
        return UnitDecision(
            disposition=Disposition.SKIPPED,
            reason_code=ReasonCode.INELIGIBLE_EXISTING_TARGET,
            explanation="Unit already has target content; it is never overwritten.",
        )
    if record.target_state is TargetState.EMPTY and empty_target_policy is EmptyTargetPolicy.BLOCK:
        return UnitDecision(
            disposition=Disposition.BLOCKED,
            reason_code=ReasonCode.EMPTY_TARGET_UNRESOLVED,
            explanation="Unit has an empty <target>; policy is 'block' (use "
            "--empty-target-policy fill to populate it).",
        )
    unsupported = [c for c in record.constructs if c.support is Support.UNSUPPORTED]
    if unsupported:
        names = ", ".join(sorted({c.name for c in unsupported}))
        return UnitDecision(
            disposition=Disposition.BLOCKED,
            reason_code=ReasonCode.UNSUPPORTED_CONSTRUCT,
            explanation=f"Unsupported construct(s) in eligible unit: {names}.",
        )
    return UnitDecision(disposition=Disposition.ELIGIBLE)
