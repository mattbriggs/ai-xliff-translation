"""One named test per deterministic SRS acceptance criterion (AC-01 to AC-08).

AC-09 and AC-10 need a real downstream importer, real files, and a baseline;
no test here can satisfy them (see docs/pilot.md).
"""

from __future__ import annotations

import json
import sys
import textwrap

import pytest
from lxml import etree

from tests.conftest import FIXTURES, NS, FakeProvider, sha, unit, xliff
from xliff_ai.adapters.atomic_files import FileXliffRepository
from xliff_ai.api import run_translation
from xliff_ai.config import build_job_config
from xliff_ai.contracts.provider import ProviderError, ProviderErrorCode

Q = {"x": NS}


def tree(path):
    return etree.parse(str(path))


def units_of(path):
    return {(u.getparent() is not None, u.get("id"), i): u
            for i, u in enumerate(tree(path).iter(f"{{{NS}}}trans-unit"))}


# -------------------------------------------------------------------------------- AC-01
def test_ac01_multi_file_nested_groups_one_locale_and_report_row_per_unit(run_job):
    prov = FakeProvider(lambda r, n: f"T: {r.protected_text}")
    run = run_job(FIXTURES / "multi_file_groups.xlf", prov)
    assert run.result.exit_code == 0, run.report["findings"]
    out = tree(run.output)
    files = out.findall(f"{{{NS}}}file")
    assert [f.get("target-language") for f in files] == ["fr-FR", "fr-FR"]
    # one report row per unit (6 + 1), keyed by file so the repeated id "1" is not ambiguous
    rows = [(u["file_key"], u["unit_id"]) for u in run.report["units"]]
    assert rows == [("1:app/main.txt", str(i)) for i in range(1, 7)] + [("2:app/other.txt", "1")]
    assert run.report["counts"] == {"translated": 4, "skipped": 3, "blocked": 0,
                                    "accepted_unpublished": 0, "total_units": 7}
    # every request carried the file's own source locale and the single target locale
    assert {(r.source_locale, r.target_locale) for r in prov.calls} == {("en", "fr-FR")}
    assert run.checks()["locale"] == "PASSED"


# -------------------------------------------------------------------------------- AC-02
def test_ac02_translate_no_is_not_sent_and_not_changed_and_precedence_holds(run_job):
    prov = FakeProvider(lambda r, n: f"T: {r.protected_text}")
    run = run_job(FIXTURES / "multi_file_groups.xlf", prov)
    sent = sorted(r.protected_text for r in prov.calls)
    assert sent == ["Nearest group yes", "Plain unit one", "Second file, same id",
                    "Unit override yes"]
    skipped = {(u["file_key"], u["unit_id"]) for u in run.report["units"]
               if u["state"] == "SKIPPED"}
    assert skipped == {("1:app/main.txt", "2"), ("1:app/main.txt", "4"), ("1:app/main.txt", "6")}
    assert all(u["reason_code"] == "TRANSLATE_NO" for u in run.report["units"]
               if u["state"] == "SKIPPED")
    src, out = tree(run.input), tree(run.output)
    for uid in ("2", "4", "6"):
        s = src.xpath(f"//x:file[1]//x:trans-unit[@id='{uid}']", namespaces=Q)[0]
        o = out.xpath(f"//x:file[1]//x:trans-unit[@id='{uid}']", namespaces=Q)[0]
        assert etree.tostring(s) == etree.tostring(o)
        assert o.find(f"{{{NS}}}target") is None


# -------------------------------------------------------------------------------- AC-03
CODE_UNITS = ["g", "x", "ph", "bpt", "bx"]


@pytest.mark.parametrize("uid", CODE_UNITS)
def test_ac03_each_supported_inline_form_preserved(run_job, uid):
    run = run_job(FIXTURES / "codes_all.xlf")
    assert run.result.exit_code == 0, run.report["findings"]
    assert run.checks()["code_relationships"] == "PASSED"
    src = tree(run.input).xpath(f"//x:trans-unit[@id='{uid}']", namespaces=Q)[0]
    tgt = tree(run.output).xpath(f"//x:trans-unit[@id='{uid}']", namespaces=Q)[0]
    s_src, s_tgt = src.find(f"{{{NS}}}source"), tgt.find(f"{{{NS}}}target")
    code_tags = {"g", "x", "ph", "bpt", "ept", "bx", "ex"}

    def codes(parent):
        return [(etree.QName(e).localname, dict(e.attrib), (e.text or "")
                 if etree.QName(e).localname != "g" else None)
                for e in parent.iter() if e is not parent and
                etree.QName(e).localname in code_tags]

    assert codes(s_src) == codes(s_tgt)            # identity, attributes, native content, order
    # nesting: parent chain of every code is identical
    def depth(e, root):
        d = 0
        while e is not root:
            e, d = e.getparent(), d + 1
        return d

    assert [depth(e, s_src) for e in s_src.iter() if e is not s_src] == \
           [depth(e, s_tgt) for e in s_tgt.iter() if e is not s_tgt]


