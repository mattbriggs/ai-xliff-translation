# Phase 0 decisions and traceability

The SRS leaves nine questions open. This implementation had to proceed, so each was resolved
by an **explicit assumption**. None is a customer decision; each is revisitable, and the
affected code is named.

| # | SRS open question | Assumption made | Where it lives |
|---|---|---|---|
| 1 | Downstream importer | None named. No importer adapter built. AC-09 blocked. | [pilot](pilot.md) |
| 2 | Byte vs structural preservation | Equivalent XML (SRS A-03). Output always UTF-8. | `domain/preservation.py` |
| 3 | Constructs in real files | Unknown (no real files supplied). Conservative profile; see [profiles](profiles.md). | `domain/profile.py` |
| 4 | Approved provider; may text leave? | None approved. `pseudo` stays local; `command` requires the operator to declare `local` or `hosted`, and may send text externally. Production use needs an approved provider and data-handling decision. | `adapters/provider_*.py` |
| 5 | Strict or transitional | `transitional` default, `strict` selectable. Extension vocabularies are not validated and are reported as such. | `--profile` |
| 6 | Empty or partial targets | Non-empty target: skipped, never overwritten (`INELIGIBLE_EXISTING_TARGET`). Empty target: blocked by default (`EMPTY_TARGET_UNRESOLVED`); `--empty-target-policy fill` populates it. | `domain/eligibility.py` |
| 7 | Terminology, length, meaning limits | Not enforced. Human review. `maxbytes` and size attributes are ignored. | n/a |
| 8 | Sizes, performance, retention, retry | Placeholder limits: 10 MiB, 5000 units, 20000 response chars, 3600 s, retry limit 2. No performance target, no retention period. | `ProcessingLimits` |
| 9 | Baseline for expansion | Not set. AC-10 blocked. | [pilot](pilot.md) |

Further implementation assumptions:

* "Applicable `<file>`" for `target-language` means **every** `<file>` in the document. An
  existing value is kept when equal ignoring case; any other value, or one equal to the
  source language, is `LOCALE_CONFLICT`.
* Pair key for `bpt/ept` and `bx/ex` is `rid`, else `id`.
* Movement rule: free reordering if `<g>` nests properly, openers precede closers, and both
  ends of a pair share one enclosing `<g>`.
* Source text containing `⟦` or `⟧` is blocked, not escaped.
* A unit with only codes or whitespace is skipped (`NO_TRANSLATABLE_TEXT`), not sent.
* Extensions outside translatable content are preserved (verified by the preservation
  check) and reported `NOT_VALIDATED`. `--block-unvalidated-extensions` makes that an error.
* Targets get no `state` or `xml:lang` attribute.
* `translated` in counts means present in **published** output.

## Requirement to test map

| Criterion | Named tests (`tests/integration/test_acceptance.py`) |
|---|---|
| AC-01 | `test_ac01_multi_file_nested_groups_one_locale_and_report_row_per_unit` |
| AC-02 | `test_ac02_translate_no_is_not_sent_and_not_changed_and_precedence_holds`; precedence in `tests/unit/test_eligibility_and_states.py` |
| AC-03 | `test_ac03_each_supported_inline_form_preserved` (g, x, ph, bpt, bx), `test_ac03_reordered_group_nesting_still_valid` |
| AC-04 | `test_ac04_bad_tokens_reject_candidate_with_specific_finding` (4 cases), `test_ac04_each_attempt_has_unique_id_and_accepted_one_is_recorded` |
| AC-05 | `test_ac05_unsupported_construct_blocks_with_location_and_no_output` (8 cases), `..._segmented_fixture_file` |
| AC-06 | `test_ac06_malformed_xml`, `_incompatible_locale`, `_input_schema_failure`, `_output_schema_failure_blocks_publication` |
| AC-07 | `test_ac07_success_records_every_check_and_unit_identity_is_retained` and failure-injection variants |
| AC-08 | `test_ac08_provider_timeout...`, `_interruption_during_provider_call...`, `_interruption_during_publish...`, `_credentials_never_appear...` |
| AC-09, AC-10 | none: see [pilot](pilot.md) |

## Current requirement gaps

* REQ-025 is partial: output and report are atomic individually, but a report-write failure
  after output publication leaves changed output without a new report.
* REQ-037 is partial: command stdout is size-checked after capture, and the run deadline
  cannot preempt an arbitrary provider call. Late responses are rejected and a final deadline
  check blocks publication.
* Regression tests for the default report-path collision and late deadline checks are in
  `tests/unit/test_infrastructure.py` and `tests/integration/test_behavior.py`.
