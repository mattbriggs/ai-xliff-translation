# How the XLIFF translation design applies the Final State Press patterns

**Status:** Design explanation, not an implementation audit. The workspace contains an [implementation plan](041-ai-xliff-implementation-plan.md), but no XLIFF application code. This document explains how that plan proposes to use the patterns. After coding, the team should replace proposed file references with verified links to code, tests, and run results.

## The problem the patterns address

The [XLIFF 1.2 SRS](/Users/mattbriggs/Library/CloudStorage/OneDrive-FinalStatePress/Documents/SRS/SRS-041-XLIFF-AI-Workflow/041-SRS.md) asks for a translation flow in which an AI provider returns candidate language while local code controls the XLIFF file. The difficult part is the boundary between those two kinds of work. An AI response may be linguistically useful while losing an inline code, changing a unit it should skip, or producing XML that a downstream importer rejects.

The design uses [*A Pattern Language for AI Content Systems*](https://finalstatepress.com/patterns/) to make that boundary explicit. The patterns specify what each operation may consume and produce, what evidence crosses a handoff, and what must pass before the output file is published. The Python modules in the implementation plan are proposed realizations of those semantic obligations. They are not themselves the patterns.

The selected root is [Content Engineering Pipeline (4)](https://finalstatepress.com/patterns/patterns/scale-1/p04-content-engineering-pipeline/). The plan realizes one narrow outcome: **a locally validated XLIFF file and a per-unit report**. Successful import and human judgment of translation quality remain separate pilot results. This boundary matters because schema validity cannot prove either one.

```mermaid
flowchart LR
    A[XLIFF input] --> B[Deterministic parse and inventory]
    B --> C[Eligibility and code protection]
    C --> D[Bounded AI translation request]
    D --> E[Candidate checks and local target construction]
    E --> F[Whole-file validation and unit accounting]
    F --> G{Export gate}
    G -->|pass| H[Atomic XLIFF output and report]
    G -->|block| I[Diagnostic report; prior output unchanged]
```

## Patterns that shape the workflow

### 1. Establish the source before asking the model

[Deterministic Parse Before AI (46)](https://finalstatepress.com/patterns/patterns/scale-3/p46-deterministic-parse-before-ai/) is realized by the proposed `adapters/xliff_parser.py` and `application/inventory.py`. The parser reads the source once, records its digest, checks that it is XLIFF 1.2 under the selected schema profile, and enumerates files, groups, units, existing targets, inline codes, namespaces, and extensions. The AI provider never interprets raw XML to decide which units exist or what may change. If parsing fails, the workflow stops before a provider request (SRS REQ-002–006, 038).

[Semantic Model in Schemas (8)](https://finalstatepress.com/patterns/patterns/scale-2/p08-semantic-model-in-schemas/) informs the shared contracts: XLIFF 1.2's pinned XML schemas define the file format, while Pydantic records define job configuration, inventory, requests, candidates, findings, and reports. A versioned processing profile states which XLIFF constructs local code can reconstruct. This is an application of the pattern to an existing XML standard; it does not create a new content taxonomy.

[Source Provenance Envelope (48)](https://finalstatepress.com/patterns/patterns/scale-3/p48-source-provenance-envelope/) is used in a limited, run-scoped form. The proposed stage receipts bind decisions and the final candidate to the input digest, parser/profile versions, and configuration fingerprint. That gives the report an account of what produced a target. The plan does not claim a full cross-run provenance ledger or a governed approval history.

### 2. Bound the AI operation

[Bounded AI Operation (51)](https://finalstatepress.com/patterns/patterns/scale-3/p51-bounded-ai-operation/) gives the provider one job: translate the protected text of one eligible unit for a specified locale. The request includes an opaque correlation ID and protected-code tokens. It does not include the complete XLIFF document, credentials in the payload, or any ability to edit or publish a file. The proposed `ports/provider.py` contract returns a candidate string or a typed failure (REQ-012–016, 036, 041).

[Deterministic Sandwich (52)](https://finalstatepress.com/patterns/patterns/scale-3/p52-deterministic-sandwich/) describes the code on either side of that call. Before it, `domain/protection.py` creates exact request text and a ledger of expected token occurrences. After it, local validators check the candidate's correlation ID, response size, token syntax and counts, code pairing, nesting, and profile-specific movement rules. A candidate that fails these checks is rejected or retried within the configured limit. A retry never relaxes the validator (REQ-014–019).

[Boundary Screening (55)](https://finalstatepress.com/patterns/patterns/scale-3/p55-boundary-screening/) contributes request minimization and checks at the provider boundary. Source text is treated as data, and responses are checked before reconstruction. The plan also calls for screening for secret leakage and instruction attempts where configured. This is a **limited application** of the pattern: the exact detectors and dispositions require a pilot data policy and tests. The design cannot claim that screening alone prevents every malicious instruction or disclosure.

### 3. Keep file changes small and accountable

[Minimal Governed Mutation (25)](https://finalstatepress.com/patterns/patterns/scale-2/p25-minimal-governed-mutation/) informs `adapters/xliff_writer.py`. The intended changes are narrowly defined: add a target to an eligible unit and set compatible `target-language` values on applicable `<file>` elements. Each target operation names its unit and expects the original target state seen during inventory. Local code checks that precondition before applying the operation to a working copy. The source file remains unchanged (REQ-005, 017, 020–021). The CLI invocation authorizes the requested translation run; the SRS does not require separate human approval for each unit.

[Correspondence Before Difference (28)](https://finalstatepress.com/patterns/patterns/scale-2/p28-correspondence-before-difference/) shapes `domain/preservation.py`. The validator first matches input and output files and units by identity, then checks their structure and content. It permits only newly created targets and the intended locale attributes to differ. This avoids treating one inserted target as a cascade of unrelated positional differences. If an identity is missing or ambiguous, the check reports a blocker rather than guessing (REQ-021, 039).

### 4. Make every handoff and final decision checkable

[Contracted Stage Chain (63)](https://finalstatepress.com/patterns/patterns/scale-3/p63-contracted-stage-chain/) connects parsing, inventory, eligibility, protection, translation, reconstruction, validation, and publication. Each stage produces a typed artifact or receipt. The next stage checks its identity, version, input digest, and findings before proceeding. A changed input or profile makes downstream receipts stale. The plan uses a fixed stage order, with explicit eligible, skipped, and blocked branches; it does not need an autonomous runtime planner.

[Structured Run Trace (62)](https://finalstatepress.com/patterns/patterns/scale-3/p62-structured-run-trace/) is represented by typed attempt records, unit states, findings, and validation outcomes in the run report. The report can explain which units were skipped, which candidates were rejected, and which checks blocked export. It records provider identity and hosted/local handling without placing credentials or routine source and candidate text in logs (REQ-015, 026, 030–032, 035).

[Classified Failure Recovery (67)](https://finalstatepress.com/patterns/patterns/scale-3/p67-classified-failure-recovery/) prevents a single retry rule from handling every failure. A transient timeout or rate limit may be retried within the finite budget. Authentication or configuration failure stops the run. A malformed candidate can be retried without weakening token checks. A failed schema or preservation check blocks export. An uncertain publication result is reconciled against the output digest before any repeat write (REQ-016, 024–025, 034).

[Atom Accounting (47)](https://finalstatepress.com/patterns/patterns/scale-3/p47-atom-accounting/) and [Strict Coverage Gate (69)](https://finalstatepress.com/patterns/patterns/scale-3/p69-strict-coverage-gate/) are adapted to the SRS's unit scope. Every `<trans-unit>` receives a reportable disposition: skipped with a reason, blocked with a reason, or accepted and exported. Every eligible unit must have an accepted candidate before export. This accounting proves that no unit silently disappeared from the workflow. It does **not** prove that the translation retained every nuance of meaning (REQ-024, 035).

[Schema Conformance Validation (27)](https://finalstatepress.com/patterns/patterns/scale-2/p27-schema-conformance-validation/) supplies the structural proof. The proposed `application/validate.py` checks the whole candidate against the selected XLIFF schema profile, identity and locale rules, code relationships, and the preservation contract. Validation reports findings but does not repair the content it certifies. Core XLIFF schema results and extension-vocabulary results remain distinct (REQ-022–023, 040).

[Fail-Closed Release Gate (70)](https://finalstatepress.com/patterns/patterns/scale-3/p70-fail-closed-release-gate/) is the last decision before `application/publish.py` replaces the output path. It requires a current validation receipt for the exact candidate, a terminal disposition for every unit, accepted candidates for all eligible units, and no blocking finding. If any required evidence is missing, no final file is published. The writer uses a same-directory temporary file and atomic replacement so a failed run does not leave a partial or overwritten output (REQ-024–025, 034).

## How the patterns are composed

The [composition method](https://finalstatepress.com/patterns/using/compose-a-solution/) asks the designer to select a small language for the actual project. Here, the root pattern organizes the work; the source and model patterns define trustworthy inputs; the bounded-operation patterns contain the AI call; mutation and comparison patterns define allowable file changes; stage, trace, and recovery patterns explain the path; and coverage, schema, and release gates decide whether output may appear. The implementation plan records proposed contracts, authorities, and failure destinations for those handoffs.

The composition is intentionally narrower than the entire pattern catalog:

| Pattern or capability | Why it is outside the first-release claim |
|---|---|
| Constrained Markup Profile (11) | The source is already XLIFF XML. A construct-processing profile is still necessary, but Markdown-style markup constraints are not. |
| Claims Inventory (17) and Semantic Fidelity Validation (29) | Automated checking of translation meaning is outside the SRS's first release. Translator review is a separate pilot result. |
| Governed Promotion (30) and Quarantine Before Promotion (72) | The local temporary file protects atomic export. It is not a test inside the downstream importer, whose identity and behavior are still open questions. |
| Human Approval Checkpoint (71) | The SRS does not require per-run human approval before writing a validated local file. Human language review is required for pilot acceptance. |
| Agent planning, delegation, retrieval, and memory patterns | The workflow has one known local path and one bounded provider operation. Adding those mechanisms would not close a stated SRS requirement. |

The rejected design is a single prompt that reads and rewrites raw XLIFF. It would give the model control over file structure and erase the independent record needed to check preservation, code integrity, and unit coverage. It violates the SRS's provider and local-editing boundaries (REQ-012–013, 038–039).

## Evidence needed after implementation

This document can become an implementation account when each claim is tied to working code and tests. The coding agent should add links to the concrete modules named above and record the following evidence:

| Pattern claim | Evidence to attach |
|---|---|
| Deterministic parse and schema model | Parser/profile source, pinned schema provenance, malformed XML and unsupported-construct fixtures. |
| Bounded AI operation and deterministic checks | Request/candidate schemas, fake-provider tests, token mismatch and retry results. |
| Minimal mutation and correspondence | Before/after XLIFF fixtures and preservation tests, including existing-target and locale conflicts. |
| Stage chain, trace, and recovery | Example machine-readable report, attempt IDs, classified provider failures, and interrupted-run test. |
| Unit coverage and release gate | Tests showing that one missing eligible candidate or one blocking finding prevents final output. |
| Schema validation and atomic publication | Selected-profile XSD results and tests showing a pre-existing output remains unchanged on failure. |

The [implementation plan](041-ai-xliff-implementation-plan.md) maps these checks to SRS acceptance criteria AC-01 through AC-08. AC-09 and AC-10 require representative files, a named downstream importer, a translator's review, and a comparison with current and CAT workflows. Until those pilot results exist, the truthful outcome is a structurally validated local export, not proven translation quality or importer compatibility.
