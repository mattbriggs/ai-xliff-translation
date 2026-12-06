# Six Thinking Hats Review: Reliable AI Translation of XLIFF 1.2

## Source Summary

The two-pager addresses a failure in AI-assisted localization: fluent translations can still produce XLIFF files that fail validation or import because codes, identifiers, or structure have changed.

It proposes a pipeline that parses the file, sends bounded translatable content to a chosen provider, rebuilds `<target>` elements under local control, and exports only after validation. Translators, localization engineers, and downstream CAT or build tools all depend on the result. The central constraint is that a structurally valid file may still contain poor translations or fail in its intended importer.

## Proposed Solution in One Sentence

Use AI to propose translations while a local pipeline controls XLIFF editing, code preservation, validation, and export.

## Hat 1: White Hat — Facts, Evidence, and Unknowns

### What We Know

- The proposal assumes well-formed, untranslated XLIFF 1.2 input and one target locale.
- It calls for checks beyond XML and schema validation, including code relationships and source invariants.
- XLIFF 1.2 supports multiple `<file>` elements, grouped translation units, inline elements, and strict and transitional schemas. [OASIS XLIFF 1.2 specification](https://docs.oasis-open.org/xliff/v1.2/os/xliff-core.html).

### What We Do Not Know

- Which application must import the output, or which XLIFF constructs its real files contain.
- Whether preservation means equivalent XML or identical bytes outside translated targets.
- Which provider is acceptable for the first version, and whether source text may leave the local environment.
- The current frequency and causes of failed imports.

### Evidence Needed

- Representative files, including difficult inline codes, segmentation, extensions, and `translate="no"` cases.
- A measured baseline of import failures and manual repair effort.
- Successful validation **and import** of translated samples into the intended application.

## Hat 2: Red Hat — Intuition, Feelings, and Reactions

### Positive Reactions

- Keeping the model away from file structure feels reassuring.
- A visible validation report could give translators confidence to review language instead of repairing XML.

### Concerns and Discomforts

- “Validated” may sound like a promise of translation quality that the workflow cannot make.
- Strict rejection of unusual files may feel frustrating if those files are common in practice.

### Stakeholder Reactions

- Localization engineers may welcome predictable imports but worry about maintaining edge cases.
- Translators may welcome provider choice while resisting extra review steps.
- Owners of sensitive content may be uneasy about hosted providers even when the file structure is protected.

## Hat 3: Black Hat — Risks, Weaknesses, and Failure Modes

### Main Risks

| Risk | Why It Matters | Severity |
|---|---|---|
| Codes are preserved but placed incorrectly | Identity and pairing checks alone may miss a change in meaning or rendering. | High |
| Output passes validation but fails import | The downstream application is the practical acceptance test. | High |
| The parser or writer changes unsupported content | Extensions, namespaces, or serialization details may matter to the importer. | High |
| Sensitive text reaches a hosted provider | Structural protection does not address disclosure of source content. | High |
| Scope grows across providers and XLIFF variants | Adapter and edge-case maintenance could outweigh the initial benefit. | Medium |

### Failure Modes

- A unit is skipped or translated despite inherited `translate="no"`.
- A retry produces a different target without a clear record of which version was accepted.
- A translated unit passes structural checks but violates terminology, length, or meaning constraints.

### Weak Assumptions

- The representative files will cover the constructs encountered in production.
- An existing CAT workflow cannot meet the need at lower cost.
- The proposed protected-token method will permit enough word order flexibility for the target languages.

## Hat 4: Yellow Hat — Value, Benefits, and Upside

### Strongest Benefits

- The workflow creates a clear boundary between candidate language and protected file structure.
- Repeatable checks could reduce rejected files and manual XML repair.
- A per-unit record could focus human review on failures and uncertain translations.

### Strategic Upside

- A provider-neutral adapter may allow quality, cost, and data-handling choices without changing the file safeguards.
- The same validation approach could make importer failures easier to diagnose.

### Why This May Be Worth Doing

If real files show recurring structural damage from AI translation, a bounded pipeline addresses that failure directly while preserving room for human language review.

## Hat 5: Green Hat — Alternatives, Variations, and Creative Extensions

### Alternative Approaches

| Alternative | When It Fits | Tradeoff |
|---|---|---|
| Configure an existing CAT tool | It already supports the required provider and importer. | Less control over provider choice and custom checks. |
| Build a narrow adapter for one provider | Failures come chiefly from one output format. | May not generalize to other providers. |
| Build the proposed pipeline for one importer | Diverse structural failures require controlled editing. | Requires ongoing XLIFF maintenance. |

### Improvements to the Proposed Solution

- Define the preservation contract before choosing a writer.
- Record why each unit was translated, retained, retried, or rejected.
- Treat importer compatibility and language review as separate acceptance results.
- Compare the prototype against an existing CAT workflow on the same files.

### Minimum Viable Version

Use one provider, one target locale, one intended importer, and a small set of real files. Translate eligible units, report rejected units, validate the output, and confirm a successful import.

## Hat 6: Blue Hat — Process, Decision, and Next Steps

### Overall Assessment

The proposed boundary between translation and file editing is sound. Its value and implementation cost depend on real input files, the preservation requirement, and the importer’s behavior. The two-pager identifies these uncertainties but cannot resolve them from the stated assumptions.

### Decision Guidance

**Run a small test first.** A one-provider prototype can establish whether controlled editing prevents the observed failures. Require a successful downstream import and a language review before deciding to expand provider or format support.

### Next Steps

1. Gather representative files, the target importer, and a baseline of current failures.
2. Set the preservation and provider data-handling requirements.
3. Run the narrow prototype and compare its results with an existing CAT workflow.

## Cross-Hat Tensions

| Tension | Hats Involved | Meaning |
|---|---|---|
| Strong structural safeguards can restrict natural phrasing. | Yellow vs. Black | Code protection must be tested against translation quality. |
| A custom pipeline offers control, but its need is unproven. | Yellow vs. White | Measure current failures and compare an existing tool first. |
| Strict rejection builds trust but may slow routine work. | Red vs. Black | Rejected units need a clear, usable review path. |

## Final Recommendation

**Recommendation:** Test the pipeline on representative files with one provider and the intended importer, then expand only if it reduces real failures without creating unacceptable language-review or maintenance costs.