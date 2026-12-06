"""Token protection, candidate validation (REQ-014), and target reconstruction (REQ-017-019)."""

import pytest
from lxml import etree

from xliff_ai.contracts.inventory import Support
from xliff_ai.domain.errors import ReasonCode
from xliff_ai.domain.profile import XLIFF_NS, classify_inline
from xliff_ai.domain.protection import protect_unit
from xliff_ai.domain.reconstruction import (
    CodeEvent,
    build_target_content,
    check_candidate,
    check_structure,
    parse_token,
    verify_target_codes,
)


def source(inner: str) -> etree._Element:
    return etree.fromstring(f'<source xmlns="{XLIFF_NS}">{inner}</source>')


def protect(inner: str):
    p, issues = protect_unit(source(inner), "/s")
    assert not issues, issues
    return p


def checks(text: str, protected) -> set[str]:
    return {f.check for f in check_candidate(text, protected)}


def test_protect_assigns_tokens_and_keeps_native_content_local():
    p = protect('Hi <g id="1">a<x id="2"/></g> <ph id="3">{n}</ph>')
    assert p.text == "Hi ⟦1⟧a⟦2/⟧⟦/1⟧ ⟦3/⟧"
    assert "{n}" not in p.text
    assert p.expected_tokens == {"⟦1⟧", "⟦/1⟧", "⟦2/⟧", "⟦3/⟧"}


def test_pairs_share_a_number():
    p = protect('<bpt id="1" rid="r">B</bpt>x<ept id="2" rid="r">E</ept>')
    assert p.text == "⟦1⟧x⟦/1⟧"
    assert p.codes["⟦1⟧"].kind == "bpt" and p.codes["⟦/1⟧"].kind == "ept"


def test_pair_key_falls_back_to_id():
    p = protect('<bx id="5"/>x<ex id="5"/>')
    assert p.text == "⟦1⟧x⟦/1⟧"


@pytest.mark.parametrize(
    "inner", ['<ept id="2" rid="r">E</ept>', '<bpt id="1" rid="r">B</bpt>',
              '<bpt id="1" rid="r">B</bpt><bpt id="2" rid="r">B</bpt>'],
)
def test_broken_source_pairs_block(inner):
    p, issues = protect_unit(source(inner), "/s")
    assert p is None
    assert issues[0].code == ReasonCode.CODE_RELATIONSHIP_FAILURE


def test_source_token_collision_blocks():
    p, issues = protect_unit(source("uses ⟦1⟧ literally"), "/s")
    assert p is None and issues[0].code == ReasonCode.TOKEN_COLLISION


@pytest.mark.parametrize(
    "inner",
    ["<sub>x</sub>", '<ph id="1"><sub>x</sub></ph>', "<!-- c -->", '<it id="1" pos="open">x</it>',
     '<mrk mtype="term">x</mrk>', "<foo/>"],
)
def test_unsupported_inline_content_is_never_protected(inner):
    p, issues = protect_unit(source(f"a{inner}b"), "/s")
    assert p is None
    assert issues[0].code == ReasonCode.UNSUPPORTED_CONSTRUCT


def test_extension_element_is_unsupported():
    p, issues = protect_unit(source('<e:x xmlns:e="urn:e"/>'), "/s")
    assert p is None and issues[0].check == "unsupported_extension"


def test_classification_is_total():
    assert classify_inline("g")[1] is Support.SUPPORTED
    for name in ("sub", "it", "mrk", "unknown-element"):
        assert classify_inline(name)[1] is Support.UNSUPPORTED
    assert classify_inline("mrk", "seg")[0] == "segmented content"


# ---- AC-04: four distinct rejection findings -----------------------------------
@pytest.fixture
def two_codes():
    return protect('<g id="1">a</g> <x id="2"/>')  # tokens ⟦1⟧ ⟦/1⟧ ⟦2/⟧


def test_valid_candidate_accepted(two_codes):
    assert check_candidate("⟦1⟧a⟦/1⟧ ⟦2/⟧", two_codes) == []
    assert check_candidate("⟦2/⟧ ⟦1⟧a⟦/1⟧", two_codes) == []  # movement of whole group is fine


def test_missing_token(two_codes):
    assert checks("⟦1⟧a⟦/1⟧", two_codes) == {"token_missing"}


def test_duplicate_token(two_codes):
    assert checks("⟦1⟧a⟦/1⟧ ⟦2/⟧ ⟦2/⟧", two_codes) == {"token_duplicate"}


def test_unknown_token(two_codes):
    assert checks("⟦1⟧a⟦/1⟧ ⟦2/⟧ ⟦9/⟧", two_codes) == {"token_unknown"}


@pytest.mark.parametrize("bad", ["⟦ 1⟧", "⟦/1/⟧", "⟦x⟧", "stray ⟧", "⟦", "⟦1"])
def test_malformed_token(two_codes, bad):
    assert "token_malformed" in checks(f"⟦1⟧a⟦/1⟧ ⟦2/⟧ {bad}", two_codes)


