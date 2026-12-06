"""REQ-004/006/011: inventory accounts for and classifies every construct."""

from tests.conftest import unit, xliff
from xliff_ai.adapters.xliff_parser import parse_snapshot
from xliff_ai.application.inventory import build_inventory
from xliff_ai.contracts.inventory import Support, TargetState


def inv(text):
    return build_inventory(parse_snapshot(text.encode()).tree)


def test_counts_groups_targets_codes_and_extensions():
    text = xliff(
        '<group id="g"><group id="h">'
        + unit("1", 'a <g id="1">b</g><x id="2"/>', extra="<target>t</target>")
        + unit("2", "c", extra="<target/>")
        + "</group></group>"
        + unit("3", "d", extra='<e:n xmlns:e="urn:ext">x</e:n>'))
    i = inv(text).inventory
    assert i.group_count == 2 and i.existing_target_count == 2
    assert [u.target_state for u in i.units] == [TargetState.POPULATED, TargetState.EMPTY,
                                                 TargetState.ABSENT]
    assert i.inline_code_counts == {"g": 1, "x": 1}
    assert i.extension_namespaces == ("urn:ext",)
    assert i.files[0].unit_count == 3


def test_every_listed_construct_is_classified():
    text = xliff(
        unit("sub", '<ph id="1">x<sub>s</sub></ph>')
        + unit("it", '<it id="1" pos="open">x</it>')
        + unit("mrk", '<mrk mtype="term">x</mrk>')
        + unit("seg", "a", extra='<seg-source><mrk mid="1" mtype="seg">a</mrk></seg-source>')
        + unit("ext", "a", extra='<e:n xmlns:e="urn:e"/>')
        + unit("extsrc", 'a<e:n xmlns:e="urn:e"/>')
        + '<group id="m" merged-trans="yes">' + unit("merged", "a") + "</group>"
        + '<bin-unit id="b" mime-type="image/png"><bin-source><external-file href="x.png"/>'
          "</bin-source>" + unit("inbin", "a") + "</bin-unit>")
    i = inv(text).inventory
    by_unit = {u.unit_id: {c.name for c in u.constructs} for u in i.units}
    assert by_unit["sub"] == {"sub"}
    assert by_unit["it"] == {"it"}
    assert by_unit["mrk"] == {"mrk"}
    assert by_unit["seg"] == {"segmented content"} or "segmented content" in by_unit["seg"]
    assert "extension in translatable content" in by_unit["ext"]
    assert "extension in translatable content" in by_unit["extsrc"]
    assert by_unit["merged"] == {"merged translations"}
    assert by_unit["inbin"] == set() and [u for u in i.units if u.unit_id == "inbin"][0].blocked_context
    assert {c.name for c in i.constructs if c.support is Support.UNSUPPORTED} >= {
        "binary units", "merged translations", "sub", "it", "mrk"}


def test_duplicate_ids_are_flagged_per_file():
    i = inv(xliff(unit("1", "a") + unit("1", "b") + unit("2", "c"))).inventory
    assert [u.duplicate_id for u in i.units] == [True, True, False]


def test_translate_inheritance_recorded():
    text = xliff('<group id="a" translate="no"><group id="b"><group id="c" translate="yes">'
                 + unit("1", "x") + "</group></group></group>")
    assert inv(text).inventory.units[0].ancestor_translate == ("yes", "no")
