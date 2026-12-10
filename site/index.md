# xliff-ai

A local, fail-closed command-line workflow that translates eligible text in one XLIFF 1.2
file into one target locale through one configured provider (SRS 041). A provider only
proposes strings; parsing, eligibility, token protection, reconstruction, validation, and
publication stay local.

**Current status:** ready for a controlled pilot, not a production release. The automated
suite passes 232 tests. AC-09 and AC-10 need real importer, language-review, and baseline
evidence; REQ-025 and REQ-037 have remaining failure-handling and resource-limit gaps.
See [Decisions and traceability](decisions.md#current-requirement-gaps) and [Pilot](pilot.md).

* [Context](context.md): users, boundaries, what is and is not claimed.
* [Design](design.md): layers, contracts, state machine.
* [Profiles](profiles.md): the construct support matrix.
* [Validation](validation.md): checks, reason codes, preservation contract.
* [Translation jobs](jobs.md): create, configure, run, and evaluate numbered jobs.
* [Operations](operations.md): credentials, limits, recovery, reports.
* [Decisions and traceability](decisions.md): phase 0 assumptions, requirement-to-test map.
* [Pilot](pilot.md): AC-09 and AC-10, which this repository cannot satisfy.
