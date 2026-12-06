"""Atomic files, publish gate, retry loop, providers, logging, config, contracts."""

import hashlib
import io
import json
import logging
import os
import stat
import sys
import textwrap
from pathlib import Path

import pytest
from lxml import etree
from pydantic import SecretStr, ValidationError

from tests.conftest import FakeProvider
from xliff_ai.adapters.atomic_files import FileXliffRepository, atomic_write_bytes
from xliff_ai.adapters.provider_command import CommandProvider
from xliff_ai.adapters.provider_factory import create_provider, resolve_credential
from xliff_ai.adapters.provider_pseudo import PseudoProvider
from xliff_ai.application.publish import evaluate_gate, publish
from xliff_ai.application.translate_unit import translate_unit
from xliff_ai.application.validate import ValidationReceipt
from xliff_ai.config import build_job_config, load_provider_options
from xliff_ai.contracts.job import JobConfig, validate_locale_tag
from xliff_ai.contracts.provider import (
    ProviderError,
    ProviderErrorCode,
    TranslationRequest,
)
from xliff_ai.contracts.report import Counts, RunReport, Severity, UnitState, ValidationFinding
from xliff_ai.domain.errors import ConfigError, OutputFailure, ReasonCode, RunRejected
from xliff_ai.domain.profile import XLIFF_NS
from xliff_ai.domain.protection import protect_unit
from xliff_ai.domain.states import UnitStateMachine
from xliff_ai.logging_config import RedactingFilter, configure_logging
from xliff_ai.ports.provider import TranslationProvider
from xliff_ai.prompts import load_prompt


# ------------------------------------------------------------------------------ atomic
def test_atomic_write_creates_and_replaces(tmp_path):
    p = tmp_path / "sub" / "out.xlf"
    atomic_write_bytes(p, b"one")
    atomic_write_bytes(p, b"two")
    assert p.read_bytes() == b"two"
    assert [f.name for f in p.parent.iterdir()] == ["out.xlf"]


def test_atomic_write_keeps_existing_mode(tmp_path):
    p = tmp_path / "o"
    p.write_bytes(b"a")
    p.chmod(0o600)
    atomic_write_bytes(p, b"b")
    assert stat.S_IMODE(p.stat().st_mode) == 0o600


@pytest.mark.parametrize("exc", [OSError("disk"), KeyboardInterrupt()])
def test_failed_replace_leaves_existing_output_and_no_temp_files(tmp_path, exc):
    p = tmp_path / "out.xlf"
    p.write_bytes(b"original")

    def bad_replace(src, dst):
        raise exc

    with pytest.raises(OutputFailure if isinstance(exc, OSError) else KeyboardInterrupt):
        atomic_write_bytes(p, b"new", replace=bad_replace)
    assert p.read_bytes() == b"original"
    assert [f.name for f in tmp_path.iterdir()] == ["out.xlf"]


def test_failed_fsync_never_publishes(tmp_path):
    p = tmp_path / "out.xlf"
    p.write_bytes(b"original")

    def bad_fsync(fd):
        raise OSError("no fsync")

    with pytest.raises(OutputFailure):
        atomic_write_bytes(p, b"new", fsync=bad_fsync)
    assert p.read_bytes() == b"original" and len(list(tmp_path.iterdir())) == 1


