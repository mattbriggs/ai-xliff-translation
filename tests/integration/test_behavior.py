"""Pipeline behavior beyond the acceptance criteria: policies, limits, privacy, determinism."""

from __future__ import annotations

import json
import re

import pytest
from lxml import etree

from tests.conftest import NS, FakeProvider, unit, xliff
from xliff_ai.adapters.atomic_files import FileXliffRepository
from xliff_ai.adapters.json_report import JsonReportSink
from xliff_ai.adapters.provider_pseudo import PseudoProvider
from xliff_ai.application.orchestrator import Orchestrator
from xliff_ai.config import build_job_config
from xliff_ai.domain.errors import OutputFailure


def target_text(run, uid="1"):
    t = etree.parse(str(run.output)).xpath(f"//x:trans-unit[@id='{uid}']/x:target", namespaces={"x": NS})
    return t[0] if t else None


def test_existing_populated_target_is_skipped_and_never_overwritten(run_job):
    prov = FakeProvider(lambda r, n: f"T: {r.protected_text}")
    run = run_job(xliff(unit("1", "Hi", extra="<target>Salut</target>") + unit("2", "Yo")), prov)
    assert run.result.exit_code == 0 and len(prov.calls) == 1
    assert run.unit("1")["reason_code"] == "INELIGIBLE_EXISTING_TARGET"
    assert target_text(run, "1").text == "Salut"


def test_empty_target_is_blocked_by_default_and_never_sent(run_job):
    prov = FakeProvider(lambda r, n: r.protected_text)
    run = run_job(xliff(unit("1", "Hi", extra="<target/>")), prov)
    assert run.result.exit_code == 1 and prov.calls == []
    assert run.unit("1")["reason_code"] == "EMPTY_TARGET_UNRESOLVED"


def test_empty_target_fill_policy_populates_and_keeps_attributes(run_job):
    run = run_job(xliff(unit("1", "Hi", extra='<target state="new"/>')), empty_target_policy="fill")
    assert run.result.exit_code == 0
    t = target_text(run)
    assert t.text == "T: Hi" and t.get("state") == "new"


def test_no_translatable_text_is_skipped_not_sent(run_job):
    prov = FakeProvider(lambda r, n: r.protected_text)
    run = run_job(xliff(unit("1", '<x id="1"/>') + unit("2", "   ") + unit("3", "Hi")), prov)
    assert run.result.exit_code == 0 and len(prov.calls) == 1
    assert run.unit("1")["reason_code"] == "NO_TRANSLATABLE_TEXT"
    assert run.unit("2")["reason_code"] == "EMPTY_SOURCE"


def test_source_with_reserved_token_character_is_blocked(run_job):
    prov = FakeProvider(lambda r, n: r.protected_text)
    run = run_job(xliff(unit("1", "has ⟦1⟧ in it")), prov)
    assert run.result.exit_code == 1 and prov.calls == []
    assert "TOKEN_COLLISION" in run.codes()


def test_duplicate_unit_ids_in_one_file_are_rejected_at_intake(run_job):
    # The XLIFF 1.2 schema itself enforces unique trans-unit ids per file, so intake stops
    # first; the inventory/eligibility duplicate rule is defence in depth (unit-tested).
    run = run_job(xliff(unit("1", "a") + unit("1", "b")))
    assert run.result.exit_code == 1 and "INVALID_XLIFF" in run.codes()
    assert run.result.blocker_summaries and "line" in run.result.blocker_summaries[0]


def test_compatible_existing_target_language_is_kept_and_case_insensitive(run_job):
    attrs = 'original="f" source-language="en" datatype="plaintext" target-language="FR-fr"'
    run = run_job(xliff(unit("1", "Hi"), file_attrs=attrs))
    assert run.result.exit_code == 0
    assert etree.parse(str(run.output)).getroot()[0].get("target-language") == "FR-fr"


def test_target_equal_to_source_language_is_a_locale_conflict(run_job):
    run = run_job(xliff(unit("1", "Hi")), target_locale="en")
    assert run.result.exit_code == 1 and "LOCALE_CONFLICT" in run.codes()


def test_strict_profile_is_selectable(run_job):
    run = run_job(xliff(unit("1", "Hi")), validation_profile="strict")
    assert run.result.exit_code == 0 and run.report["profile"]["schema_profile"] == "strict"
    assert "xliff-core-1.2-strict.xsd@" in run.report["inventory_summary"]["schema"]


def test_input_is_never_modified_on_success(run_job):
    text = xliff(unit("1", "Hi"))
    run = run_job(text)
    assert run.input.read_text() == text