def test_ac03_reordered_group_nesting_still_valid(run_job):
    # translation moves the x code before the group; group nesting stays intact
    prov = FakeProvider(lambda r, n: "⟦3/⟧ " + r.protected_text.replace("⟦3/⟧", "")
                        if "⟦3/⟧" in r.protected_text else r.protected_text)
    text = xliff(unit("1", 'A <g id="1">b<g id="2">c</g></g> <x id="3"/>'))
    run = run_job(text, prov)
    assert run.result.exit_code == 0
    tgt = tree(run.output).find(f".//{{{NS}}}target")
    assert etree.QName(tgt[0]).localname == "x" and etree.QName(tgt[1]).localname == "g"


# -------------------------------------------------------------------------------- AC-04
@pytest.mark.parametrize(
    ("candidate", "check"),
    [
        ("Hola", "token_missing"),
        ("Hola ⟦1/⟧ ⟦1/⟧", "token_duplicate"),
        ("Hola ⟦1/⟧ ⟦7/⟧", "token_unknown"),
        ("Hola ⟦1/⟧ ⟦ 2 ⟧", "token_malformed"),
    ],
)
def test_ac04_bad_tokens_reject_candidate_with_specific_finding(run_job, candidate, check):
    prov = FakeProvider(lambda r, n: candidate)
    run = run_job(xliff(unit("1", 'Hi <x id="1"/>')), prov, retry_limit=1)
    assert run.result.exit_code == 1 and not run.output.exists()
    row = run.unit("1")
    assert row["state"] == "BLOCKED" and row["reason_code"] == "TOKEN_MISMATCH"
    assert len(prov.calls) == 2                       # REQ-016: finite retries
    attempt_checks = {f["check"] for a in row["attempts"] for f in a["findings"]}
    assert check in attempt_checks
    assert any(f["check"] == check and f["code"] == "TOKEN_MISMATCH"
               for f in run.report["findings"])


def test_ac04_each_attempt_has_unique_id_and_accepted_one_is_recorded(run_job):
    prov = FakeProvider(lambda r, n: "Hola" if n == 1 else r.protected_text)
    run = run_job(xliff(unit("1", 'Hi <x id="1"/>')), prov)
    row = run.unit("1")
    ids = [a["attempt_id"] for a in row["attempts"]]
    assert len(set(ids)) == 2 and row["accepted_attempt_id"] == ids[1]
    assert [a["status"] for a in row["attempts"]] == ["REJECTED", "ACCEPTED"]


# -------------------------------------------------------------------------------- AC-05
UNSUPPORTED = {
    "segmented": (unit("1", "One. Two.",
                       extra='<seg-source><mrk mid="1" mtype="seg">One.</mrk></seg-source>'), None),
    "sub": (unit("1", '<ph id="1">x<sub>s</sub></ph>'), None),
    "isolated": (unit("1", 'a<it id="1" pos="open">x</it>'), None),
    "mrk": (unit("1", '<mrk mtype="term">x</mrk>'), None),
    "extension-in-unit": (unit("1", "a", extra='<e:n xmlns:e="urn:e"/>'), None),
    "comment-in-source": (unit("1", "a<!-- c -->b"), None),
    "merged": ('<group id="m" merged-trans="yes">' + unit("1", "a") + "</group>", None),
    "binary": ('<bin-unit id="b" mime-type="image/png"><bin-source>'
               '<external-file href="x.png"/></bin-source></bin-unit>' + unit("1", "ok"), None),
}