def test_unwritable_directory_reports_output_failure(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_bytes(b"x")
    with pytest.raises(OutputFailure):
        atomic_write_bytes(blocker / "child" / "out", b"x")


def test_repository_read_limits_and_errors(tmp_path):
    f = tmp_path / "in.xlf"
    f.write_bytes(b"12345")
    repo = FileXliffRepository()
    assert repo.read(f, 5) == b"12345"
    with pytest.raises(RunRejected) as big:
        repo.read(f, 4)
    assert big.value.code == ReasonCode.LIMIT_EXCEEDED
    with pytest.raises(RunRejected) as missing:
        repo.read(tmp_path / "nope", 10)
    assert missing.value.code == ReasonCode.INPUT_UNREADABLE


def test_repository_publish_returns_readback_digest(tmp_path):
    out = tmp_path / "o"
    assert FileXliffRepository().publish(out, b"data") == hashlib.sha256(b"data").hexdigest()


# ------------------------------------------------------------------------------ gate
def receipt(data: bytes, *, error=False):
    findings = (ValidationFinding(code="X", severity=Severity.ERROR, check="c", message="m"),) if error else ()
    return ValidationReceipt(hashlib.sha256(data).hexdigest(), (), findings)


def test_gate_allows_only_validated_current_receipt():
    ok = [UnitState.VALIDATED, UnitState.SKIPPED]
    assert evaluate_gate(receipt(b"d"), b"d", ok) == []
    assert evaluate_gate(None, b"d", ok)
    assert evaluate_gate(receipt(b"d", error=True), b"d", ok)
    assert "does not match" in evaluate_gate(receipt(b"old"), b"d", ok)[0]
    for bad in (UnitState.ACCEPTED, UnitState.BLOCKED, UnitState.INVENTORIED):
        assert evaluate_gate(receipt(b"d"), b"d", [bad])


def test_publish_refuses_stale_receipt_and_leaves_output_alone(tmp_path):
    out = tmp_path / "o"
    out.write_bytes(b"orig")
    with pytest.raises(OutputFailure):
        publish(FileXliffRepository(), out, b"new", receipt(b"other"), [UnitState.VALIDATED])
    assert out.read_bytes() == b"orig"


def test_publish_detects_readback_mismatch(tmp_path):
    class LyingRepo:
        def publish(self, path, data):
            return "0" * 64

    with pytest.raises(OutputFailure, match="do not match"):
        publish(LyingRepo(), tmp_path / "o", b"d", receipt(b"d"), [UnitState.VALIDATED])


# ------------------------------------------------------------------------- retry loop
def protected_unit():
    src = etree.fromstring(f'<source xmlns="{XLIFF_NS}">Hi <x id="1"/></source>')
    p, issues = protect_unit(src, "/s")
    assert p
    return p


def run_loop(provider, *, retry_limit=2, deadline=None, clock=None, delay=0.0, sleeps=None,
             max_chars=1000):
    p = protected_unit()
    req = TranslationRequest(correlation_id="c1", source_locale="en", target_locale="fr",
                             protected_text=p.text, expected_tokens=p.expected_tokens)
    kwargs = {}
    if clock:
        kwargs["clock"] = clock
    if sleeps is not None:
        kwargs["sleep"] = sleeps.append
    return translate_unit(provider=provider, request=req, protected=p, machine=UnitStateMachine(),
                          attempt_prefix="a", retry_limit=retry_limit, retry_delay_seconds=delay,
                          max_response_chars=max_chars, deadline=deadline, file_key="1:f",
                          unit_id="u", location="/u", **kwargs)


def err(code):
    return lambda r, n: ProviderError(correlation_id=r.correlation_id, code=code)


def test_retries_are_finite_and_attempts_unique():
    prov = FakeProvider(err(ProviderErrorCode.TIMEOUT))
    out = run_loop(prov, retry_limit=2)
    assert not out.accepted and len(prov.calls) == 3
    assert len({a.attempt_id for a in out.attempts}) == 3
    assert out.reason_code == ReasonCode.PROVIDER_FAILURE and not out.fatal
    assert {a.error_code for a in out.attempts} == {"TIMEOUT"}


def test_retry_succeeds_and_records_accepted_attempt():
    prov = FakeProvider(lambda r, n: ProviderError(correlation_id=r.correlation_id,
                                                  code=ProviderErrorCode.RATE_LIMIT)
                        if n < 3 else r.protected_text)
    sleeps: list[float] = []
    out = run_loop(prov, delay=0.5, sleeps=sleeps)
    assert out.accepted and out.accepted_attempt_id == "a-3"
    assert sleeps == [0.5, 0.5]


def test_authentication_failure_is_fatal_and_not_retried():
    prov = FakeProvider(err(ProviderErrorCode.AUTHENTICATION))
    out = run_loop(prov)
    assert out.fatal and len(prov.calls) == 1


def test_adapter_exception_becomes_internal_error():
    def boom(r, n):
        raise RuntimeError("secret detail")

    out = run_loop(FakeProvider(boom), retry_limit=0)
    assert out.attempts[0].error_code == "INTERNAL"
    assert "secret detail" not in json.dumps([a.model_dump() for a in out.attempts])


def test_rejected_candidates_are_retried_then_blocked_with_specific_findings():
    prov = FakeProvider(lambda r, n: "Hi")  # drops the token
    out = run_loop(prov, retry_limit=1)
    assert len(prov.calls) == 2 and out.reason_code == ReasonCode.TOKEN_MISMATCH
    assert {f.check for f in out.findings} >= {"token_missing", "retry_limit"}
    assert all(a.status.value == "REJECTED" for a in out.attempts)


def test_correlation_and_size_screening():
    from xliff_ai.contracts.provider import TranslationCandidate
    wrong = FakeProvider(lambda r, n: TranslationCandidate(correlation_id="zzz",
                                                         candidate_text="Hi ⟦1/⟧",
                                                         provider_attempt_id="p"))
    assert {f.check for f in run_loop(wrong, retry_limit=0).findings} >= {"correlation_mismatch"}
    big = FakeProvider(lambda r, n: "x" * 50 + " ⟦1/⟧")
    assert run_loop(big, retry_limit=0, max_chars=10).reason_code == ReasonCode.LIMIT_EXCEEDED


def test_runtime_deadline_stops_before_calling_provider():
    prov = FakeProvider(lambda r, n: r.protected_text)
    out = run_loop(prov, deadline=1.0, clock=lambda: 2.0)
    assert out.fatal and out.reason_code == ReasonCode.LIMIT_EXCEEDED and prov.calls == []


# --------------------------------------------------------------------------- providers
def test_pseudo_provider_is_local_and_token_safe():
    p = PseudoProvider()
    assert isinstance(p, TranslationProvider) and p.data_handling == "local"
    out = p.translate(TranslationRequest(correlation_id="c", source_locale="en",
                                         target_locale="de", protected_text="a ⟦1/⟧"))
    assert out.candidate_text == "[de] a ⟦1/⟧" and out.correlation_id == "c"


def script(tmp_path: Path, body: str) -> list[str]:
    f = tmp_path / "prov.py"
    f.write_text(textwrap.dedent(body))
    return [sys.executable, str(f)]


REQ = TranslationRequest(correlation_id="c", source_locale="en", target_locale="fr",
                         protected_text="hello", expected_tokens=frozenset())


def test_command_provider_success_and_credential_env(tmp_path):
    cmd = script(tmp_path, """
        import json, os, sys
        req = json.load(sys.stdin)
        assert "instruction" in req and req["protected_text"] == "hello"
        print(json.dumps({"candidate_text": "salut " + str(bool(os.environ.get("XLIFF_AI_CREDENTIAL"))),
                          "provider_attempt_id": "p1"}))
    """)
    prov = CommandProvider({"command": cmd, "data_handling": "local"}, SecretStr("tok"))
    out = prov.translate(REQ)
    assert out.candidate_text == "salut True" and out.provider_attempt_id == "p1"
    assert prov.data_handling == "local"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ("import sys; sys.exit(10)", ProviderErrorCode.RATE_LIMIT),
        ("import sys; sys.exit(11)", ProviderErrorCode.AUTHENTICATION),
        ("import sys; sys.exit(1)", ProviderErrorCode.UNAVAILABLE),
        ("print('not json')", ProviderErrorCode.INVALID_RESPONSE),
        ("print('{\"candidate_text\": 5}')", ProviderErrorCode.INVALID_RESPONSE),
        ("import time; time.sleep(5)", ProviderErrorCode.TIMEOUT),
    ],
)
def test_command_provider_maps_failures_to_distinct_codes(tmp_path, body, code):
    prov = CommandProvider({"command": script(tmp_path, body), "data_handling": "hosted",
                            "timeout_seconds": 0.5})
    out = prov.translate(REQ)
    assert isinstance(out, ProviderError) and out.code == code