def test_token_findings_never_echo_candidate_text(two_codes):
    findings = check_candidate("SECRETWORD ⟦1⟧a⟦/1⟧ ⟦ 3 ⟧", two_codes)
    assert findings and all("SECRETWORD" not in f.message for f in findings)


def test_candidate_must_have_text_and_valid_xml_chars(two_codes):
    assert checks("⟦1⟧⟦/1⟧ ⟦2/⟧", two_codes) == {"candidate_empty"}
    assert checks("a\x00b ⟦1⟧⟦/1⟧⟦2/⟧", two_codes) == {"candidate_xml_chars"}


def test_group_nesting_and_order_rules():
    p = protect('<g id="1">a<g id="2">b</g></g>')  # ⟦1⟧a⟦2⟧b⟦/2⟧⟦/1⟧
    assert checks("⟦1⟧a⟦2⟧b⟦/1⟧⟦/2⟧", p) == {"code_nesting"}
    assert checks("⟦/1⟧⟦1⟧a⟦2⟧b⟦/2⟧", p) == {"code_nesting"}
    assert check_candidate("⟦1⟧⟦2⟧b⟦/2⟧a⟦/1⟧", p) == []


def test_pair_must_open_before_close_and_share_group():
    p = protect('<bpt id="1" rid="r">B</bpt>x<ept id="2" rid="r">E</ept>')
    assert checks("⟦/1⟧ x ⟦1⟧", p) == {"code_pairing"}
    q = protect('<g id="1"><bpt id="2" rid="r">B</bpt>x</g><ept id="3" rid="r">E</ept>')
    # source itself is odd (pair spans groups): the structure checker rejects it too
    assert checks("⟦1⟧⟦2⟧x⟦/1⟧⟦/2⟧", q) == {"code_pairing"}


def test_check_structure_direct():
    ev = [CodeEvent("open", "g", "1"), CodeEvent("close", "g", "1"), CodeEvent("close", "ept", "z")]
    assert check_structure(ev)[0].check == "code_pairing"
    assert check_structure([CodeEvent("open", "g", "1")])[0].check == "code_nesting"
    assert check_structure([CodeEvent("open", "bpt", "1")])[0].check == "code_pairing"
    assert check_structure([CodeEvent("open", "bx", "1"), CodeEvent("open", "bx", "1")])


def test_parse_token_shapes():
    assert parse_token("⟦3⟧") == ("open", "3")
    assert parse_token("⟦/3⟧") == ("close", "3")
    assert parse_token("⟦3/⟧") == ("standalone", "3")
    assert parse_token("⟦/3/⟧") is None and parse_token("nope") is None


# ---- AC-03 mechanics: reconstruction preserves identity/native/pairing -----------
FORMS = {
    "g": '<g id="1" ctype="bold">Bold <g id="2">in</g></g> t',
    "x": 'a <x id="1" ctype="lb"/> b',
    "ph": 'v <ph id="1" ctype="x-var">{count}</ph> i',
    "bpt/ept": '<bpt id="1" rid="7" ctype="bold">&lt;b&gt;</bpt>B<ept id="2" rid="7">&lt;/b&gt;</ept>',
    "bx/ex": '<bx id="1" rid="9"/>B<ex id="2" rid="9"/> e',
}


@pytest.mark.parametrize("form", FORMS)
def test_roundtrip_preserves_codes(form):
    src = source(FORMS[form])
    p = protect(FORMS[form])
    target = etree.Element(f"{{{XLIFF_NS}}}target")
    build_target_content(target, p.text.replace("Bold", "Gras"), p)
    assert verify_target_codes(src, target) == []
    assert len(target.xpath(".//*")) == len(src.xpath(".//*"))


def test_reordered_candidate_builds_valid_target():
    src = source('<g id="1">a</g> and <x id="2"/>')
    p = protect('<g id="1">a</g> and <x id="2"/>')
    target = etree.Element(f"{{{XLIFF_NS}}}target")
    build_target_content(target, "⟦2/⟧ et ⟦1⟧a⟦/1⟧", p)
    assert verify_target_codes(src, target) == []
    assert target[0].tag.endswith("x") and target[1].tag.endswith("g")


def test_verify_detects_tampering():
    src = source('<g id="1">a</g><ph id="2">{n}</ph>')
    bad_attr = etree.fromstring(
        f'<target xmlns="{XLIFF_NS}"><g id="1" ctype="x">a</g><ph id="2">{{n}}</ph></target>')
    bad_native = etree.fromstring(
        f'<target xmlns="{XLIFF_NS}"><g id="1">a</g><ph id="2">{{m}}</ph></target>')
    extra = etree.fromstring(f'<target xmlns="{XLIFF_NS}"><g id="1">a</g><ph id="2">{{n}}</ph><b/></target>')
    unclosed = etree.fromstring(
        f'<target xmlns="{XLIFF_NS}"><bpt id="1" rid="r"/></target>')
    for tgt in (bad_attr, bad_native, extra):
        assert verify_target_codes(src, tgt)[0].check == "code_identity"
    assert verify_target_codes(source('<bpt id="1" rid="r"/>'), unclosed)[0].check == "code_pairing"
