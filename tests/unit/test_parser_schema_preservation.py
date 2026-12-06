"""Secure parsing (REQ-002/003), pinned schemas (REQ-022/023), preservation (REQ-021/039)."""

import json
import shutil

import pytest
from lxml import etree

from tests.conftest import NS, unit, xliff
from xliff_ai.adapters import schema_validator
from xliff_ai.adapters.schema_validator import (
    SchemaIntegrityError,
    validate_core,
    verify_pinned_schemas,
)
from xliff_ai.adapters.xliff_parser import iter_units, location_of, parse_snapshot, parse_tree
from xliff_ai.application.inventory import build_inventory
from xliff_ai.contracts.job import SchemaProfile
from xliff_ai.domain.errors import ReasonCode, RunRejected
from xliff_ai.domain.preservation import TranslatedRef, compare_documents, structural_diff


def test_malformed_xml_rejected():
    with pytest.raises(RunRejected) as exc:
        parse_snapshot(b"<xliff><file></xliff>")
    assert exc.value.code == ReasonCode.INVALID_XML


@pytest.mark.parametrize("raw", [b"", b"not xml"])
def test_empty_and_non_xml_rejected(raw):
    with pytest.raises(RunRejected) as exc:
        parse_snapshot(raw)
    assert exc.value.code == ReasonCode.INVALID_XML


@pytest.mark.parametrize(
    "raw",
    [b'<?xml version="1.0"?><root/>',
     b'<xliff version="2.0" xmlns="urn:oasis:names:tc:xliff:document:2.0"/>',
     f'<xliff version="1.1" xmlns="{NS}"/>'.encode()],
)
def test_non_xliff_12_root_rejected(raw):
    with pytest.raises(RunRejected) as exc:
        parse_snapshot(raw)
    assert exc.value.code == ReasonCode.INVALID_XLIFF


def test_xxe_and_dtd_are_rejected_without_reading_the_file(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-CONTENT")
    evil = (f'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY xxe SYSTEM "file://{secret}">]>'
            f'<xliff version="1.2" xmlns="{NS}"><file original="a" source-language="en" '
            'datatype="plaintext"><body><trans-unit id="1"><source>&xxe;</source></trans-unit>'
            "</body></file></xliff>").encode()
    with pytest.raises(RunRejected) as exc:
        parse_snapshot(evil)
    assert exc.value.code == ReasonCode.INVALID_XML
    assert "TOP-SECRET" not in exc.value.message


def test_external_dtd_and_billion_laughs_rejected():
    ext = (b'<?xml version="1.0"?><!DOCTYPE xliff SYSTEM "http://127.0.0.1:9/x.dtd">'
           + f'<xliff version="1.2" xmlns="{NS}"/>'.encode())
    with pytest.raises(RunRejected):
        parse_snapshot(ext)
    laughs = (b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
              b'<l>&b;&b;</l>')
    with pytest.raises(RunRejected):
        parse_snapshot(laughs)


def test_pinned_schemas_verified_and_tamper_detected(tmp_path, monkeypatch):
    assert set(verify_pinned_schemas()) == {
        "xliff-core-1.2-strict.xsd", "xliff-core-1.2-transitional.xsd", "xml.xsd"}
    copy = tmp_path / "schemas"
    shutil.copytree(schema_validator.SCHEMA_DIR, copy)
    (copy / "xliff-core-1.2-strict.xsd").write_text("tampered")
    monkeypatch.setattr(schema_validator, "SCHEMA_DIR", copy)
    with pytest.raises(SchemaIntegrityError):
        verify_pinned_schemas()
    (copy / "xml.xsd").unlink()
    with pytest.raises(SchemaIntegrityError):
        verify_pinned_schemas()


def test_schema_provenance_records_sources():
    meta = json.loads((schema_validator.SCHEMA_DIR / "PROVENANCE.json").read_text())
    assert all(m["source"].startswith("https://") for m in meta["files"].values())


def test_validate_core_reports_location_not_text():
    bad = etree.fromstring(
        f'<xliff version="1.2" xmlns="{NS}"><file original="a" datatype="plaintext">'
        "<body><trans-unit><source>SECRETWORD</source></trans-unit></body></file></xliff>"
    ).getroottree()
    errors = validate_core(bad, SchemaProfile.TRANSITIONAL)
    assert errors and all("SECRETWORD" not in e for e in errors)


def test_strict_and_transitional_profiles_differ():
    doc = etree.fromstring(xliff(unit("1", "a", extra='<e:n xmlns:e="urn:e">x</e:n>')).encode()).getroottree()
    assert validate_core(doc, SchemaProfile.TRANSITIONAL) == []
    assert validate_core(doc, SchemaProfile.STRICT) != []


def test_schema_has_no_network_dependency(monkeypatch):
    import socket

    def boom(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", boom)
    schema_validator._schema.cache_clear()
    doc = etree.fromstring(xliff(unit("1", "a")).encode()).getroottree()
    assert validate_core(doc, SchemaProfile.STRICT) == []


# --------------------------------------------------------------------------- preservation
BASE = xliff(unit("1", "Hello", extra="<note>n</note>") + "\n" + unit("2", "Bye"),
             root_attrs=' xmlns:e="urn:e"')


def pair(output_text: str, ref=True):
    snap = parse_snapshot(BASE.encode())
    out = parse_tree(output_text.encode())
    refs = [TranslatedRef("1:f.txt", "1", False)] if ref else []
    return compare_documents(snap.tree, out, refs)


def with_target(text: str, lang=' target-language="fr"') -> str:
    return BASE.replace('datatype="plaintext">', f'datatype="plaintext"{lang}>').replace(
        "<source>Hello</source>", f"<source>Hello</source><target>{text}</target>")


def test_authorized_changes_are_preserved():
    assert pair(with_target("Bonjour")) == []


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda s: s.replace("<source>Hello</source>", "<source>Hullo</source>"), "text differs"),
        (lambda s: s.replace("<note>n</note>", "<note>m</note>"), "text differs"),
        (lambda s: s.replace('id="2"', 'id="2" approved="yes"'), "attributes differ"),
        (lambda s: s.replace("<note>n</note>", "<note>n</note><note>extra</note>"), "child count"),
        (lambda s: s.replace("</body>", "<!-- new --></body>"), "child count"),
        (lambda s: s.replace('datatype="plaintext"', 'datatype="html"'), "attributes differ"),
    ],
)
def test_unauthorized_changes_detected(mutate, needle):
    diffs = pair(mutate(with_target("Bonjour")))
    assert diffs and any(needle in d for d in diffs)
    assert not any("Bonjour" in d for d in diffs)  # locations only