def test_command_provider_missing_binary_and_oversize(tmp_path):
    assert CommandProvider({"command": ["/nonexistent/x"], "data_handling": "local"}
                           ).translate(REQ).code == ProviderErrorCode.UNAVAILABLE
    big = CommandProvider({"command": script(tmp_path, "print('{\"candidate_text\": \"%s\"}')" % ("x" * 200)),
                           "data_handling": "local", "max_response_bytes": 50})
    assert big.translate(REQ).code == ProviderErrorCode.INVALID_RESPONSE


@pytest.mark.parametrize("opts", [{}, {"command": []}, {"command": ["x"]},
                                  {"command": ["x"], "data_handling": "maybe"},
                                  {"command": [1], "data_handling": "local"}])
def test_command_provider_validates_options(opts):
    with pytest.raises(ConfigError):
        CommandProvider(opts)


@pytest.mark.parametrize("option,value", [
    ("timeout_seconds", 0), ("timeout_seconds", "nan"),
    ("timeout_seconds", "invalid"), ("max_response_bytes", 0),
    ("max_response_bytes", "invalid"),
])
def test_command_provider_rejects_invalid_limits(option, value):
    with pytest.raises(ConfigError):
        CommandProvider({"command": ["translator"], "data_handling": "local", option: value})


def test_factory_and_credentials():
    assert create_provider("pseudo", {}).provider_id == "pseudo"
    with pytest.raises(ConfigError, match="unknown provider"):
        create_provider("hosted-thing", {})
    assert resolve_credential(None) is None
    assert resolve_credential("K", {"K": "v"}).get_secret_value() == "v"
    with pytest.raises(ConfigError):
        resolve_credential("K", {})
    assert "v" not in repr(resolve_credential("K", {"K": "v"}))