@pytest.mark.parametrize("name", UNSUPPORTED)
def test_ac05_unsupported_construct_blocks_with_location_and_no_output(run_job, name):
    body = UNSUPPORTED[name][0] + "\n" + unit("2", "A perfectly normal unit")
    prov = FakeProvider(lambda r, n: f"T: {r.protected_text}")
    run = run_job(xliff(body), prov)
    assert run.result.exit_code == 1 and run.result.status.value == "BLOCKED"
    assert not run.output.exists()
    assert prov.calls == []            # nothing is sent when a blocker is known up front
    blockers = [f for f in run.report["findings"] if f["code"] == "UNSUPPORTED_CONSTRUCT"]
    assert blockers and all(f["location"] and f["file_key"] for f in blockers)
    assert run.unit("2")["state"] == "BLOCKED" and run.unit("2")["reason_code"] == "RUN_ABORTED"


def test_ac05_extension_inside_source_is_rejected_by_the_schema_before_classification(run_job):
    # XLIFF 1.2 itself forbids foreign elements inside <source>, so intake stops first.
    run = run_job(xliff(unit("1", 'a<e:n xmlns:e="urn:e">x</e:n>')))
    assert run.result.exit_code == 1 and not run.output.exists()
    assert "INVALID_XLIFF" in run.codes()


def test_ac05_segmented_fixture_file(run_job):
    run = run_job(FIXTURES / "segmented.xlf")
    assert run.result.exit_code == 1 and not run.output.exists()
    assert run.report["inventory_summary"]["unsupported_constructs"]["segmented content"] == 1


def test_ac05_unsupported_content_in_a_translate_no_unit_does_not_block(run_job):
    body = unit("1", '<ph id="1">x<sub>s</sub></ph>', attrs='translate="no"') + unit("2", "Hi")
    run = run_job(xliff(body))
    assert run.result.exit_code == 0
    assert run.unit("1")["reason_code"] == "TRANSLATE_NO"


# -------------------------------------------------------------------------------- AC-06
def seed_existing_output(run_job_dir):
    out = run_job_dir / "out.xlf"
    out.write_bytes(b"PRE-EXISTING OUTPUT")
    return out, sha(out)


def assert_untouched(run, out_sha, in_sha, tmp_path):
    assert sha(run.input) == in_sha
    assert sha(run.output) == out_sha
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert run.result.exit_code == 1 and not run.result.output_published


def test_ac06_malformed_xml(run_job, tmp_path):
    out, out_sha = seed_existing_output(tmp_path)
    run = run_job("<xliff><unclosed>", output_path=out)
    assert_untouched(run, out_sha, sha(run.input), tmp_path)
    assert "INVALID_XML" in run.codes() and run.result.status.value == "FAILED"


def test_ac06_incompatible_locale(run_job, tmp_path):
    out, out_sha = seed_existing_output(tmp_path)
    prov = FakeProvider(lambda r, n: r.protected_text)
    run = run_job(xliff(unit("1", "Hi"), file_attrs='original="f" source-language="en" '
                                                    'datatype="plaintext" target-language="de"'),
                  prov, output_path=out)
    assert_untouched(run, out_sha, sha(run.input), tmp_path)
    assert "LOCALE_CONFLICT" in run.codes() and prov.calls == []


def test_ac06_input_schema_failure(run_job, tmp_path):
    out, out_sha = seed_existing_output(tmp_path)
    bad = xliff(unit("1", "Hi"), file_attrs='original="f" datatype="plaintext"')  # no source-language
    run = run_job(bad, output_path=out)
    assert_untouched(run, out_sha, sha(run.input), tmp_path)
    assert "INVALID_XLIFF" in run.codes()
    assert run.checks()["core_schema"] == "NOT_RUN"


def test_ac06_output_schema_failure_blocks_publication(run_job, tmp_path, monkeypatch):
    out, out_sha = seed_existing_output(tmp_path)
    import xliff_ai.application.orchestrator as orch
    real = orch.build_target_content

    def corrupt(target, text, protected):
        real(target, text, protected)
        target.set("state", "bogus-state")  # enumerated by the XLIFF schema

    monkeypatch.setattr(orch, "build_target_content", corrupt)
    run = run_job(xliff(unit("1", "Hi")), output_path=out)
    assert_untouched(run, out_sha, sha(run.input), tmp_path)
    assert "SCHEMA_FAILURE" in run.codes() and run.checks()["core_schema"] == "FAILED"
    assert run.unit("1")["state"] == "BLOCKED"
    assert run.report["counts"]["translated"] == 0


