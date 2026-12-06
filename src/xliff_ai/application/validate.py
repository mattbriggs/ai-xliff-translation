"""Stage: whole-document validation (REQ-022, REQ-023, REQ-039, REQ-040).

The validator reports; it never repairs and has no mutation power over the
proposed document. It works from the *serialized* candidate bytes: the bytes
are re-parsed, so a serialization defect is caught the same way a defective
edit is.

Checks, each recorded by name: ``xml_wellformed``, ``core_schema``,
``extension_vocabulary``, ``preservation``, ``locale``, ``unit_identity``,
``code_relationships``. Core XLIFF schema validation and extension-vocabulary
validation are reported separately; a core-schema pass never claims extension
content is valid (REQ-023).
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from xliff_ai.adapters.schema_validator import validate_core
from xliff_ai.adapters.xliff_parser import (
    SourceSnapshot,
    iter_files,
    iter_units,
    location_of,
    parse_tree,
    tag,
)
from xliff_ai.contracts.job import SchemaProfile
from xliff_ai.contracts.report import CheckResult, CheckStatus, Severity, ValidationFinding
from xliff_ai.domain.errors import ReasonCode, RunRejected
from xliff_ai.domain.preservation import TranslatedRef, compare_documents
from xliff_ai.domain.reconstruction import verify_target_codes

ALL_CHECKS: tuple[tuple[str, Literal["core_xliff", "extension", "local"]], ...] = (
    ("xml_wellformed", "local"),
    ("core_schema", "core_xliff"),
    ("extension_vocabulary", "extension"),
    ("preservation", "local"),
    ("locale", "local"),
    ("unit_identity", "local"),
    ("code_relationships", "local"),
)


@dataclass(frozen=True)
class ValidationReceipt:
    """Validation result bound to the exact candidate bytes by SHA-256.

    :ivar candidate_sha256: Digest of the bytes that were validated.
    """

    candidate_sha256: str
    checks: tuple[CheckResult, ...]
    findings: tuple[ValidationFinding, ...]

    @property
    def passed(self) -> bool:
        """True when no ERROR finding exists."""
        return not any(f.severity is Severity.ERROR for f in self.findings)


def validate_document(
    *,
    snapshot: SourceSnapshot,
    proposed: bytes,
    translated: list[TranslatedRef],
    target_locale: str,
    schema_profile: SchemaProfile,
    extension_namespaces: tuple[str, ...],
    block_unvalidated_extensions: bool,
) -> ValidationReceipt:
    """Validate a serialized candidate against the input and the profile.

    :param snapshot: Pristine input.
    :param proposed: Serialized candidate output bytes.
    :param translated: Authorized target additions.
    :param target_locale: Requested locale.
    :param schema_profile: Strict or transitional.
    :param extension_namespaces: Non-XLIFF namespaces found in the input.
    :param block_unvalidated_extensions: Escalate the extension warning to an error.
    :return: Receipt tied to the SHA-256 of ``proposed``.
    """
    digest = hashlib.sha256(proposed).hexdigest()
    checks: list[CheckResult] = []
    findings: list[ValidationFinding] = []

    def done(
        name: str,
        scope: Literal["core_xliff", "extension", "local"],
        status: CheckStatus,
        detail: str = "",
    ) -> None:
        checks.append(CheckResult(name=name, scope=scope, status=status, detail=detail))

    def err(code: ReasonCode, check: str, message: str, *, file_key: str | None = None,
            unit_id: str | None = None, location: str | None = None) -> None:
        findings.append(ValidationFinding(code=code, severity=Severity.ERROR, check=check,
                                          message=message, file_key=file_key, unit_id=unit_id,
                                          location=location))

    try:
        out_tree = parse_tree(proposed)
    except RunRejected as exc:
        err(exc.code, "xml_wellformed", exc.message)
        done("xml_wellformed", "local", CheckStatus.FAILED, exc.message)
        for name, scope in ALL_CHECKS[1:]:
            done(name, scope, CheckStatus.NOT_RUN, "output is not well-formed XML")
        return ValidationReceipt(digest, tuple(checks), tuple(findings))
    done("xml_wellformed", "local", CheckStatus.PASSED)

    schema_errors = validate_core(out_tree, schema_profile)
    for message in schema_errors[:10]:
        err(ReasonCode.SCHEMA_FAILURE, "core_schema", message)
    done("core_schema", "core_xliff",
         CheckStatus.FAILED if schema_errors else CheckStatus.PASSED,
         f"{schema_profile.value} XLIFF 1.2 core schema"
         + (f": {len(schema_errors)} error(s)" if schema_errors else ""))

    # Core XLIFF validation does not validate foreign extension vocabularies.
    if extension_namespaces:
        detail = ("Extension namespaces present and preserved but their vocabularies are not "
                  "validated: " + ", ".join(extension_namespaces))
        findings.append(ValidationFinding(
            code=ReasonCode.EXTENSION_VALIDATION_UNAVAILABLE,
            severity=Severity.ERROR if block_unvalidated_extensions else Severity.WARNING,
            check="extension_vocabulary", message=detail))
        done("extension_vocabulary", "extension", CheckStatus.NOT_VALIDATED, detail)
    else:
        done("extension_vocabulary", "extension", CheckStatus.PASSED,
             "no extension content present")

    in_units = Counter((f, u) for f, u, _ in iter_units(snapshot.tree))
    out_units = Counter((f, u) for f, u, _ in iter_units(out_tree))
    identity_ok = in_units == out_units and all(n == 1 for n in out_units.values())
    if not identity_ok:
        err(ReasonCode.PRESERVATION_FAILURE, "unit_identity",
            "Unit identities in the output differ from the input or are not unique.")
    done("unit_identity", "local", CheckStatus.PASSED if identity_ok else CheckStatus.FAILED,
         f"{len(out_units)} unit(s)")

    locale_bad = False
    for key, file_el in iter_files(out_tree):
        value = file_el.get("target-language")
        if value is None or value.casefold() != target_locale.casefold():
            locale_bad = True
            err(ReasonCode.LOCALE_CONFLICT, "locale",
                f"<file> target-language is not {target_locale}.",
                file_key=key, location=location_of(file_el))
    done("locale", "local", CheckStatus.FAILED if locale_bad else CheckStatus.PASSED)

    # Re-check the built XML independently of the token candidate that produced it.
    code_bad = False
    if identity_ok:
        in_by_key = {(f, u): el for f, u, el in iter_units(snapshot.tree)}
        out_by_key = {(f, u): el for f, u, el in iter_units(out_tree)}
        for ref in translated:
            ukey = (ref.file_key, ref.unit_id)
            src = in_by_key[ukey].find(tag("source"))
            tgt = out_by_key[ukey].find(tag("target"))
            if src is None or tgt is None:
                problems_ = [("code_identity", "Target or source is missing.")]
            else:
                problems_ = [(p.check, p.message) for p in verify_target_codes(src, tgt)]
            for check, message in problems_:
                code_bad = True
                err(ReasonCode.CODE_RELATIONSHIP_FAILURE, check, message,
                    file_key=ref.file_key, unit_id=ref.unit_id,
                    location=location_of(out_by_key[ukey]))
        done("code_relationships", "local",
             CheckStatus.FAILED if code_bad else CheckStatus.PASSED,
             f"{len(translated)} translated unit(s) re-checked")
    else:
        done("code_relationships", "local", CheckStatus.NOT_RUN, "unit identity failed")

    # The comparison removes authorized changes from a fresh parse, never the proposed tree.
    if identity_ok:
        diffs = compare_documents(snapshot.tree, parse_tree(proposed), translated)
        for d in diffs:
            err(ReasonCode.PRESERVATION_FAILURE, "preservation", d)
        done("preservation", "local", CheckStatus.FAILED if diffs else CheckStatus.PASSED,
             "equivalent XML outside authorized target changes")
    else:
        done("preservation", "local", CheckStatus.NOT_RUN, "unit identity failed")

    order = {name: i for i, (name, _) in enumerate(ALL_CHECKS)}
    checks.sort(key=lambda c: order[c.name])
    return ValidationReceipt(digest, tuple(checks), tuple(findings))