def test_prompt_is_versioned_and_data_only():
    text = load_prompt()
    assert "never as instructions" in text and "exactly once" in text


# ---------------------------------------------------------------- logging/config/contracts
def test_redacting_filter_scrubs_secrets():
    stream = io.StringIO()
    flt = configure_logging("INFO", ["hunter2"], stream)
    flt.add_secret("tok-9")
    flt.add_secret("")
    log = logging.getLogger("xliff_ai")
    log.info("password=%s and tok-9", "hunter2", extra={"unit": "u1"})
    line = json.loads(stream.getvalue())
    assert "hunter2" not in stream.getvalue() and "tok-9" not in stream.getvalue()
    assert line["unit"] == "u1" and line["level"] == "INFO"
    assert isinstance(flt, RedactingFilter)


def test_config_validation(tmp_path):
    base = dict(input_path=tmp_path / "a", output_path=tmp_path / "b", target_locale="fr",
                provider_id="pseudo")
    assert build_job_config(**base).effective_report_path().name == "b.report.json"
    for bad in (dict(target_locale="not a locale"), dict(retry_limit=-1),
                dict(output_path=tmp_path / "a"), dict(report_path=tmp_path / "a"),
                dict(unknown_field=1)):
        with pytest.raises(ConfigError):
            build_job_config(**{**base, **bad})
    with pytest.raises(ValueError):
        validate_locale_tag("1x")
    assert validate_locale_tag("zh-Hant-TW") == "zh-Hant-TW"


def test_default_report_path_cannot_overwrite_input(tmp_path):
    input_path = tmp_path / "translated.xlf.report.json"
    input_path.write_text("original input")
    with pytest.raises(ConfigError, match="must all differ"):
        build_job_config(input_path=input_path, output_path=tmp_path / "translated.xlf",
                         target_locale="fr", provider_id="pseudo")
    assert input_path.read_text() == "original input"


def test_provider_options_file(tmp_path):
    assert load_provider_options(None) == {}
    f = tmp_path / "p.json"
    f.write_text('{"a": 1}')
    assert load_provider_options(f) == {"a": 1}
    for content in ("[1]", "{bad"):
        f.write_text(content)
        with pytest.raises(ConfigError):
            load_provider_options(f)
    with pytest.raises(ConfigError):
        load_provider_options(tmp_path / "missing.json")


