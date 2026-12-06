# Context

**Users.** Translators choose a locale and provider and investigate flagged units.
Localization engineers read the report and import the output into a CAT or build tool.

**Boundary.** Only a bounded request (protected text, locales, expected tokens, opaque
correlation ID) crosses to the provider. The provider never receives the document, unit IDs,
notes, or native code content, and has no operation that writes XLIFF.

```mermaid
flowchart LR
    U[Engineer] --> P[xliff-ai CLI]
    P --> X[Input XLIFF 1.2 - read only]
    P --> A[Provider adapter]
    A --> M[Local model or script]
    P --> V[Local validators]
    P --> O[Validated XLIFF + JSON report]
    O --> I[Downstream importer - not integrated]
```

**What a successful run proves.** Structure: the output is well-formed, passes the selected
core XLIFF 1.2 schema, preserves the input outside new targets, and every protected code
survived. **What it does not prove:** translation quality, or that any importer accepts the
file. Those are pilot gates (AC-09, AC-10); see [Pilot](pilot.md).