def test_changed_existing_target_language_and_missing_language_detected():
    snap = parse_snapshot(BASE.replace('datatype="plaintext"', 'datatype="plaintext" target-language="de"').encode())
    out = parse_tree(with_target("x", ' target-language="fr"').encode())
    assert any("changed" in d for d in compare_documents(snap.tree, out, [TranslatedRef("1:f.txt", "1", False)]))
    out2 = parse_tree(with_target("x", "").encode())
    assert any("missing" in d for d in compare_documents(parse_snapshot(BASE.encode()).tree, out2,
                                                         [TranslatedRef("1:f.txt", "1", False)]))


def test_unit_or_file_identity_changes_detected():
    assert pair(with_target("x").replace('id="2"', 'id="9"'))[0].startswith("trans-unit identities")
    assert "file set" in pair(with_target("x").replace('original="f.txt"', 'original="g.txt"'))[0]


def test_missing_and_overwritten_target_detected():
    assert any("missing" in d for d in pair(BASE))
    existing = BASE.replace("<source>Hello</source>", "<source>Hello</source><target>old</target>")
    snap = parse_snapshot(existing.encode())
    out = parse_tree(existing.replace("old", "new").replace(
        'datatype="plaintext">', 'datatype="plaintext" target-language="fr">').encode())
    assert any("overwritten" in d for d in compare_documents(
        snap.tree, out, [TranslatedRef("1:f.txt", "1", False)]))


def test_comments_pis_and_doc_level_nodes_are_compared():
    a = parse_snapshot(b'<!--c--><?p x?>' + BASE.encode().split(b"?>", 1)[1])
    b = parse_tree(b'<!--d--><?p x?>' + with_target("x").encode().split(b"?>", 1)[1])
    diffs = compare_documents(a.tree, b, [TranslatedRef("1:f.txt", "1", False)])
    assert any("document-level" in d for d in diffs)
    c1 = etree.fromstring("<a><!--x--><?p y?></a>")
    c2 = etree.fromstring("<a><!--z--><?p y?></a>")
    assert structural_diff(c1, c2) == ["(non-element node): comment content differs"]
    assert structural_diff(etree.fromstring("<a><!--x--></a>"), etree.fromstring("<a><b/></a>"))


def test_prefix_changes_are_not_differences_but_namespace_changes_are():
    assert structural_diff(etree.fromstring('<a xmlns:p="u"><p:b/></a>'),
                           etree.fromstring('<a xmlns:q="u"><q:b/></a>')) == []
    assert structural_diff(etree.fromstring('<a xmlns:p="u"><p:b/></a>'),
                           etree.fromstring('<a xmlns:p="v"><p:b/></a>'))


def test_difference_list_is_capped():
    many = "".join(unit(str(i), "x") for i in range(40))
    a = parse_snapshot(xliff(many).encode()).tree
    b = parse_tree(xliff(many).replace("<source>x", "<source>y").encode())
    diffs = compare_documents(a, b, [])
    assert diffs[-1].startswith("... and")


def test_reused_empty_target_projection():
    src = xliff(unit("1", "Hello", extra="<target/>"))
    out = xliff(unit("1", "Hello", extra="<target>Bonjour</target>")).replace(
        'datatype="plaintext">', 'datatype="plaintext" target-language="fr">')
    diffs = compare_documents(parse_snapshot(src.encode()).tree, parse_tree(out.encode()),
                              [TranslatedRef("1:f.txt", "1", True)])
    assert diffs == []


def test_inventory_locations_and_units():
    snap = parse_snapshot(BASE.encode())
    inv = build_inventory(snap.tree)
    assert [u.unit_id for u in inv.inventory.units] == ["1", "2"]
    assert location_of(list(iter_units(snap.tree))[0][2]) == "/xliff/file[1]/body[1]/trans-unit[1]"
