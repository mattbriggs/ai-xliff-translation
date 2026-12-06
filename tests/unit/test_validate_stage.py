"""Direct tests of the whole-document validator (REQ-022/023/039/040)."""

from __future__ import annotations

import hashlib

import pytest

from tests.conftest import unit, xliff
from xliff_ai.adapters.xliff_parser import parse_snapshot
from xliff_ai.application.validate import validate_document
from xliff_ai.contracts.job import SchemaProfile
from xliff_ai.domain.preservation import TranslatedRef

SRC = xliff(unit("1", "Hello") + unit("2", "Bye"))
SNAP = parse_snapshot(SRC.encode())
REF = [TranslatedRef("1:f.txt", "1", False)]


def good(target="Bonjour", lang="fr") -> str:
    return SRC.replace('datatype="plaintext">', f'datatype="plaintext" target-language="{lang}">'
                       ).replace("<source>Hello</source>",
                                 f"<source>Hello</source><target>{target}</target>")


def validate(text: str | bytes, **kw):
    data = text if isinstance(text, bytes) else text.encode()
    args = dict(snapshot=SNAP, proposed=data, translated=REF, target_locale="fr",
                schema_profile=SchemaProfile.TRANSITIONAL, extension_namespaces=(),
                block_unvalidated_extensions=False)
    args.update(kw)
    return validate_document(**args)


def status(receipt):
    return {c.name: c.status.value for c in receipt.checks}


def test_valid_candidate_passes_everything_and_digest_is_bound_to_bytes():
    r = validate(good())
    assert r.passed and set(status(r).values()) == {"PASSED"}
    assert r.candidate_sha256 == hashlib.sha256(good().encode()).hexdigest()


def test_malformed_output_fails_fast_and_marks_rest_not_run():
    r = validate(b"<xliff")
    assert not r.passed and status(r)["xml_wellformed"] == "FAILED"
    assert {v for k, v in status(r).items() if k != "xml_wellformed"} == {"NOT_RUN"}
    assert [c.name for c in r.checks][0] == "xml_wellformed"


def test_unit_identity_failure_skips_dependent_checks():
    r = validate(good().replace('id="2"', 'id="3"'))
    s = status(r)
    assert s["unit_identity"] == "FAILED"
    assert s["preservation"] == s["code_relationships"] == "NOT_RUN"
    assert "PRESERVATION_FAILURE" in {f.code for f in r.findings}


def test_duplicate_unit_in_output_fails_identity():
    assert status(validate(good().replace('id="2"', 'id="1"')))["unit_identity"] == "FAILED"


def test_locale_missing_or_wrong_is_a_locale_conflict():
    r = validate(good(lang="de"))
    assert status(r)["locale"] == "FAILED" and "LOCALE_CONFLICT" in {f.code for f in r.findings}
    assert validate(good(lang="FR")).passed  # case-insensitive
    no_lang = good().replace(' target-language="fr"', "")
    assert status(validate(no_lang))["locale"] == "FAILED"


def test_missing_expected_target_is_reported_per_unit():
    r = validate(good().replace("<target>Bonjour</target>", ""))
    bad = [f for f in r.findings if f.unit_id == "1"]
    assert bad and status(r)["code_relationships"] == "FAILED"


def test_schema_errors_capped_and_location_only():
    many = good().replace("<source>Bye</source>", "<source>Bye</source>" + "<bogus/>" * 30)
    r = validate(many)
    errs = [f for f in r.findings if f.code == "SCHEMA_FAILURE"]
    assert status(r)["core_schema"] == "FAILED" and 0 < len(errs) <= 10


@pytest.mark.parametrize("block, severity", [(False, "WARNING"), (True, "ERROR")])
def test_extension_namespaces_are_reported_never_claimed_valid(block, severity):
    r = validate(good(), extension_namespaces=("urn:ext",), block_unvalidated_extensions=block)
    assert status(r)["extension_vocabulary"] == "NOT_VALIDATED"
    assert status(r)["core_schema"] == "PASSED"
    f = [x for x in r.findings if x.code == "EXTENSION_VALIDATION_UNAVAILABLE"][0]
    assert f.severity.value == severity and r.passed is (not block)


def test_validator_does_not_mutate_inputs():
    before = SNAP.raw
    validate(good())
    assert SNAP.raw == before and SNAP.sha256 == hashlib.sha256(before).hexdigest()
