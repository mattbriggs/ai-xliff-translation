# Pattern note: The implementation talks back to the language

**Status:** Proposed follow-up note, using the [XLIFF 1.2 SRS](/Users/mattbriggs/Library/CloudStorage/OneDrive-FinalStatePress/Documents/SRS/SRS-041-XLIFF-AI-Workflow/041-SRS.md) and its AI translation workflow as an example. It is not a numbered pattern or a report of a completed implementation. The [implementation plan](041-ai-xliff-implementation-plan.md) and [pattern application explanation](041-patterns-application.md) describe a design; application code and pilot evidence are not present in this workspace.

## The question

A pattern language can generate a design. What does the finished system give back to the language?

The answer is more than a link to a repository. A working component shows that an arrangement can be built. Its tests show which invariants the component enforces. Failures reveal where the arrangement, its composition, or the surrounding domain rules are incomplete. Operators and translators can tell us whether the arrangement makes the work more trustworthy and easier to manage. Each observation bears on a different claim.

[Test a Pattern Against Life](https://finalstatepress.com/patterns/stewardship/test-a-pattern-against-life/) identifies two empirical claims in a pattern: the problem occurs in the stated context, and the proposed arrangement resolves it there. [Evidence and Promotion](https://finalstatepress.com/patterns/stewardship/evidence-and-promotion/) separates an implementation example from operational measurement, independent reproduction, lived comparison, and a counterexample. The XLIFF workflow can eventually supply several of these kinds of evidence, but its plan alone supplies design evidence.

The forces run in both directions:

- Patterns must remain general enough to serve multiple substrates, while implementations expose details the general statement may have missed.
- Tests can show that a component enforces an invariant, while only use in context shows whether that invariant resolves the human and operational problem.
- A shared language should learn from counterexamples, while a single bug or local policy decision should not rewrite a general pattern.
- Useful evidence needs enough detail to be checked, while XLIFF files, provider responses, and client workflows may not be publishable.

**Proposed arrangement:** bind each implementation to a versioned solution manifest, collect evidence against named pattern claims, classify each finding by its proper level, and submit only generalizable findings to the language's review process. Keep the underlying code and tests as references when their rights and sensitivity permit.

## The objects and the grammar

The feedback loop has four objects:

1. **Pattern record.** A reusable statement of context, problem, forces, arrangement, costs, failures, and relationships. The [pattern template](https://finalstatepress.com/patterns/stewardship/pattern-template/) stores these fields in YAML.
2. **Solution manifest.** A selection and composition of patterns for one bounded outcome. It fixes guards, substitutions, artifact handoffs, authority, state, budgets, and failure destinations under the [composition grammar](https://finalstatepress.com/patterns/using/composition-grammar/).
3. **Implementation.** Code, configuration, tests, and operational procedures that realize the manifest. One component may carry several patterns; one pattern may appear in several components.
4. **Application evidence.** Observations tied to the exact implementation, manifest version, context, and pattern claim they test. This is a proposed companion object, not a field already required by the published pattern template.

The manifest maps a general arrangement to a particular system. Evidence travels back along that map. It may change the implementation, the manifest, an individual pattern record, or the grammar that composes records. Those are distinct destinations; changing a shared pattern to fix one local bug would make the language less useful.

```mermaid
flowchart LR
    P[Pattern records] --> M[Solution manifest]
    M --> I[Implementation]
    I --> E[Tests, traces, pilot results, lived experience]
    E --> C{Classify the finding}
    C -->|code defect| I
    C -->|composition gap| M
    C -->|pattern evidence| P
    C -->|grammar gap| G[Composition grammar]
    G --> M
```

## An instance: AI translation of XLIFF

The planned workflow parses XLIFF locally, inventories every unit, protects inline codes, asks a provider for candidate text, reconstructs targets locally, validates the complete file, and publishes only after a release gate passes. It draws especially on [Deterministic Parse Before AI (46)](https://finalstatepress.com/patterns/patterns/scale-3/p46-deterministic-parse-before-ai/), [Bounded AI Operation (51)](https://finalstatepress.com/patterns/patterns/scale-3/p51-bounded-ai-operation/), [Deterministic Sandwich (52)](https://finalstatepress.com/patterns/patterns/scale-3/p52-deterministic-sandwich/), [Atom Accounting (47)](https://finalstatepress.com/patterns/patterns/scale-3/p47-atom-accounting/), [Contracted Stage Chain (63)](https://finalstatepress.com/patterns/patterns/scale-3/p63-contracted-stage-chain/), and [Fail-Closed Release Gate (70)](https://finalstatepress.com/patterns/patterns/scale-3/p70-fail-closed-release-gate/).

Consider four possible observations after the system is built:

| Observation | First diagnosis | Feedback destination |
|---|---|---|
| Every `<trans-unit>` has a final disposition, yet a protected inline code disappears. | The ledger's unit is too coarse for the obligation it claims to cover. | Add code-level accounting to the XLIFF manifest and tests. If the same ambiguity recurs across substrates, clarify Atom Accounting's guidance on choosing an atom. |
| The local gate passes, but the intended importer rejects the output. | The gate proved local structural validity, while the claimed outcome may require destination compatibility. | Correct the outcome and destination in the manifest; add an importer pilot gate. This is not evidence against the release-gate pattern if the destination was omitted from its application. |
| Exact token checks prevent damaged XML but cause frequent retries and manual repair. | The arrangement may resolve corruption while imposing a cost its design underestimated. | Measure rejection and repair rates, revise the local token contract, and contribute a cost or failure-mode observation to the relevant pattern record if it generalizes. |
| Structurally valid files still contain misleading translations. | Structural proof cannot establish semantic fidelity. | Keep the output labeled as candidate language; add a governed language-review operation if the release claim expands. Record whether this was a composition omission rather than a missing pattern. |

These observations are **test cases for the language**, not prewritten conclusions. The XLIFF implementation may confirm the planned boundaries, expose a poor adaptation, or show that a different arrangement works better.

## A proposed application-evidence record

An application record should let a reviewer move from a pattern claim to its instance and back. The following YAML is illustrative; it is not an official Final State Press schema.

```yaml
application_id: xliff-translation/fsp-52/001
pattern: FSP-52
pattern_edition: "Seed Edition 1.0"
manifest_version: "to record"
implementation_revision: "to record"
context:
  task: translate one eligible XLIFF 1.2 unit
  boundary: provider proposes text; local code owns XML
  profile: "to record"
claim_tested: exact construction and validation prevent invalid candidates from propagating
realization:
  components: ["domain/protection.py", "application/translate_unit.py"]
  variation: "to record"
evidence:
  tests: ["to link"]
  run_traces: ["to link or summarize without source text"]
  pilot_measurements: ["to link"]
  lived_comparison: ["to link"]
observed_result: "unmeasured"
counterexample: null
classification: "pending"
proposed_destination: "implementation | manifest | pattern | grammar | none"
rights_and_disclosure: "review before sharing"
```

The record needs enough provenance to separate a parser defect from a failed pattern claim. It should reference protected or confidential artifacts rather than copying source text or provider responses into a public pattern record. The published stewardship guidance asks contributors to identify evidence type, context, limits, and rights before proposing a change. [A Seed, Not a Monument](https://finalstatepress.com/patterns/stewardship/a-seed-not-a-monument/)

## How to classify a finding

1. **Check the realization.** Was the pattern actually implemented as selected? A missing validator or bypassed gate is an implementation defect, not a counterexample to the pattern.
2. **Check the composition.** Did the manifest state the right outcome, atom, destination, handoff, and authority? If the XLIFF gate checked local XML but the team claimed importer compatibility, the composition overclaimed.
3. **Check the domain rule.** Does XLIFF require an additional rule for `translate` inheritance, inline-code pairing, schema variants, or extension content? Some obligations belong in the local processing profile rather than in a general pattern.
4. **Test the pattern claim.** If the arrangement is present, the context matches, and the problem persists or a new force dominates, record a counterexample or a narrower context. Compare with a credible alternative where possible.
5. **Test the grammar.** If competent independent designers repeatedly miss the same obligation or invent the same missing handoff, the composition rules or pattern network may need revision. The site's [generative-capacity test](https://finalstatepress.com/patterns/stewardship/test-generative-capacity/) distinguishes record, network, composition, and generative validity.

A change to the shared language is a reviewed proposal, not an automatic result of a failed run. The [change procedure](https://finalstatepress.com/patterns/stewardship/propose-a-change/) allows evidence-only contributions, revisions, contradictions, and competing patterns. Review may keep a record as it is, narrow its context, add a failure mode, split it, or retire it.

## What the XLIFF project could contribute

The first contribution is a **worked composition**: a versioned manifest showing how a general content-engineering language becomes a conservative local translation flow, including the patterns deliberately omitted. The second is an **implementation example** with code and tests that demonstrate the handoffs and gates. The third is **operational and lived evidence** from representative files: unsupported-construct frequency, candidate rejection and retry rates, failed imports, manual repair effort, and whether translators and localization engineers can understand and trust the report.

For a stronger test of the grammar itself, give the XLIFF SRS to two designers independently, ask each to compose a solution without an expected diagram, and compare where they disagree or become stuck. A repeated gap is more informative than a single implementation choice. This follows the site's [test of generative capacity](https://finalstatepress.com/patterns/stewardship/test-generative-capacity/).

The central rule is simple: **preserve the difference between “we built it,” “it passed its checks,” and “it improved the work.”** Each statement requires different evidence. The implementation talks back to the language when those observations are recorded with their context, classified at the right level, and allowed to change the language when the evidence warrants it.
