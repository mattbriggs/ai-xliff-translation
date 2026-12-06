"""Stage: fail-closed release gate and atomic publication (REQ-024, REQ-025, REQ-028).

The gate runs immediately before the atomic replace. It evaluates the *exact
bytes* about to be written; a validation
receipt for any other bytes is stale and blocks.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from xliff_ai.application.validate import ValidationReceipt
from xliff_ai.contracts.report import UnitState
from xliff_ai.domain.errors import OutputFailure
from xliff_ai.ports.repository import XliffRepository

_RELEASABLE = frozenset({UnitState.SKIPPED, UnitState.VALIDATED})


@dataclass(frozen=True)
class PublishReceipt:
    """Evidence that published bytes match the validated candidate."""

    path: Path
    sha256: str


def evaluate_gate(
    receipt: ValidationReceipt | None, data: bytes, unit_states: Iterable[UnitState]
) -> list[str]:
    """Return reasons the gate refuses release; empty means release is allowed.

    :param receipt: Validation receipt, or ``None`` if validation never ran.
    :param data: Bytes that would be published.
    :param unit_states: State of every unit in the ledger.
    """
    reasons: list[str] = []
    if receipt is None:
        return ["no validation receipt"]
    if not receipt.passed:
        reasons.append("blocking validation finding present")
    if receipt.candidate_sha256 != hashlib.sha256(data).hexdigest():
        reasons.append("validation receipt does not match the bytes to publish")
    bad = [s for s in unit_states if s not in _RELEASABLE]
    if bad:
        reasons.append(f"{len(bad)} unit(s) neither skipped nor validated")
    return reasons


def publish(
    repository: XliffRepository,
    path: Path,
    data: bytes,
    receipt: ValidationReceipt | None,
    unit_states: Iterable[UnitState],
) -> PublishReceipt:
    """Run the gate, publish atomically, and confirm by read-back digest.

    :raises OutputFailure: If the gate refuses, the write fails, or the
        published bytes do not match the validated candidate.
    """
    reasons = evaluate_gate(receipt, data, unit_states)
    if reasons:
        raise OutputFailure("release gate refused: " + "; ".join(reasons))
    digest = repository.publish(path, data)
    if digest != hashlib.sha256(data).hexdigest():
        raise OutputFailure("published bytes do not match the validated candidate")
    return PublishReceipt(path, digest)