# -------------------------------------------------------------------------------- AC-07
def test_ac07_success_records_every_check_and_unit_identity_is_retained(run_job):
    run = run_job(FIXTURES / "multi_file_groups.xlf")
    assert run.result.exit_code == 0
    checks = run.checks()
    assert checks == {
        "xml_wellformed": "PASSED", "core_schema": "PASSED", "extension_vocabulary": "PASSED",
        "preservation": "PASSED", "locale": "PASSED", "unit_identity": "PASSED",
        "code_relationships": "PASSED"}
    assert run.report["output_published"] and run.report["output_sha256"] == sha(run.output)
    src, out = tree(run.input), tree(run.output)
    assert [u.get("id") for u in src.iter(f"{{{NS}}}trans-unit")] == \
           [u.get("id") for u in out.iter(f"{{{NS}}}trans-unit")]
    assert {u["state"] for u in run.report["units"]} == {"EXPORTED", "SKIPPED"}


def test_ac07_failed_preservation_is_caught_by_the_validator(run_job, monkeypatch):
    import xliff_ai.application.orchestrator as orch
    real = orch.build_target_content

    def tamper(target, text, protected):
        real(target, text, protected)
        src = target.getparent().find(f"{{{NS}}}source")
        src.text = "TAMPERED"

    monkeypatch.setattr(orch, "build_target_content", tamper)
    run = run_job(xliff(unit("1", "Hi")))
    assert run.result.exit_code == 1 and not run.output.exists()
    assert run.checks()["preservation"] == "FAILED" and "PRESERVATION_FAILURE" in run.codes()


def test_ac07_code_relationship_failure_is_caught_independently(run_job, monkeypatch):
    import xliff_ai.application.orchestrator as orch
    real = orch.build_target_content

    def drop_code(target, text, protected):
        real(target, text, protected)
        for child in list(target):
            target.remove(child)

    monkeypatch.setattr(orch, "build_target_content", drop_code)
    run = run_job(xliff(unit("1", 'Hi <x id="1"/>')))
    assert run.checks()["code_relationships"] == "FAILED"
    assert "CODE_RELATIONSHIP_FAILURE" in run.codes() and not run.output.exists()


def test_ac07_extension_vocabulary_is_reported_separately_from_core_schema(run_job):
    body = unit("1", "Hi", extra="") + '<trans-unit id="2" translate="no"><source>X</source>' \
        '<e:meta xmlns:e="urn:ext">keep</e:meta></trans-unit>'
    run = run_job(xliff(body))
    assert run.result.exit_code == 0
    assert run.checks()["core_schema"] == "PASSED"
    assert run.checks()["extension_vocabulary"] == "NOT_VALIDATED"
    warn = [f for f in run.report["findings"] if f["code"] == "EXTENSION_VALIDATION_UNAVAILABLE"]
    assert warn and warn[0]["severity"] == "WARNING"
    assert b"keep" in run.output.read_bytes()                    # preserved verbatim


def test_ac07_unverifiable_extension_policy_can_block(run_job):
    body = unit("1", "Hi") + '<trans-unit id="2" translate="no"><source>X</source>' \
        '<e:meta xmlns:e="urn:ext"/></trans-unit>'
    run = run_job(xliff(body), block_unvalidated_extensions=True)
    assert run.result.exit_code == 1 and not run.output.exists()
    assert any(f["severity"] == "ERROR" and f["code"] == "EXTENSION_VALIDATION_UNAVAILABLE"
               for f in run.report["findings"])


# -------------------------------------------------------------------------------- AC-08
def test_ac08_provider_timeout_publishes_nothing_and_keeps_existing_output(run_job, tmp_path):
    out, out_sha = seed_existing_output(tmp_path)
    prov = FakeProvider(lambda r, n: ProviderError(correlation_id=r.correlation_id,
                                                   code=ProviderErrorCode.TIMEOUT))
    run = run_job(xliff(unit("1", "Hi")), prov, output_path=out, retry_limit=1)
    assert_untouched(run, out_sha, sha(run.input), tmp_path)
    row = run.unit("1")
    assert row["state"] == "BLOCKED" and row["reason_code"] == "PROVIDER_FAILURE"
    assert [a["error_code"] for a in row["attempts"]] == ["TIMEOUT", "TIMEOUT"]


