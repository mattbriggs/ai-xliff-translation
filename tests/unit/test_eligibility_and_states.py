"""REQ-007 to REQ-009 precedence, eligibility order, and the unit state machine."""

import pytest

from xliff_ai.contracts.inventory import (
    ConstructFinding,
    Disposition,
    Support,
    TargetState,
    UnitRecord,
)
from xliff_ai.contracts.job import EmptyTargetPolicy
from xliff_ai.contracts.report import UnitState
from xliff_ai.domain.eligibility import decide_unit, resolve_translate
from xliff_ai.domain.errors import ReasonCode
from xliff_ai.domain.states import InvalidTransition, UnitStateMachine


def rec(**kw):
    base = dict(file_key="1:f", unit_id="u", location="/x", ordinal=1, translate_attr=None)
    base.update(kw)
    return UnitRecord(**base)


@pytest.mark.parametrize(
    ("unit_value", "ancestors", "expected"),
    [
        (None, (), True),                      # XLIFF default
        (None, ("no",), False),                # group default
        ("yes", ("no",), True),                # unit overrides group
        ("no", ("yes",), False),               # unit overrides group the other way
        (None, ("yes", "no"), True),           # nearest explicit group wins
        (None, ("no", "yes"), False),
    ],
)
def test_translate_precedence(unit_value, ancestors, expected):
    assert resolve_translate(unit_value, ancestors) is expected


def test_translate_no_is_skipped_before_construct_checks():
    unsupported = ConstructFinding(name="sub", support=Support.UNSUPPORTED, file_key="1:f",
                                   unit_id="u", location="/x")
    d = decide_unit(rec(translate_attr="no", constructs=(unsupported,)), EmptyTargetPolicy.BLOCK)
    assert d.disposition is Disposition.SKIPPED and d.reason_code == ReasonCode.TRANSLATE_NO


def test_unsupported_construct_blocks_eligible_unit():
    c = ConstructFinding(name="sub", support=Support.UNSUPPORTED, file_key="1:f", unit_id="u",
                         location="/x")
    d = decide_unit(rec(constructs=(c,)), EmptyTargetPolicy.BLOCK)
    assert d.disposition is Disposition.BLOCKED
    assert d.reason_code == ReasonCode.UNSUPPORTED_CONSTRUCT


def test_existing_target_policies():
    populated = decide_unit(rec(target_state=TargetState.POPULATED), EmptyTargetPolicy.FILL)
    assert populated.reason_code == ReasonCode.INELIGIBLE_EXISTING_TARGET
    assert populated.disposition is Disposition.SKIPPED
    empty_block = decide_unit(rec(target_state=TargetState.EMPTY), EmptyTargetPolicy.BLOCK)
    assert empty_block.disposition is Disposition.BLOCKED
    empty_fill = decide_unit(rec(target_state=TargetState.EMPTY), EmptyTargetPolicy.FILL)
    assert empty_fill.disposition is Disposition.ELIGIBLE


def test_other_decisions():
    assert decide_unit(rec(source_empty=True), EmptyTargetPolicy.BLOCK).reason_code == \
        ReasonCode.EMPTY_SOURCE
    assert decide_unit(rec(has_source=False), EmptyTargetPolicy.BLOCK).reason_code == \
        ReasonCode.EMPTY_SOURCE
    assert decide_unit(rec(duplicate_id=True), EmptyTargetPolicy.BLOCK).reason_code == \
        ReasonCode.DUPLICATE_UNIT_ID
    assert decide_unit(rec(blocked_context="bin-unit"), EmptyTargetPolicy.BLOCK).reason_code == \
        ReasonCode.UNSUPPORTED_CONSTRUCT
    assert decide_unit(rec(), EmptyTargetPolicy.BLOCK).disposition is Disposition.ELIGIBLE


def test_state_machine_happy_path_and_retry_loop():
    m = UnitStateMachine()
    for s in (UnitState.REQUESTED, UnitState.CANDIDATE, UnitState.REQUESTED, UnitState.CANDIDATE,
              UnitState.ACCEPTED, UnitState.VALIDATED, UnitState.EXPORTED):
        m.transition(s)
    assert m.state is UnitState.EXPORTED


@pytest.mark.parametrize(
    "bad", [
        (UnitState.INVENTORIED, UnitState.ACCEPTED),
        (UnitState.SKIPPED, UnitState.REQUESTED),
        (UnitState.BLOCKED, UnitState.ACCEPTED),
        (UnitState.REQUESTED, UnitState.ACCEPTED),
    ],
)
def test_state_machine_rejects_invalid_edges(bad):
    m = UnitStateMachine()
    path = {UnitState.INVENTORIED: [], UnitState.SKIPPED: [UnitState.SKIPPED],
            UnitState.BLOCKED: [UnitState.BLOCKED], UnitState.REQUESTED: [UnitState.REQUESTED]}
    for s in path[bad[0]]:
        m.transition(s)
    with pytest.raises(InvalidTransition):
        m.transition(bad[1])