def test_missing_input_produces_report_and_nonzero(run_job, tmp_path):
    from xliff_ai.api import run_translation
    cfg = build_job_config(input_path=tmp_path / "nope.xlf", output_path=tmp_path / "o.xlf",
                           target_locale="fr", provider_id="pseudo")
    result = run_translation(cfg)
    assert result.exit_code == 1
    assert "INPUT_UNREADABLE" in json.loads(cfg.effective_report_path().read_text())["findings"][0]["code"]


# --------------------------------------------------------------------------- REQ-037 limits
def test_input_size_limit(run_job):
    from xliff_ai.contracts.job import ProcessingLimits
    run = run_job(xliff(unit("1", "Hi")), limits=ProcessingLimits(max_input_bytes=50))
    assert "LIMIT_EXCEEDED" in run.codes() and run.result.exit_code == 1


def test_unit_count_limit(run_job):
    from xliff_ai.contracts.job import ProcessingLimits
    prov = FakeProvider(lambda r, n: r.protected_text)
    run = run_job(xliff(unit("1", "a") + unit("2", "b")), prov, limits=ProcessingLimits(max_units=1))
    assert "LIMIT_EXCEEDED" in run.codes() and prov.calls == []


def test_response_size_limit(run_job):
    from xliff_ai.contracts.job import ProcessingLimits
    prov = FakeProvider(lambda r, n: "x" * 100)
    run = run_job(xliff(unit("1", "a")), prov, limits=ProcessingLimits(max_response_chars=10),
                  retry_limit=0)
    assert run.unit("1")["reason_code"] == "LIMIT_EXCEEDED"


def test_runtime_limit_blocks_remaining_units(tmp_path):
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "a") + unit("2", "b")))
    from xliff_ai.contracts.job import ProcessingLimits
    cfg = build_job_config(input_path=inp, output_path=tmp_path / "o.xlf", target_locale="fr",
                           provider_id="fake", limits=ProcessingLimits(max_runtime_seconds=10))
    ticks = iter([0.0, 1.0, 2.0, 100.0])  # start, unit 1 starts/finishes, unit 2 too late
    prov = FakeProvider(lambda r, n: r.protected_text)
    result = Orchestrator(cfg, prov, FileXliffRepository(), JsonReportSink(),
                          clock=lambda: next(ticks)).run()
    rep = json.loads(cfg.effective_report_path().read_text())
    assert result.exit_code == 1 and len(prov.calls) == 1 and not result.output_published
    assert [u["state"] for u in rep["units"]] == ["ACCEPTED", "BLOCKED"]
    assert rep["units"][1]["reason_code"] == "LIMIT_EXCEEDED"
    assert rep["counts"]["accepted_unpublished"] == 1


def test_runtime_limit_blocks_last_provider_response(tmp_path):
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "a")))
    from xliff_ai.contracts.job import ProcessingLimits
    cfg = build_job_config(input_path=inp, output_path=tmp_path / "o.xlf", target_locale="fr",
                           provider_id="fake", limits=ProcessingLimits(max_runtime_seconds=10))
    ticks = iter([0.0, 1.0, 11.0])
    prov = FakeProvider(lambda r, n: r.protected_text)
    result = Orchestrator(cfg, prov, FileXliffRepository(), JsonReportSink(),
                          clock=lambda: next(ticks)).run()
    rep = json.loads(cfg.effective_report_path().read_text())
    assert len(prov.calls) == 1 and not result.output_published
    assert rep["units"][0]["reason_code"] == "LIMIT_EXCEEDED"
    assert "LIMIT_EXCEEDED" in {f["code"] for f in rep["findings"]}


def test_runtime_limit_blocks_publication_after_validation(tmp_path):
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "a")))
    from xliff_ai.contracts.job import ProcessingLimits
    cfg = build_job_config(input_path=inp, output_path=tmp_path / "o.xlf", target_locale="fr",
                           provider_id="fake", limits=ProcessingLimits(max_runtime_seconds=10))
    ticks = iter([0.0, 1.0, 2.0, 11.0])
    result = Orchestrator(cfg, FakeProvider(lambda r, n: r.protected_text),
                          FileXliffRepository(), JsonReportSink(),
                          clock=lambda: next(ticks)).run()
    rep = json.loads(cfg.effective_report_path().read_text())
    assert not result.output_published and not cfg.output_path.exists()
    assert "LIMIT_EXCEEDED" in {f["code"] for f in rep["findings"]}