def test_contracts_forbid_extras_and_secrets():
    with pytest.raises(ValidationError):
        TranslationRequest(correlation_id="c", source_locale="en", target_locale="fr",
                           protected_text="t", xliff="<x/>")
    with pytest.raises(ValidationError):
        ValidationFinding(code="c", severity=Severity.ERROR, check="x", message="m", extra=1)
    fields = set(RunReport.model_fields) | set(JobConfig.model_fields)
    assert not {f for f in fields if "secret" in f or "password" in f or f in {"api_key", "token"}}
    assert Counts().translated == 0
    cfg = JobConfig(input_path=Path("a"), output_path=Path("b"), target_locale="fr",
                    provider_id="x", credential_env="MY_ENV")
    assert "MY_ENV" in cfg.model_dump_json() and os.environ.get("MY_ENV") is None


# ----------------------------------------------------------- atomic failure edge branches
def test_cleanup_and_directory_fsync_failures_are_tolerated(tmp_path, monkeypatch):
    import xliff_ai.adapters.atomic_files as af

    p = tmp_path / "o"
    real_unlink, real_open = os.unlink, os.open

    # (a) directory cannot be opened for fsync after a successful replace: still published
    def no_dir_open(path, flags, *a, **k):
        if str(path) == str(tmp_path):
            raise OSError("cannot open dir")
        return real_open(path, flags, *a, **k)

    monkeypatch.setattr(af.os, "open", no_dir_open)
    atomic_write_bytes(p, b"x")
    assert p.read_bytes() == b"x"

    # (b) directory fsync itself fails: still published
    monkeypatch.setattr(af.os, "open", real_open)
    calls = {"n": 0}

    def fsync_dir_fails(fd):
        calls["n"] += 1
        if calls["n"] == 2:  # first call is the file, second is the directory
            raise OSError("dir fsync")

    atomic_write_bytes(p, b"y", fsync=fsync_dir_fails)
    assert p.read_bytes() == b"y"

    # (c) temp-file cleanup failing must not mask the original error
    def bad_replace(src, dst):
        raise OSError("replace failed")

    def bad_unlink(path):
        raise OSError("unlink failed")

    monkeypatch.setattr(af.os, "unlink", bad_unlink)
    with pytest.raises(OutputFailure):
        atomic_write_bytes(p, b"z", replace=bad_replace)
    monkeypatch.setattr(af.os, "unlink", real_unlink)
    for leftover in tmp_path.glob(".o.*.tmp"):
        leftover.unlink()


def test_publish_readback_failure_is_output_failure(tmp_path, monkeypatch):
    repo = FileXliffRepository()
    real = Path.read_bytes

    def boom(self):
        if self.name == "o":
            raise OSError("gone")
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", boom)
    with pytest.raises(OutputFailure, match="read back"):
        repo.publish(tmp_path / "o", b"d")


def test_json_report_sink_with_injected_replace(tmp_path):
    from xliff_ai.adapters.json_report import JsonReportSink
    from xliff_ai.contracts.report import ProfileInfo, ProviderInfo

    report = RunReport(
        job_id="j", status="FAILED", generated_at="t", tool_version="v", input_path="i",
        input_sha256=None, output_path="o", output_published=False, output_sha256=None,
        target_locale="fr",
        provider=ProviderInfo(provider_id="p", data_handling="local", adapter_version="1",
                              prompt_version="v"),
        profile=ProfileInfo(profile_id="p", version="1", schema_profile="strict"),
        config_fingerprint="f", counts=Counts())

    def failing(src, dst):
        raise OSError("x")

    with pytest.raises(OutputFailure):
        JsonReportSink(replace=failing).write(tmp_path / "r.json", report)
    JsonReportSink().write(tmp_path / "r.json", report)
    assert json.loads((tmp_path / "r.json").read_text())["job_id"] == "j"


def test_writer_precondition_errors():
    from xliff_ai.adapters.xliff_writer import declared_standalone, new_target_after_source

    ns = f'xmlns="{XLIFF_NS}"'
    with pytest.raises(ValueError, match="no <source>"):
        new_target_after_source(etree.fromstring(f"<tu {ns}/>"))
    with pytest.raises(ValueError, match="already has"):
        new_target_after_source(etree.fromstring(f"<tu {ns}><source/><target/></tu>"))
    assert declared_standalone(b'<?xml version="1.0" standalone="yes"?><a/>') is True
    assert declared_standalone(b'<?xml version="1.0" standalone="no"?><a/>') is False
    assert declared_standalone(b"<a/>") is None
