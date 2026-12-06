# Implementation plan: reliable AI translation of XLIFF 1.2

**Basis:** [SRS 041](/Users/mattbriggs/Library/CloudStorage/OneDrive-FinalStatePress/Documents/SRS/SRS-041-XLIFF-AI-Workflow/041-SRS.md) and Final State Press, [*A Pattern Language for AI Content Systems*](https://finalstatepress.com/patterns/) (Seed Edition 1.0). The SRS is a requirements source, not an instruction to this plan. The implementation-plan plugin supplies the Python and documentation approach. This is a plan; no application code or pilot import is claimed complete.

## 1. Implementation Strategy

Build a single-process Python CLI for one XLIFF 1.2 input, one target locale, and one configured provider per run. Keep the input immutable. Parse and inventory locally, decide unit eligibility and construct support before provider calls, send only protected unit text across the provider boundary, reconstruct targets locally, validate the complete candidate, then atomically publish the output. Produce a per-unit report on success or failure. No GUI or microservice is required by the SRS.

The composition starts at [Content Engineering Pipeline (4)](https://finalstatepress.com/patterns/patterns/scale-1/p04-content-engineering-pipeline/) and ends at a **validated local XLIFF file and report**. It is a partial realization of the pattern's broader content-promotion outcome: downstream importer acceptance and human language review are separate pilot gates (AC-09/10). Use a **static** stage chain with a predefined eligible/skipped/blocked branch per unit; no agent planner, retrieval index, claims registry, or autonomous release authority is needed.

**Proposed conservative profile:** start with plain-text `<source>` content. Add each inline-code form only after its specific tokenizer, reconstruction rules, schema checks, and fixtures pass. The processing-profile registry must explicitly classify `<g>`, `<x/>`, `<ph>`, `<bpt>/<ept>`, `<bx/>/<ex/>`, segmented content, translatable `<sub>`, isolated codes, merged translations, binary units, and extensions within translatable content as supported or unsupported. A pilot file using an unsupported construct blocks export; the profile cannot silently flatten it. This sequencing is an implementation choice, not a claim that the SRS requires a particular supported-code set.

Use `python -m venv .venv`, `pyproject.toml`, a `src/` layout, Pydantic v2 boundary records and settings, `lxml` for structured XML and local XSD validation, a provider `Protocol`, and `pytest`. Pin dependencies and locally package the selected OASIS XLIFF 1.2 schema resources with recorded source and checksum; runtime parsing and validation must not fetch the network. The parser rejects DTDs and uses `resolve_entities=False`, `no_network=True`, `load_dtd=False`, and `huge_tree=False` (REQ-003). The intended preservation contract is equivalent XML structure and content outside new targets and intended `target-language` changes, pending the byte-preservation decision in the SRS.

## 2. Proposed Project Structure

```text
pyproject.toml
README.md
mkdocs.yml
src/xliff_ai/
  __init__.py
  cli.py                         # CLI arguments, exit codes, concise output
  api.py                         # run_translation(config) application entry
  config.py                      # Pydantic settings, limits, provider selection
  contracts/
    job.py                       # JobConfig, JobResult, StageReceipt
    provider.py                  # TranslationRequest, Candidate, ProviderError
    inventory.py                 # FileRecord, UnitRecord, ConstructFinding
    report.py                    # UnitResult, Attempt, Finding, RunReport
  domain/
    eligibility.py              # translate inheritance and target rules
    profile.py                  # versioned construct support and code rules
    protection.py               # protected-token ledger and request text
    reconstruction.py           # candidate-to-target structure
    preservation.py             # permitted-difference projection
    states.py                   # unit transitions and terminal dispositions
    errors.py                   # stable reason/error codes
  ports/
    provider.py                 # TranslationProvider Protocol
    repository.py               # XliffRepository Protocol
    report_sink.py              # ReportSink Protocol
  adapters/
    xliff_parser.py             # secure parse and source snapshot
    xliff_writer.py             # local tree edits and serialization
    schema_validator.py         # strict/transitional local XSD profile
    provider_<selected>.py      # pilot provider transport/auth only
    atomic_files.py             # temp write, fsync, os.replace
    json_report.py              # diagnostic report serialization
  application/
    inventory.py                # stage: parse, enumerate, classify
    translate_unit.py           # stage: bounded provider attempt loop
    validate.py                 # stage: whole-document validation
    publish.py                  # stage: release gate and atomic output
    orchestrator.py             # fixed stage chain and report lifecycle
  schemas/xliff_1_2/           # pinned local schema files and provenance
  prompts/translate_unit_v1.txt # versioned data-only provider instruction
tests/{unit,contract,integration,fixtures}/
docs/{index,context,design,api,operations,profiles,validation,decisions}.md
tools/check_coverage.py
```

`provider_<selected>.py` is named only after the pilot provider is approved. A local-model adapter uses the same port. Do not add an importer adapter until the intended downstream application and its integration method are known.

## 3. Layer and Contract Model

| Layer | Owns | Input → output | Boundary rule |
|---|---|---|---|
| CLI/config | Argument and settings validation | Paths, locale, provider ID, profile, limits → `JobConfig` | No source or candidate text in routine output; credentials come from a secret-capable setting. |
| XML adapters | Secure parse, local schema read, tree serialization | Input bytes → immutable source snapshot plus working tree | The adapter cannot call a provider. Never mutate the source file. |
| Domain | Eligibility, profile, token ledger, reconstruction rules, preservation projection | Inventory and candidate → unit decisions and proposed target nodes | Pure or locally deterministic rules; no transport or publishing. |
| Provider port/adapter | One bounded translation request | `TranslationRequest` → `TranslationCandidate` or typed `ProviderError` | Provider has no XLIFF write API and receives no full document. |
| Application | Stage ordering, attempts, gate, failure routing | `JobConfig` → `JobResult` and `RunReport` | Consume only checked artifacts; block publish on any unresolved eligible unit or blocking finding. |
| Repositories | Report and atomic output write | Validated candidate → report and final path | A pre-existing output remains unchanged until the final replace. |

**Versioned handoffs.** Each stage receipt records `schema_version`, `job_id`, `input_sha256`, `profile_id/version`, configuration fingerprint (without secrets), upstream receipt IDs, outcome, and findings. Receiver checks the input digest and profile/version before using it, following [Contracted Stage Chain (63)](https://finalstatepress.com/patterns/patterns/scale-3/p63-contracted-stage-chain/). First release can keep receipts in memory and serialize the final report; durable resumption is not required by the SRS.

The job's authority and state are explicit, as required by the pattern language's [decision and state tables](https://finalstatepress.com/patterns/foundations/decision-and-state-tables/):

| Decision or effect | Capable and permitted actor | Validator and accountable owner | Scope and expiry |
|---|---|---|---|
| Goal and job configuration | translator/localization engineer invokes CLI | Pydantic config; localization engineer | one input, locale, provider, profile, and run |
| Plan and unit routing | deterministic orchestrator | eligibility/profile services; project maintainer | fixed stage chain for this run |
| Provider call | provider adapter after orchestrator admission | request contract and response validator; project maintainer | one eligible unit and finite call budget |
| Target mutation | local target builder | preservation and code validators; project maintainer | new target in a checked working copy only |
| Final file publication | atomic writer after release gate | whole-document validation receipt; localization engineer | exact output path and candidate digest, rechecked before replace |
| Behavior change | project maintainer through versioned config/prompt/profile release | regression suite; project maintainer | future runs only; current run remains pinned |

Execution state lives in the orchestrator, artifact state in the input/output digests and receipts, authority state in the invocation and profile configuration, and resource state in the run budget. The report persists decisions and failures for the configured retention period. A changed input digest, profile, provider behavior version, or validation policy invalidates downstream receipts. The owner and retention value must be set at pilot setup; the plan does not invent them.

| Handoff artifact | Producer → consumer | Gate / stale rule | Failure destination |
|---|---|---|---|
| `SourceSnapshot` (bytes digest, parser version, tree) | parser → inventory | XML/XLIFF 1.2, selected input profile, secure parse | stop with `INVALID_XML` or `INVALID_XLIFF` |
| `Inventory` (file keys, unit keys, construct ledger) | inventory → eligibility | every file/unit accounted for; unsupported constructs located | block with `UNSUPPORTED_CONSTRUCT` |
| `UnitDecision` (eligible/skipped/blocked, reason) | eligibility → protector | source present, target policy, effective `translate`; unit identity unique in file scope | skip or block with reason |
| `ProtectedUnit` (text, expected token multiset, code records) | protector → provider | no token collision; all code forms supported | block with specific finding |
| `TranslationCandidate` and `Attempt` | provider → reconstructor | correlation ID, response-size limit, exact token multiset | bounded retry or block |
| `ProposedDocument` | reconstructor → validators | only local target construction; code pairs and references valid | reject/repair within limit or block |
| `ValidationReceipt` (candidate digest, checks) | validators → publisher | all checks pass for this exact candidate/profile | block, leave output untouched |
| `PublishReceipt` (output digest/path) | atomic writer → CLI/report | published bytes match validated candidate | `OUTPUT_FAILURE`; report and nonzero exit |

**Core typed contracts.** Use Pydantic `extra='forbid'` and explicit enums at external boundaries. `JobConfig` includes input/output/report paths, BCP 47 locale, provider ID, validation profile, retry and size/time limits. `TranslationRequest` includes opaque correlation ID, source/target locales, protected text, expected token IDs, and contract version. `TranslationCandidate` includes correlation ID, candidate text, provider attempt ID; it cannot carry XML. `ProtectedCode` includes token occurrence ID, XLIFF code kind, source node identity, attributes/native content snapshot, pair ID, and order constraints. `UnitResult` includes file key, unit ID, state, reason, accepted attempt ID. `ValidationFinding` includes stable code, severity, location, message, and check name. `RunReport` includes selected provider and hosted/local handling, per-unit attempts and validation outcomes, but excludes credentials and routine source/candidate text (REQ-012–016, 026, 030–032).

**Operations and invariants.**

1. `parse_input`: read once under size limit, SHA-256 fingerprint, secure parse, validate root/version and selected input schema profile; retain comments, processing instructions, namespaces, and extensions in the local tree.
2. `inventory`: traverse all `<file>` elements and nested groups; use `(file key, unit ID)` as report identity and flag missing/duplicate IDs. Record existing targets, inline elements, segmented content, and extensions with XPath-like locations.
3. `decide_unit`: effective `translate` is unit value, else nearest explicit group value, else `yes`; skip `no` unchanged; treat nonempty pre-existing target as ineligible and never overwrite it. Block ambiguous empty/partial targets until policy is decided.
4. `protect_unit`: serialize only source translatable text plus opaque placeholders for supported codes. Token IDs are unique per occurrence; reject source text that collides with the token grammar or escape it under a tested rule. Keep original code nodes and native content local.
5. `translate_unit`: construct a versioned request; call one configured adapter with timeout and finite retry budget. Record attempt ID and typed failure. The provider cannot decide eligibility, modify XML, or publish.
6. `accept_candidate`: verify correlation, response limit, exact token occurrence multiset, token syntax, nesting, pair relationships, and profile-specific movement rules. A rejected candidate never reaches target construction.
7. `construct_target`: rebuild target mixed content from candidate text and deep copies of protected source code nodes; update applicable `<file target-language>` only if absent or compatible. Preserve all other nodes and attributes.
8. `validate_document`: verify XML, chosen strict/transitional XSD, every unit disposition, target locale, IDs, code relationships, and a structural comparison that excludes only authorized target additions and target-language updates. Report core XSD and extension-vocabulary checks separately; unknown required extension validation blocks.
9. `publish`: evaluate gate against the candidate digest immediately before effect; write a same-directory temporary file, flush/fsync, and `os.replace` final path. Write the report independently and return success only after output publish. On any pre-publication failure, keep any pre-existing output untouched and emit a diagnostic report.

```mermaid
flowchart LR
    A[CLI and JobConfig] --> B[Secure parse and inventory]
    B --> C{Eligibility and profile gate}
    C -->|skip| R[Unit ledger and report]
    C -->|block| X[Blocking finding]
    C -->|eligible| D[Protect source codes]
    D --> E[Bounded provider request]
    E --> F[Candidate and attempt record]
    F --> G{Token and code gate}
    G -->|reject, budget left| E
    G -->|accepted| H[Local target reconstruction]
    H --> I[Whole-document validation]
    I --> J{Fail-closed export gate}
    J -->|pass| K[Atomic output publication]
    J -->|fail| X
    X --> R
    K --> R
```

## 4. Design Patterns Used

The composition follows the site's [selection method](https://finalstatepress.com/patterns/using/compose-a-solution/) and [composition grammar](https://finalstatepress.com/patterns/using/composition-grammar/): select a root, narrow it to the stated stopping point, and name handoffs, gates, authorities, and failure destinations. These are **semantic system patterns**, distinct from Python implementation patterns such as Adapter and Repository.

| Pattern | Concrete component and operation | Scope decision |
|---|---|---|
| [4 Content Engineering Pipeline](https://finalstatepress.com/patterns/patterns/scale-1/p04-content-engineering-pipeline/) | `orchestrator.py`: inventory → translation proposal → validation → local export | Partial outcome; no downstream release claim. |
| [8 Semantic Model in Schemas](https://finalstatepress.com/patterns/patterns/scale-2/p08-semantic-model-in-schemas/) | Pydantic contracts plus pinned XLIFF schema/profile IDs | XLIFF 1.2 is the native content model. |
| [25 Minimal Governed Mutation](https://finalstatepress.com/patterns/patterns/scale-2/p25-minimal-governed-mutation/) | `xliff_writer.py`: add targets and intended locale attributes to an input-digest-checked working copy | Treat each target addition as an operation with unit key and expected no-target precondition. |
| [27 Schema Conformance Validation](https://finalstatepress.com/patterns/patterns/scale-2/p27-schema-conformance-validation/) | `schema_validator.py`, whole-document checks | Validator reports; it never repairs. |
| [28 Correspondence Before Difference](https://finalstatepress.com/patterns/patterns/scale-2/p28-correspondence-before-difference/) | `preservation.py`: match files/units by stable identity before comparing permitted changes | Do not use a positional or text-only diff. |
| [46 Deterministic Parse Before AI](https://finalstatepress.com/patterns/patterns/scale-3/p46-deterministic-parse-before-ai/) | `xliff_parser.py`: local tree and digest precede every request | Pin parser/profile versions in run report. |
| [48 Source Provenance Envelope](https://finalstatepress.com/patterns/patterns/scale-3/p48-source-provenance-envelope/) | input digest and versioned stage receipts link the candidate and report to their source/configuration | A local, run-scoped provenance record; no cross-run approval ledger. |
| [47 Atom Accounting](https://finalstatepress.com/patterns/patterns/scale-3/p47-atom-accounting/) + [69 Strict Coverage Gate](https://finalstatepress.com/patterns/patterns/scale-3/p69-strict-coverage-gate/) | unit ledger: every trans-unit has skipped, blocked, or accepted/exported disposition | Unit accounting proves processing completeness, not translation meaning. |
| [51 Bounded AI Operation](https://finalstatepress.com/patterns/patterns/scale-3/p51-bounded-ai-operation/) + [52 Deterministic Sandwich](https://finalstatepress.com/patterns/patterns/scale-3/p52-deterministic-sandwich/) | `translate_unit.py`: exact protected request → provider candidate → exact local checks | One unit per request initially; no provider tools or write authority. |
| [55 Boundary Screening](https://finalstatepress.com/patterns/patterns/scale-3/p55-boundary-screening/) | request minimization; adapter response size/schema/token validation; source text explicitly treated as data | Screen for secret leakage and injected instructions where configured; do not claim heuristic screening is foolproof. |
| [62 Structured Run Trace](https://finalstatepress.com/patterns/patterns/scale-3/p62-structured-run-trace/) + [63 Contracted Stage Chain](https://finalstatepress.com/patterns/patterns/scale-3/p63-contracted-stage-chain/) | typed attempts, state transitions, findings, stage receipts in `RunReport` | File-based run record; no cross-run memory. |
| [67 Classified Failure Recovery](https://finalstatepress.com/patterns/patterns/scale-3/p67-classified-failure-recovery/) | timeout/rate limit retry; auth/config stop; candidate mismatch bounded retry; validation defect repair/stop; uncertain publish reconcile by output digest | No blind retry of uncertain file effect. |
| [70 Fail-Closed Release Gate](https://finalstatepress.com/patterns/patterns/scale-3/p70-fail-closed-release-gate/) | `publish.py`: all eligible units accepted, all blocking checks passed, receipt digest current | Gate runs immediately before atomic replace. |

**Deliberate omissions and substitutions.** Pattern 11 (Constrained Markup Profile) is unnecessary because the input is already structured XML; a *processing profile* is still required by REQ-011. A full claims inventory and pattern 29's semantic fidelity claim would exceed the SRS's first-release capability; only structural/preservation checks are automatic, while language fidelity is a separate human pilot result. Pattern 30/72's real-destination quarantine is **not selected**: local same-directory temporary output satisfies the SRS's atomic export requirement but does not prove behavior inside the downstream importer. Pattern 71's per-run approval is not in the SRS; a translator's language review is recorded for pilot acceptance, not silently promoted into an export gate. This keeps the plan's authority and quality claims honest.

**Rejected alternative:** one model call that reads and rewrites raw XLIFF violates REQ-012/013/038 and the local preservation contract; it cannot supply the deterministic parse, code ledger, and independent export gate. The pattern composition is reviewed again if the input construct profile, importer, or release boundary changes.

Python patterns: **Adapter** isolates hosted/local provider transport; **Repository** owns reads and atomic publication; **Strategy** selects the versioned construct/schema profile; **State machine** prevents invalid unit transitions. These are used for contract clarity and testability, not as an extra abstraction layer for every function.

## 5. CLI and Service Architecture

CLI command: `xliff-ai translate INPUT --output OUTPUT --target-locale LOCALE --provider ID --profile PROFILE --retry-limit N --report REPORT`, with configured input-size, unit-count, response-size, and runtime limits. It prints counts and paths only by default; exit status `0` means validated output published, nonzero means no successful final publication (REQ-027–030). `api.run_translation(JobConfig) -> JobResult` gives Python callers the same path. No server process or GUI is planned.

The translator/localization engineer chooses the locale and provider. The CLI validates inputs and shows a report. The model may propose text only. The orchestrator decides eligibility and attempts; validators decide structural acceptance; the publisher alone can write final output. Provider configuration and prompts are versioned behavior owned by the project maintainer. Human reviewers decide pilot language quality and importer acceptance. There is no authority for the model to approve its own output or suppress a blocker.

```mermaid
stateDiagram-v2
    [*] --> Inventoried
    Inventoried --> Skipped: ineligible
    Inventoried --> Blocked: unsupported or ambiguous
    Inventoried --> Requested: eligible
    Requested --> Candidate: response
    Requested --> Blocked: failure budget exhausted
    Candidate --> Requested: rejected and retry allowed
    Candidate --> Accepted: token and code checks pass
    Candidate --> Blocked: rejected and budget exhausted
    Accepted --> Validated: document checks pass
    Accepted --> Blocked: document checks fail
    Validated --> Exported: atomic output published
```

## 6. Documentation Plan

`README.md`: setup with venv, `pip install -e '.[dev,docs]'`, CLI examples, data-handling statement, limits, and failure/report behavior. MkDocs Material (`mkdocs.yml`) provides `docs/context.md` (users, boundaries, pilot), `docs/design.md` (layers, contracts, decisions, Mermaid diagrams), `docs/profiles.md` (construct matrix and strict/transitional schemas), `docs/validation.md` (codes and preservation contract), `docs/operations.md` (credentials, run limits, recovery, reports), and `docs/api.md` (generated reference via mkdocstrings). Maintain a requirements-to-tests map in `docs/decisions.md` or a dedicated traceability page.

All public modules, classes, protocols, and consequential methods get Sphinx-compatible docstrings (`:param:`, `:return:`, `:raises:`) explaining purpose, caller contract, failures, side effects, framework integration, and extension points. Comments identify architectural invariants and nonobvious XLIFF rules; they do not narrate trivial lines. Generate and check docs in CI with `mkdocs build --strict`.

## 7. Testing and Coverage Plan

Use fake providers, temporary directories, and pinned XLIFF fixtures. `tests/unit` covers eligibility precedence, profile classification, token grammar/multiplicity, code pairing, state transitions, and preservation projection. `tests/contract` checks provider and report Pydantic schemas and adapter error mapping. `tests/integration` runs the CLI against multi-file/nested-group fixtures and checks output, report, exit status, pre-existing-output safety, and schema profiles. Include a provider timeout, rate limit, auth failure, malformed/oversize response, and interrupted write. Add per-code-form fixtures **when each form is declared supported**. The selected downstream application and human reviewer supply AC-09/10 pilot evidence separately; mocks cannot satisfy those criteria.

Target at least **90% line coverage and 85% branch coverage** for `src/xliff_ai`, measured with `pytest --cov=xliff_ai --cov-branch --cov-report=term-missing --cov-report=json`. `tools/check_coverage.py` reads the JSON report and fails CI below either threshold. Require a named passing test for every deterministic acceptance criterion AC-01–08; coverage percentages do not substitute for these tests. Review missed branches in parsing, token rejection, gate evaluation, and atomic failure handling. The pilot records importer outcome, translator review, and repair effort against the current and CAT workflows (AC-09/10), without assigning invented numerical thresholds.

| SRS criterion | Verification |
|---|---|
| AC-01 | Multi-file and nested-group integration fixture checks locale and one report row per unit. |
| AC-02 | Fake provider call count is zero for `translate=no`; unit override and unchanged XML are asserted. |
| AC-03 | Every profile-declared supported code form has an identity, native-content, pairing, and nesting fixture. |
| AC-04 | Four candidate fixtures separately exercise missing, duplicate, unknown, and malformed tokens. |
| AC-05 | Segmented and every other declared unsupported construct produces a blocker and no published output. |
| AC-06 | Invalid XML, locale conflict, and schema failure each preserve input and existing output digests. |
| AC-07 | Successful fixture records passing XML, schema, preservation, locale, identity, and code checks. |
| AC-08 | Timeout and interrupted-write tests show no partial output or credentials in report/logs. |
| AC-09 | Real import into named application plus separately recorded translator review; pilot evidence. |
| AC-10 | Same-file comparison of failed imports and repair effort against current and CAT workflows; pilot evidence. |

## 8. Implementation Plan Table

| Phase | Task | Files | Contract | Tests | Docs | Dependencies | Completion criterion |
|---|---|---|---|---|---|---|---|
| 0 | Decide pilot importer, real fixtures, provider/data policy, schema profile, existing-target behavior, preservation level, and numerical limits | `docs/decisions.md`, `docs/profiles.md` | versioned `ProcessingProfile` and `JobConfig` | fixture inventory review | context, decisions | SRS open questions | decisions recorded; unsupported real constructs listed |
| 1 | Scaffold Python package, venv instructions, Pydantic configuration, error enums, CLI shell, structured logging | `pyproject.toml`, `README.md`, `config.py`, `cli.py`, `contracts/*`, `domain/errors.py` | strict config/report models; no secrets in logs | config, CLI exit, redaction | README, API | phase 0 for provider settings | `pip install -e '.[dev,docs]'`, lint/type checks, tests pass |
| 2 | Secure XLIFF parser, pinned local XSDs, full inventory and profile classifier | `adapters/xliff_parser.py`, `schema_validator.py`, `application/inventory.py`, `domain/profile.py`, `schemas/*` | `SourceSnapshot`, `Inventory`, stable locations | malformed XML, DTD/XXE, multi-file/groups, strict/transitional, unsupported | profiles, validation | phase 1 | every unit/construct classified before provider call; AC-01/05/06 intake portions pass |
| 3 | Eligibility and unit ledger | `domain/eligibility.py`, `states.py`, `contracts/report.py` | `UnitDecision`, terminal reason codes | inheritance, unit override, existing target, duplicate IDs | design, code reference | phase 2 | AC-02 passes; no `translate=no` call or mutation |
| 4 | Token protection and candidate validation for declared supported forms | `domain/protection.py`, `domain/reconstruction.py` | `ProtectedUnit`, exact token ledger, code rules | missing/duplicate/unknown/malformed tokens; supported code fixtures; nesting/pairs | profile support matrix | phase 3 | AC-03/04 pass for every declared supported form |
| 5 | Provider port, pilot adapter, bounded request loop and typed failures | `ports/provider.py`, `adapters/provider_<selected>.py`, `application/translate_unit.py`, `prompts/*` | request/candidate/failure models, attempt IDs | fake adapter, timeout, auth, rate limit, retries, response limit | operations, API | phase 4; approved provider | no full XML or credentials cross/log boundary; retry exhaustion blocks |
| 6 | Local target builder and full validation stack | `adapters/xliff_writer.py`, `domain/preservation.py`, `application/validate.py` | `ProposedDocument`, `ValidationReceipt` tied to digest | locale conflict, source/metadata preservation, code relationships, schema and extension split | validation, design | phases 2–5 | AC-05–07 deterministic checks pass; validator has no mutation power |
| 7 | Atomic publication, report writer, CLI orchestration | `adapters/atomic_files.py`, `json_report.py`, `application/{publish,orchestrator}.py`, `api.py` | `PublishReceipt`, `RunReport`, CLI status | pre-existing output, fsync/replace failure, interruption, logging/secret checks | operations, README | phase 6 | AC-01–08 pass; output exists only for fully validated run |
| 8 | Docs, coverage gate, real pilot and evaluation | `mkdocs.yml`, `docs/*`, `tools/check_coverage.py`, `tests/integration/*` | pilot evidence record separated from machine checks | coverage thresholds, docs build; real import/review/baseline | all pages | phases 0–7; importer and reviewer | AC-09/10 recorded; thresholds and build pass; expansion decision documented |

## 9. Completion Report Template

| Phase | Planned criterion | Result: pass / fail / blocked | Evidence (test, report, commit, or pilot record) | Remaining work |
|---|---|---|---|---|
| 0–8 | Copy each row's completion criterion |  |  |  |

Report `pytest` count and failures; line and branch coverage with measured percentages; `mkdocs build --strict` result; each AC-01–10 status; selected provider/profile/schema versions; pilot importer/version and representative files; language-review result; current-workflow and CAT baseline comparison; and every unsupported construct or unresolved question. Mark AC-09/10 **blocked** until real pilot evidence exists. Do not report file export as proof of translation quality or importer compatibility.

### Assumptions and open questions

The SRS's one-document, one-locale, one-provider CLI scope governs the first release. The plan assumes a structured XML tree and logical preservation, as stated in SRS A-03. Before phase 0 closes, identify the intended importer/version; representative XLIFF files; permitted hosted/local provider; strict or transitional XSD and extension schemas; empty/partial target policy; byte preservation requirement; supported code forms in real files; limits, retention, and acceptable pilot baseline. These decisions change the profile, writer, and acceptance fixtures, so they remain explicit rather than invented.
