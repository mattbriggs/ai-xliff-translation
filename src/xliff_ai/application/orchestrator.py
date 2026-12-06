"""Run the fixed translation stages and assemble one report.

Stage order is static; there is no planner. Each stage consumes the checked
artifact of the previous one:

``read -> parse -> input schema -> inventory -> eligibility -> protect
-> translate (bounded, per unit) -> build targets -> validate -> release gate
-> atomic publish``. The orchestrator attempts to write a report on every path;
the report sink can still fail.

Failure policy:

* Anything detectable locally (unsupported constructs, token collisions,
  duplicate IDs, locale conflicts, existing-empty-target policy) blocks *before*
  the first provider call, so no text is sent for a run that cannot succeed.
* A unit whose retries are exhausted is blocked; remaining units are still
  attempted so one report lists every failing unit.
* A fatal provider error (authentication) or an exceeded run-time limit stops
  the run; unattempted units are blocked with ``RUN_ABORTED``.
* ``KeyboardInterrupt`` is recorded, the report is written, and the interrupt
  propagates. Output is only ever touched by the final atomic replace.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from xliff_ai import __version__
from xliff_ai.adapters.schema_validator import schema_version_info, validate_core
from xliff_ai.adapters.xliff_parser import (
    SourceSnapshot,
    parse_snapshot,
    parse_working_tree,
)
from xliff_ai.adapters.xliff_writer import (
    declared_standalone,
    existing_target,
    new_target_after_source,
    serialize,
    set_target_language,
)
from xliff_ai.application.inventory import InventoryResult, build_inventory
from xliff_ai.application.publish import publish
from xliff_ai.application.translate_unit import translate_unit
from xliff_ai.application.validate import ALL_CHECKS, ValidationReceipt, validate_document
from xliff_ai.contracts.inventory import Disposition, Support, TargetState, UnitDecision, UnitRecord
from xliff_ai.contracts.job import JobConfig, JobResult, JobStatus
from xliff_ai.contracts.provider import TranslationRequest
from xliff_ai.contracts.report import (
    Attempt,
    CheckResult,
    CheckStatus,
    Counts,
    ProfileInfo,
    ProviderInfo,
    RunReport,
    Severity,
    StageReceipt,
    UnitResult,
    UnitState,
    ValidationFinding,
)
from xliff_ai.domain.eligibility import decide_unit
from xliff_ai.domain.errors import OutputFailure, ReasonCode, RunRejected
from xliff_ai.domain.preservation import TranslatedRef
from xliff_ai.domain.profile import ProcessingProfile
from xliff_ai.domain.protection import ProtectedUnit, protect_unit
from xliff_ai.domain.reconstruction import build_target_content
from xliff_ai.domain.states import UnitStateMachine
from xliff_ai.ports.provider import TranslationProvider
from xliff_ai.ports.report_sink import ReportSink
from xliff_ai.ports.repository import XliffRepository
from xliff_ai.prompts import PROMPT_VERSION

log = logging.getLogger("xliff_ai")


@dataclass
class _Entry:
    record: UnitRecord
    machine: UnitStateMachine = field(default_factory=UnitStateMachine)
    decision: UnitDecision | None = None
    reason_code: str | None = None
    explanation: str = ""
    attempts: list[Attempt] = field(default_factory=list)
    accepted_attempt_id: str | None = None
    candidate_text: str | None = None
    protected: ProtectedUnit | None = None

    def skip(self, code: str, why: str) -> None:
        self.machine.transition(UnitState.SKIPPED)
        self.reason_code, self.explanation = code, why

    def block(self, code: str, why: str) -> None:
        if self.machine.state in (UnitState.BLOCKED, UnitState.SKIPPED):
            return
        self.machine.transition(UnitState.BLOCKED)
        self.reason_code, self.explanation = code, why

    def result(self) -> UnitResult:
        return UnitResult(
            file_key=self.record.file_key, unit_id=self.record.unit_id,
            location=self.record.location, state=self.machine.state,
            reason_code=self.reason_code, explanation=self.explanation,
            accepted_attempt_id=self.accepted_attempt_id, attempts=tuple(self.attempts))


class Orchestrator:
    """Runs one job. Construct with explicit ports; see :func:`xliff_ai.api.run_translation`."""

    def __init__(
        self,
        config: JobConfig,
        provider: TranslationProvider,
        repository: XliffRepository,
        report_sink: ReportSink,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.cfg = config
        self.provider = provider
        self.repo = repository
        self.sink = report_sink
        self.clock, self.sleep, self.now = clock, sleep, now
        self.job_id = config.job_id or uuid.uuid4().hex[:16]
        self.profile = ProcessingProfile(
            schema_profile=config.validation_profile,
            empty_target_policy=config.empty_target_policy,
            block_unvalidated_extensions=config.block_unvalidated_extensions,
        )
        self.fingerprint = self._fingerprint()
        self.entries: list[_Entry] = []
        self.findings: list[ValidationFinding] = []
        self.checks: dict[str, CheckResult] = {}
        self.receipts: list[StageReceipt] = []
        self.input_sha: str | None = None
        self.output_sha: str | None = None
        self.published = False
        self.inventory_summary: dict[str, object] = {}
        self._status = JobStatus.FAILED
        self._inv: InventoryResult

    def _fingerprint(self) -> str:
        """Hash of behavior-affecting settings. Excludes paths, secrets, option values."""
        c = self.cfg
        material = {
            "target_locale": c.target_locale, "provider_id": c.provider_id,
            "provider_option_keys": sorted(c.provider_options),
            "profile": c.validation_profile.value, "empty": c.empty_target_policy.value,
            "block_ext": c.block_unvalidated_extensions, "retry_limit": c.retry_limit,
            "limits": c.limits.model_dump(mode="json"),
        }
        return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()

    def _add(self, code: str, check: str, message: str, *, severity: Severity = Severity.ERROR,
             file_key: str | None = None, unit_id: str | None = None,
             location: str | None = None) -> None:
        self.findings.append(ValidationFinding(
            code=code, severity=severity, check=check, message=message, file_key=file_key,
            unit_id=unit_id, location=location))

    def _check(
        self,
        name: str,
        scope: Literal["core_xliff", "extension", "local"],
        status: CheckStatus,
        detail: str = "",
    ) -> None:
        self.checks[name] = CheckResult(name=name, scope=scope, status=status,
                                        detail=detail)

    def _receipt(self, stage: str, outcome: str, artifact: str | None = None) -> None:
        self.receipts.append(StageReceipt(
            stage=stage, job_id=self.job_id, input_sha256=self.input_sha,
            profile_id=self.profile.profile_id, profile_version=self.profile.version,
            config_fingerprint=self.fingerprint,
            upstream=tuple(f"{r.stage}" for r in self.receipts[-1:]),
            outcome=outcome,
            finding_count=sum(f.severity is Severity.ERROR for f in self.findings),
            artifact_sha256=artifact))

    def _errors(self) -> bool:
        return any(f.severity is Severity.ERROR for f in self.findings)

    def _abort_remaining(self, why: str) -> None:
        for e in self.entries:
            # Units that already hold an accepted candidate keep that state; the run
            # still publishes nothing, and the report counts them as accepted_unpublished.
            if e.machine.state in (UnitState.INVENTORIED, UnitState.REQUESTED,
                                   UnitState.CANDIDATE):
                e.block(ReasonCode.RUN_ABORTED, why)

    def run(self) -> JobResult:
        """Execute the chain, always attempt to write the report, return the result."""
        interrupted: BaseException | None = None
        try:
            self._pipeline()
        except RunRejected as exc:
            self._add(exc.code, exc.check, exc.message, location=exc.location)
            self._status = JobStatus.FAILED
            self._receipt(exc.check, "failed")
        except (KeyboardInterrupt, SystemExit) as exc:
            interrupted = exc
            self._add(ReasonCode.RUN_ABORTED, "interrupt",
                      "Run interrupted; no output was published.")
            self._abort_remaining("Run interrupted.")
            self._status = JobStatus.FAILED
        report_written = self._write_report()
        if interrupted is not None:
            raise interrupted
        return self._result(report_written)

    def _pipeline(self) -> None:
        cfg, limits = self.cfg, self.cfg.limits
        start = self.clock()
        raw = self.repo.read(cfg.input_path, limits.max_input_bytes)
        self.input_sha = hashlib.sha256(raw).hexdigest()
        snapshot = parse_snapshot(raw)
        self._check("xml_wellformed", "local", CheckStatus.PASSED, "input")
        errors = validate_core(snapshot.tree, cfg.validation_profile)
        if errors:
            for message in errors[:10]:
                self._add(ReasonCode.INVALID_XLIFF, "input_schema", message)
            raise RunRejected(ReasonCode.INVALID_XLIFF,
                              f"Input fails the {cfg.validation_profile.value} XLIFF 1.2 schema "
                              f"({len(errors)} error(s)).", check="input_schema")
        inv = self._inv = build_inventory(snapshot.tree)
        if len(inv.inventory.units) > limits.max_units:
            raise RunRejected(ReasonCode.LIMIT_EXCEEDED,
                              f"Input has {len(inv.inventory.units)} units; limit is "
                              f"{limits.max_units}.", check="limit_units")
        self._summarize(inv)
        self.entries = [_Entry(r) for r in inv.inventory.units]
        self._receipt("inventory", "ok")

        self._locale_checks(inv)
        self._decide(inv)
        self._protect_all(inv)
        if self._errors():
            self._abort_remaining("Not attempted: blocking findings were found before any "
                                  "provider call.")
            self._receipt("eligibility", "blocked")
            self._status = JobStatus.BLOCKED
            return
        self._receipt("eligibility", "ok")

        self._translate_all(start)
        if self._errors():
            self._receipt("translate", "blocked")
            self._status = JobStatus.BLOCKED
            return
        self._receipt("translate", "ok")

        proposed, translated = self._build(snapshot, inv)
        receipt = self._validate(snapshot, proposed, translated, inv)
        if self.clock() > start + limits.max_runtime_seconds:
            self._add(ReasonCode.LIMIT_EXCEEDED, "limit_runtime",
                      "Run-time limit exceeded before publication.")
        if self._errors():
            self._receipt("validate", "blocked", receipt.candidate_sha256)
            self._status = JobStatus.BLOCKED
            return
        for e in self.entries:
            if e.machine.state is UnitState.ACCEPTED:
                e.machine.transition(UnitState.VALIDATED)
        self._receipt("validate", "ok", receipt.candidate_sha256)

        try:
            published = publish(self.repo, cfg.output_path, proposed, receipt,
                                [e.machine.state for e in self.entries])
        except OutputFailure as exc:
            self._add(ReasonCode.OUTPUT_FAILURE, "publish", str(exc))
            self._status = JobStatus.FAILED
            self._receipt("publish", "failed", receipt.candidate_sha256)
            return
        self.output_sha, self.published = published.sha256, True
        for e in self.entries:
            if e.machine.state is UnitState.VALIDATED:
                e.machine.transition(UnitState.EXPORTED)
        self._receipt("publish", "ok", published.sha256)
        self._status = JobStatus.SUCCEEDED

    def _summarize(self, inv: InventoryResult) -> None:
        i = inv.inventory
        unsupported: dict[str, int] = {}
        for c in i.constructs:
            if c.support is Support.UNSUPPORTED:
                unsupported[c.name] = unsupported.get(c.name, 0) + 1
        self.inventory_summary = {
            "files": len(i.files), "groups": i.group_count, "trans_units": len(i.units),
            "existing_targets": i.existing_target_count,
            "inline_codes": i.inline_code_counts,
            "extension_namespaces": list(i.extension_namespaces),
            "unsupported_constructs": unsupported,
            "schema": schema_version_info(self.cfg.validation_profile),
        }

    def _locale_checks(self, inv: InventoryResult) -> None:
        want = self.cfg.target_locale.casefold()
        for f in inv.inventory.files:
            if f.target_language is not None and f.target_language.casefold() != want:
                self._add(ReasonCode.LOCALE_CONFLICT, "locale",
                          f"<file> already has target-language {f.target_language!r}, which is "
                          f"not compatible with {self.cfg.target_locale!r}; it is not replaced.",
                          file_key=f.file_key, location=f.location)
            if f.source_language.casefold() == want:
                self._add(ReasonCode.LOCALE_CONFLICT, "locale",
                          "Target locale equals the file's source-language.",
                          file_key=f.file_key, location=f.location)

    def _decide(self, inv: InventoryResult) -> None:
        for c in inv.inventory.constructs:
            if c.name == "binary units":
                self._add(ReasonCode.UNSUPPORTED_CONSTRUCT, "profile_support",
                          "Binary units are not supported by the profile.",
                          file_key=c.file_key, unit_id=c.unit_id, location=c.location)
        for e in self.entries:
            e.decision = decide_unit(e.record, self.profile.empty_target_policy)
            d, r = e.decision, e.record
            if d.disposition is Disposition.SKIPPED:
                e.skip(d.reason_code or "", d.explanation)
            elif d.disposition is Disposition.BLOCKED:
                e.block(d.reason_code or "", d.explanation)
                unsupported = [c for c in r.constructs if c.support is Support.UNSUPPORTED]
                if d.reason_code == ReasonCode.UNSUPPORTED_CONSTRUCT and unsupported:
                    for c in unsupported:  # REQ-006: every construct, with its location
                        self._add(ReasonCode.UNSUPPORTED_CONSTRUCT, "profile_support",
                                  f"Unsupported construct: {c.name}.", file_key=r.file_key,
                                  unit_id=r.unit_id, location=c.location)
                else:
                    self._add(d.reason_code or "", "eligibility", d.explanation,
                              file_key=r.file_key, unit_id=r.unit_id, location=r.location)

    def _protect_all(self, inv: InventoryResult) -> None:
        for e in self.entries:
            if e.decision is None or e.decision.disposition is not Disposition.ELIGIBLE:
                continue
            source = inv.unit_elements[e.record.ordinal].find(
                "{urn:oasis:names:tc:xliff:document:1.2}source")
            assert source is not None
            protected, issues = protect_unit(source, e.record.location + "/source")
            if protected is None:
                first = issues[0]
                e.block(first.code, first.message)
                for issue in issues:
                    self._add(issue.code, issue.check, issue.message,
                              file_key=e.record.file_key, unit_id=e.record.unit_id,
                              location=issue.location)
            elif not protected.has_translatable_text:
                e.skip(ReasonCode.NO_TRANSLATABLE_TEXT,
                       "Source has no text to translate (only codes or whitespace).")
            else:
                e.protected = protected

    def _translate_all(self, start: float) -> None:
        cfg = self.cfg
        deadline = start + cfg.limits.max_runtime_seconds
        files = {f.file_key: f for f in self._inv.inventory.files}
        for e in self.entries:
            if e.protected is None or e.machine.state is not UnitState.INVENTORIED:
                continue
            rec = e.record
            cid = hashlib.sha256(f"{self.job_id}:{rec.ordinal}".encode()).hexdigest()[:16]
            request = TranslationRequest(
                correlation_id=cid, source_locale=files[rec.file_key].source_language,
                target_locale=cfg.target_locale, protected_text=e.protected.text,
                expected_tokens=e.protected.expected_tokens)
            out = translate_unit(
                provider=self.provider, request=request, protected=e.protected,
                machine=e.machine, attempt_prefix=f"{self.job_id}-{rec.ordinal:05d}",
                retry_limit=cfg.retry_limit, retry_delay_seconds=cfg.retry_delay_seconds,
                max_response_chars=cfg.limits.max_response_chars, deadline=deadline,
                file_key=rec.file_key, unit_id=rec.unit_id, location=rec.location,
                clock=self.clock, sleep=self.sleep)
            e.attempts = out.attempts
            if out.accepted:
                e.accepted_attempt_id = out.accepted_attempt_id
                e.candidate_text = out.candidate_text
                continue
            e.reason_code, e.explanation = out.reason_code, out.explanation
            self.findings.extend(out.findings)
            if out.fatal:
                self._abort_remaining("Not attempted: the run was stopped by a fatal "
                                      "provider error or limit.")
                break

    def _build(
        self, snapshot: SourceSnapshot, _inv: InventoryResult
    ) -> tuple[bytes, list[TranslatedRef]]:
        working = parse_working_tree(snapshot)
        wi = build_inventory(working)
        translated: list[TranslatedRef] = []
        for e in self.entries:
            if e.machine.state is not UnitState.ACCEPTED:
                continue
            unit = wi.unit_elements[e.record.ordinal]
            reused = e.record.target_state is TargetState.EMPTY
            target = existing_target(unit) if reused else new_target_after_source(unit)
            assert target is not None and e.protected is not None and e.candidate_text is not None
            build_target_content(target, e.candidate_text, e.protected)
            assert e.record.unit_id is not None
            translated.append(TranslatedRef(e.record.file_key, e.record.unit_id, reused))
        for file_el in wi.file_elements.values():
            set_target_language(file_el, self.cfg.target_locale)
        return serialize(working, declared_standalone(snapshot.raw)), translated

    def _validate(self, snapshot: SourceSnapshot, proposed: bytes,
                  translated: list[TranslatedRef], inv: InventoryResult) -> ValidationReceipt:
        receipt = validate_document(
            snapshot=snapshot, proposed=proposed, translated=translated,
            target_locale=self.cfg.target_locale, schema_profile=self.cfg.validation_profile,
            extension_namespaces=inv.inventory.extension_namespaces,
            block_unvalidated_extensions=self.cfg.block_unvalidated_extensions)
        for c in receipt.checks:
            self.checks[c.name] = c
        self.findings.extend(receipt.findings)
        errors = [f for f in receipt.findings if f.severity is Severity.ERROR]
        if errors:
            by_unit = {(f.file_key, f.unit_id) for f in errors if f.unit_id is not None}
            global_code = next((f.code for f in errors if f.unit_id is None), None)
            for e in self.entries:
                if e.machine.state is not UnitState.ACCEPTED:
                    continue
                if (e.record.file_key, e.record.unit_id) in by_unit:
                    mine = (e.record.file_key, e.record.unit_id)
                    e.block(next(f.code for f in errors if (f.file_key, f.unit_id) == mine),
                            "Document validation failed for this unit.")
                elif global_code is not None:
                    e.block(global_code, "Document-level validation failed; export blocked.")
        return receipt

    def _counts(self) -> Counts:
        states = [e.machine.state for e in self.entries]
        return Counts(
            translated=states.count(UnitState.EXPORTED),
            skipped=states.count(UnitState.SKIPPED),
            blocked=states.count(UnitState.BLOCKED),
            accepted_unpublished=sum(s in (UnitState.ACCEPTED, UnitState.VALIDATED)
                                     for s in states),
            total_units=len(states))

    def _report(self) -> RunReport:
        for name, scope in ALL_CHECKS:
            if name not in self.checks:
                self.checks[name] = CheckResult(name=name, scope=scope,
                                                status=CheckStatus.NOT_RUN,
                                                detail="run ended before this check")
        p = self.provider
        return RunReport(
            job_id=self.job_id, status=self._status.value,
            generated_at=self.now().isoformat(), tool_version=__version__,
            input_path=str(self.cfg.input_path), input_sha256=self.input_sha,
            output_path=str(self.cfg.output_path), output_published=self.published,
            output_sha256=self.output_sha, target_locale=self.cfg.target_locale,
            provider=ProviderInfo(provider_id=p.provider_id, data_handling=p.data_handling,
                                  adapter_version=p.adapter_version, prompt_version=PROMPT_VERSION),
            profile=ProfileInfo(profile_id=self.profile.profile_id, version=self.profile.version,
                                schema_profile=self.cfg.validation_profile.value),
            config_fingerprint=self.fingerprint, counts=self._counts(),
            units=tuple(e.result() for e in self.entries), findings=tuple(self.findings),
            checks=tuple(self.checks[n] for n, _ in ALL_CHECKS), receipts=tuple(self.receipts),
            inventory_summary=self.inventory_summary)

    def _write_report(self) -> bool:
        try:
            self.sink.write(self.cfg.effective_report_path(), self._report())
        except OutputFailure:
            log.error("report could not be written", extra={"job_id": self.job_id})
            return False
        return True

    def _result(self, report_written: bool) -> JobResult:
        counts = self._counts()
        blockers = tuple(
            f"{f.code} {f.file_key or '-'} {f.unit_id or '-'} {f.location or f.message}".rstrip()
            for f in self.findings if f.severity is Severity.ERROR)
        return JobResult(
            status=self._status, job_id=self.job_id, output_published=self.published,
            output_path=self.cfg.output_path, report_path=self.cfg.effective_report_path(),
            report_written=report_written, translated=counts.translated,
            skipped=counts.skipped, blocked=counts.blocked, blocker_summaries=blockers)