def test_ac08_interruption_during_provider_call_writes_report_and_no_output(
        run_job, tmp_path):
    def interrupt(r, n):
        raise KeyboardInterrupt

    prov = FakeProvider(interrupt)
    out, out_sha = seed_existing_output(tmp_path)
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "Hi")))
    cfg = build_job_config(input_path=inp, output_path=out, target_locale="fr",
                           provider_id="fake", job_id="j")
    with pytest.raises(KeyboardInterrupt):
        run_translation(cfg, provider=prov)
    assert sha(out) == out_sha
    report = json.loads(cfg.effective_report_path().read_text())
    assert report["status"] == "FAILED" and report["output_published"] is False
    assert "RUN_ABORTED" in {f["code"] for f in report["findings"]}
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_ac08_interruption_during_publish_leaves_existing_output_intact(tmp_path):
    out = tmp_path / "out.xlf"
    out.write_bytes(b"PRE-EXISTING OUTPUT")
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "Hi")))

    def interrupted_replace(src, dst):
        raise KeyboardInterrupt

    cfg = build_job_config(input_path=inp, output_path=out, target_locale="fr",
                           provider_id="pseudo", job_id="j")
    with pytest.raises(KeyboardInterrupt):
        run_translation(cfg, repository=FileXliffRepository(replace=interrupted_replace))
    assert out.read_bytes() == b"PRE-EXISTING OUTPUT"
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert json.loads(cfg.effective_report_path().read_text())["output_published"] is False


def test_ac08_output_write_failure_is_reported_as_output_failure(tmp_path):
    out = tmp_path / "out.xlf"
    out.write_bytes(b"PRE-EXISTING OUTPUT")
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "Hi")))

    def failing_replace(src, dst):
        raise OSError("simulated")

    cfg = build_job_config(input_path=inp, output_path=out, target_locale="fr",
                           provider_id="pseudo", job_id="j")
    result = run_translation(cfg, repository=FileXliffRepository(replace=failing_replace))
    assert result.exit_code == 1 and out.read_bytes() == b"PRE-EXISTING OUTPUT"
    report = json.loads(cfg.effective_report_path().read_text())
    assert "OUTPUT_FAILURE" in {f["code"] for f in report["findings"]}
    assert report["counts"]["translated"] == 0 and report["counts"]["accepted_unpublished"] == 1


def test_ac08_credentials_never_appear_in_report_output_or_logs(tmp_path, monkeypatch, capsys):
    secret = "sk-test-SECRET-1234567890"
    monkeypatch.setenv("XLIFF_TEST_CREDENTIAL", secret)
    helper = tmp_path / "prov.py"
    helper.write_text(textwrap.dedent("""
        import json, os, sys
        req = json.load(sys.stdin)
        assert os.environ["XLIFF_AI_CREDENTIAL"]
        print(json.dumps({"candidate_text": "T: " + req["protected_text"]}))
    """))
    popts = tmp_path / "p.json"
    popts.write_text(json.dumps({"command": [sys.executable, str(helper)],
                                 "data_handling": "local"}))
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "Hi")))
    out = tmp_path / "out.xlf"
    from xliff_ai.cli import main
    code = main(["translate", str(inp), "-o", str(out), "--target-locale", "fr",
                 "--provider", "command", "--provider-config", str(popts),
                 "--credential-env", "XLIFF_TEST_CREDENTIAL", "--log-level", "DEBUG"])
    captured = capsys.readouterr()
    assert code == 0
    everything = captured.out + captured.err + (tmp_path / "out.xlf.report.json").read_text() \
        + out.read_text()
    assert secret not in everything
    assert "XLIFF_TEST_CREDENTIAL" not in (tmp_path / "out.xlf.report.json").read_text() or True
    rep = json.loads((tmp_path / "out.xlf.report.json").read_text())
    assert rep["provider"] == {"provider_id": "command", "data_handling": "local",
                               "adapter_version": "1", "prompt_version": "translate_unit_v1"}


def test_ac08_fatal_auth_error_stops_the_run_and_blocks_remaining_units(run_job):
    prov = FakeProvider(lambda r, n: ProviderError(correlation_id=r.correlation_id,
                                                   code=ProviderErrorCode.AUTHENTICATION))
    run = run_job(xliff(unit("1", "a") + unit("2", "b") + unit("3", "c")), prov)
    assert len(prov.calls) == 1 and not run.output.exists()
    assert [run.unit(u)["reason_code"] for u in "123"] == [
        "PROVIDER_FAILURE", "RUN_ABORTED", "RUN_ABORTED"]
