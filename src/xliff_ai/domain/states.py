"""Unit state machine (SRS section 3.5).

Invalid transitions raise :class:`InvalidTransition` so a coding error cannot
silently produce an impossible ledger.
"""

from __future__ import annotations

from xliff_ai.contracts.report import UnitState
from xliff_ai.domain.errors import XliffAiError

_ALLOWED: dict[UnitState, frozenset[UnitState]] = {
    UnitState.INVENTORIED: frozenset(
        {UnitState.SKIPPED, UnitState.BLOCKED, UnitState.REQUESTED}
    ),
    UnitState.REQUESTED: frozenset({UnitState.CANDIDATE, UnitState.BLOCKED}),
    UnitState.CANDIDATE: frozenset(
        {UnitState.ACCEPTED, UnitState.REQUESTED, UnitState.BLOCKED}
    ),
    UnitState.ACCEPTED: frozenset({UnitState.VALIDATED, UnitState.BLOCKED}),
    UnitState.VALIDATED: frozenset({UnitState.EXPORTED}),
    UnitState.SKIPPED: frozenset(),
    UnitState.BLOCKED: frozenset(),
    UnitState.EXPORTED: frozenset(),
}

TERMINAL: frozenset[UnitState] = frozenset(
    {UnitState.SKIPPED, UnitState.BLOCKED, UnitState.EXPORTED}
)


class InvalidTransition(XliffAiError):
    """Raised for a transition the state diagram does not allow."""


class UnitStateMachine:
    """Tracks one unit's state and rejects illegal transitions."""

    def __init__(self) -> None:
        self._state = UnitState.INVENTORIED

    @property
    def state(self) -> UnitState:
        """Current state."""
        return self._state

    def transition(self, new: UnitState) -> UnitState:
        """Move to ``new``.

        :raises InvalidTransition: If the diagram has no such edge.
        """
        if new not in _ALLOWED[self._state]:
            raise InvalidTransition(f"{self._state.value} -> {new.value} is not allowed")
        self._state = new
        return new
