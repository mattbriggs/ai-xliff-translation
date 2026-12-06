"""Stage: bounded provider attempt loop for one unit (REQ-014 to REQ-016).

The pipeline makes at most ``retry_limit + 1`` calls for one fixed request and
accepts a candidate only after local token and structure checks. The provider
cannot decide eligibility, edit XML, or publish.

Failures are handled according to whether another attempt can help:

* timeout, rate limit, unavailable, invalid response, internal: retry within budget;
* authentication: stop immediately (``fatal``) - retrying cannot help and the
  run should not keep sending text to a provider that will refuse it;
* candidate rejected (tokens or structure): retry within budget, then block.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from xliff_ai.contracts.provider import (
    ProviderError,
    ProviderErrorCode,
    TranslationCandidate,
    TranslationRequest,
)
from xliff_ai.contracts.report import (
    Attempt,
    AttemptStatus,
    Severity,
    UnitState,
    ValidationFinding,
)
from xliff_ai.domain.errors import ReasonCode
from xliff_ai.domain.protection import ProtectedUnit
from xliff_ai.domain.reconstruction import check_candidate
from xliff_ai.domain.states import UnitStateMachine
from xliff_ai.ports.provider import TranslationProvider


@dataclass
class UnitTranslation:
    """Result of the attempt loop for one unit."""

    accepted: bool
    candidate_text: str | None = None
    accepted_attempt_id: str | None = None
    attempts: list[Attempt] = field(default_factory=list)
    reason_code: ReasonCode | None = None
    explanation: str = ""
    findings: list[ValidationFinding] = field(default_factory=list)
    fatal: bool = False


def translate_unit(
    *,
    provider: TranslationProvider,
    request: TranslationRequest,
    protected: ProtectedUnit,
    machine: UnitStateMachine,
    attempt_prefix: str,
    retry_limit: int,
    retry_delay_seconds: float,
    max_response_chars: int,
    deadline: float | None,
    file_key: str,
    unit_id: str | None,
    location: str,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> UnitTranslation:
    """Run the bounded attempt loop.

    :param provider: Adapter implementing the provider port.
    :param request: Fixed request, reused for each retry.
    :param protected: Token ledger used to validate candidates.
    :param machine: Unit state machine; this function drives REQUESTED, CANDIDATE,
        ACCEPTED, and BLOCKED transitions.
    :param attempt_prefix: Prefix that makes attempt IDs unique across the run.
    :param retry_limit: Retries after the first attempt (REQ-016).
    :param retry_delay_seconds: Pause between attempts.
    :param max_response_chars: Provider-response size limit (REQ-037).
    :param deadline: Monotonic deadline for the whole run, or ``None``.
    :return: Outcome; ``accepted`` False means the unit is blocked.
    """
    result = UnitTranslation(accepted=False)
    machine.transition(UnitState.REQUESTED)
    last_code = ReasonCode.PROVIDER_FAILURE
    last_findings: list[ValidationFinding] = []
    last_detail = "no attempt was made"

    def finding(code: str, check: str, message: str) -> ValidationFinding:
        return ValidationFinding(code=code, severity=Severity.ERROR, check=check,
                                 message=message, file_key=file_key, unit_id=unit_id,
                                 location=location)

    for number in range(retry_limit + 1):
        if deadline is not None and clock() > deadline:
            machine.transition(UnitState.BLOCKED)
            result.reason_code = ReasonCode.LIMIT_EXCEEDED
            result.explanation = "Run-time limit exceeded before this unit completed."
            result.findings.append(finding(ReasonCode.LIMIT_EXCEEDED, "limit_runtime",
                                           result.explanation))
            result.fatal = True
            return result
        attempt_id = f"{attempt_prefix}-{number + 1}"
        try:
            outcome: TranslationCandidate | ProviderError = provider.translate(request)
        except Exception:  # noqa: BLE001 - adapters must not break the run
            outcome = ProviderError(correlation_id=request.correlation_id,
                                    code=ProviderErrorCode.INTERNAL,
                                    message="adapter raised an unexpected exception")
        if deadline is not None and clock() > deadline:
            machine.transition(UnitState.BLOCKED)
            result.reason_code = ReasonCode.LIMIT_EXCEEDED
            result.explanation = "Run-time limit exceeded while waiting for the provider."
            result.findings.append(finding(ReasonCode.LIMIT_EXCEEDED, "limit_runtime",
                                           result.explanation))
            result.fatal = True
            return result
        if isinstance(outcome, ProviderError):
            result.attempts.append(Attempt(attempt_id=attempt_id,
                                           status=AttemptStatus.PROVIDER_ERROR,
                                           error_code=outcome.code.value))
            last_code, last_findings = ReasonCode.PROVIDER_FAILURE, []
            last_detail = f"provider error {outcome.code.value}"
            if not outcome.code.retryable:
                machine.transition(UnitState.BLOCKED)
                result.fatal = True
                result.reason_code = ReasonCode.PROVIDER_FAILURE
                result.explanation = (
                    f"Provider error {outcome.code.value}; not retried and the run was stopped."
                )
                result.findings.append(finding(ReasonCode.PROVIDER_FAILURE,
                                               f"provider_{outcome.code.value.lower()}",
                                               result.explanation))
                return result
            if number < retry_limit and retry_delay_seconds > 0:
                sleep(retry_delay_seconds)
            continue

        machine.transition(UnitState.CANDIDATE)
        problems = _screen(outcome, request, protected, max_response_chars)
        if not problems:
            machine.transition(UnitState.ACCEPTED)
            result.attempts.append(Attempt(attempt_id=attempt_id, status=AttemptStatus.ACCEPTED,
                                           provider_attempt_id=outcome.provider_attempt_id))
            result.accepted = True
            result.candidate_text = outcome.candidate_text
            result.accepted_attempt_id = attempt_id
            return result
        last_findings = [finding(p.code, p.check, p.message) for p in problems]
        last_code = problems[0].code
        last_detail = "candidate rejected: " + ", ".join(p.check for p in problems)
        result.attempts.append(Attempt(attempt_id=attempt_id, status=AttemptStatus.REJECTED,
                                       provider_attempt_id=outcome.provider_attempt_id,
                                       findings=tuple(last_findings)))
        if number < retry_limit:
            machine.transition(UnitState.REQUESTED)
            if retry_delay_seconds > 0:
                sleep(retry_delay_seconds)

    machine.transition(UnitState.BLOCKED)
    result.reason_code = last_code
    result.explanation = f"Retry limit reached after {retry_limit + 1} attempt(s); {last_detail}."
    result.findings.extend(last_findings)
    result.findings.append(finding(last_code, "retry_limit", result.explanation))
    return result


class _Problem:
    def __init__(self, code: ReasonCode, check: str, message: str) -> None:
        self.code, self.check, self.message = code, check, message


def _screen(
    candidate: TranslationCandidate,
    request: TranslationRequest,
    protected: ProtectedUnit,
    max_chars: int,
) -> list[_Problem]:
    if candidate.correlation_id != request.correlation_id:
        return [_Problem(ReasonCode.PROVIDER_FAILURE, "correlation_mismatch",
                         "Candidate correlation ID does not match the request.")]
    if len(candidate.candidate_text) > max_chars:
        return [_Problem(ReasonCode.LIMIT_EXCEEDED, "limit_response_chars",
                         f"Candidate exceeds the response limit of {max_chars} characters.")]
    return [_Problem(f.code, f.check, f.message)
            for f in check_candidate(candidate.candidate_text, protected)]