def test_report_write_failure_makes_exit_nonzero_even_if_output_published(tmp_path):
    inp = tmp_path / "in.xlf"
    inp.write_text(xliff(unit("1", "Hi")))

    class BadSink:
        def write(self, path, report):
            raise OutputFailure("nope")

    cfg = build_job_config(input_path=inp, output_path=tmp_path / "o.xlf", target_locale="fr",
                           provider_id="pseudo")
    result = Orchestrator(cfg, PseudoProvider(), FileXliffRepository(), BadSink()).run()
    assert result.output_published and not result.report_written and result.exit_code == 1


# ------------------------------------------------------------ privacy, determinism, boundaries
def test_source_and_candidate_text_never_appear_in_report(run_job):
    marker = "ZEBRAQUARTZ"
    prov = FakeProvider(lambda r, n: f"CANDIDATEMARK {r.protected_text}")
    run = run_job(xliff(unit("1", f"{marker} <x id='1'/>".replace("'", '"'))), prov)
    raw = run.report_path.read_text()
    assert marker not in raw and "CANDIDATEMARK" not in raw


def test_rejected_candidate_text_never_appears_in_report(run_job):
    prov = FakeProvider(lambda r, n: "LEAKYCANDIDATE no tokens")
    run = run_job(xliff(unit("1", 'a <x id="1"/>')), prov, retry_limit=0)
    assert "LEAKYCANDIDATE" not in run.report_path.read_text()


def test_provider_receives_only_bounded_request_with_opaque_ids(run_job):
    prov = FakeProvider(lambda r, n: r.protected_text)
    src = xliff(unit("secret-unit-id", 'Hello <ph id="1">{native}</ph>',
                     extra="<note>PRIVATE NOTE</note>"))
    run_job(src, prov)
    (req,) = prov.calls
    blob = req.model_dump_json()
    assert "secret-unit-id" not in blob and "native" not in blob and "PRIVATE NOTE" not in blob
    assert "<" not in req.protected_text and "xliff" not in blob.lower()
    assert req.expected_tokens == frozenset({"⟦1/⟧"})
    assert re.fullmatch(r"[0-9a-f]{16}", req.correlation_id)


def test_same_input_config_and_candidates_give_identical_logical_result(run_job, tmp_path):
    src = xliff(unit("1", "a") + unit("2", "b", attrs='translate="no"') + unit("3", 'c <x id="1"/>'))
    a = run_job(src, output_path=tmp_path / "a.xlf")
    b = run_job(src, output_path=tmp_path / "b.xlf")
    assert a.output.read_bytes() == b.output.read_bytes()
    def strip(rep):
        return [(u["file_key"], u["unit_id"], u["state"], u["reason_code"]) for u in rep["units"]]

    assert strip(a.report) == strip(b.report)
    assert a.report["config_fingerprint"] == b.report["config_fingerprint"]


def test_receipts_chain_and_pin_input_digest_and_profile(run_job):
    run = run_job(xliff(unit("1", "Hi")))
    stages = [r["stage"] for r in run.report["receipts"]]
    assert stages == ["inventory", "eligibility", "translate", "validate", "publish"]
    assert {r["input_sha256"] for r in run.report["receipts"]} == {run.report["input_sha256"]}
    assert {r["profile_version"] for r in run.report["receipts"]} == {"1.0.0"}
    assert run.report["receipts"][-1]["artifact_sha256"] == run.report["output_sha256"]


def test_provider_and_data_handling_are_reported(run_job):
    run = run_job(xliff(unit("1", "Hi")), FakeProvider(lambda r, n: r.protected_text,
                                                      data_handling="hosted"))
    assert run.report["provider"]["data_handling"] == "hosted"


def test_inventory_summary_lists_unsupported_and_extensions(run_job):
    run = run_job(xliff(unit("1", '<ph id="1">x<sub>s</sub></ph>')))
    assert run.report["inventory_summary"]["unsupported_constructs"] == {"sub": 1}
    assert run.report["units"][0]["location"] == "/xliff/file[1]/body[1]/trans-unit[1]"


@pytest.mark.parametrize("encoding_decl", ["UTF-8", "utf-8"])
def test_non_ascii_text_roundtrips(run_job, encoding_decl):
    run = run_job(xliff(unit("1", "Zażółć gęślą jaźń — ☃ 😀")))
    assert run.result.exit_code == 0
    assert "Zażółć gęślą jaźń — ☃ 😀" in run.output.read_text(encoding="utf-8")


def test_standalone_declaration_is_preserved(run_job):
    text = xliff(unit("1", "Hi")).replace('encoding="UTF-8"', 'encoding="UTF-8" standalone="yes"')
    run = run_job(text)
    assert b"standalone='yes'" in run.output.read_bytes().split(b"\n")[0]
