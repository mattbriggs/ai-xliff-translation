# Reliable AI Translation of XLIFF 1.2 Files

## 1. Problem

An AI translation service can produce fluent text while changing XLIFF tags, placeholders, identifiers, or file structure. The resulting file may fail validation or break when imported into the system that uses it.

### Working Assumptions

- The input is a well-formed, untranslated XLIFF 1.2 file.
- The user supplies one target locale and selects a supported translation provider or local model.
- A usable output must retain the input’s structural content and pass validation before delivery.

### Five Whys Analysis

1. **Why?** Translated files become unusable when protected markup or structure changes.
2. **Why?** A model may treat XML and inline codes as text it can rewrite.
3. **Why?** Sending the whole file gives the model control over content outside the translation.
4. **Why?** Translation and XLIFF editing have been combined into one unverified step.
5. **Why?** The workflow lacks a defined boundary between translatable text and protected file data.

### Condensed Problem Analysis

XLIFF stores more than sentences. A translation unit can contain inline codes that represent formatting or other content in the original document. Its `<source>` and `<target>` elements can contain several kinds of these codes, including paired elements and placeholders. [OASIS XLIFF 1.2 specification](https://docs.oasis-open.org/xliff/v1.2/os/xliff-core.html).

The central need is controlled file editing: accept translated language from a provider, but create and verify the XLIFF output within the workflow.

### Problem Statement

People translating XLIFF 1.2 files need to choose a target locale and translation service without risking damage to the file their localization tools must import. Without structural protection and validation, they must inspect or repair output manually and cannot rely on the translated file.

## 2. Context

```mermaid
mindmap
  root((XLIFF translation workflow))
    Actors
      Translator
        Review text and terminology
      Localization engineer
        Import usable files
    Existing systems
      XLIFF 1.2 input
      Translation providers
      CAT and build tools
    Related concerns
      Inline codes
      Locale metadata
      Nontranslatable units
      Provider data policies
    Risks
      Missing or reordered codes
      Invalid XML
      Incorrect translation
      Unsupported extensions
    Opportunities
      Provider choice
      Repeatable validation
      Focused human review
```

### Context Analysis

A file may contain multiple `<file>` elements and translation units with different constraints. The workflow must respect `translate="no"` and the inherited setting on groups. It must also keep identifiers and source content intact. [OASIS XLIFF 1.2 specification](https://docs.oasis-open.org/xliff/v1.2/os/xliff-core.html).

The provider choice affects cost, privacy, availability, and translation quality. A common adapter can give each provider the same bounded translation request and return format.

Structural validity alone does not establish translation quality. Terminology, tone, length limits, and meaning still need review, particularly for text embedded within inline structures.

The importing application is the practical acceptance test. XLIFF schema validation should be supplemented with checks for preserved content and a sample import into the intended downstream tool.

## 3. Solution

### Proposed Solution

Build a configurable translation pipeline that parses XLIFF 1.2, identifies eligible text, and sends only bounded translation content to the selected provider. The pipeline constructs `<target>` content from the response while restoring protected inline codes itself. It exports a file only after validation succeeds.

### Solution Principles

- Keep the source file and structural metadata outside the model’s control.
- Preserve inline code identity and enforce valid pairing and placement.
- Fail visibly on unsupported content or a failed check; retain the original input.

### Expected Benefits

- Fewer files rejected by localization tools.
- Choice among hosted and local translation providers.
- Review focused on language quality and flagged units.

### Tradeoffs

- Protecting codes limits how freely a model can reorder a sentence.
- Strict validation may require manual handling of unusual files.
- Provider behavior and translation quality will still vary.

## 4. Implementation

### Implementation Overview

Use a local XLIFF parser and writer with a provider-neutral translation adapter. Keep an immutable input copy and a per-unit record of codes, constraints, translation attempts, and validation results.

### Suggested Architecture or Workflow

```mermaid
flowchart TD
  A[Input XLIFF and target locale] --> B[Parse and inventory units]
  B --> C[Select eligible text and protect codes]
  C --> D[Translate through chosen provider]
  D --> E[Rebuild target content]
  E --> F{Validate}
  F -- Pass --> G[Export XLIFF and report]
  F -- Fail --> H[Flag unit for retry or review]
```

### Implementation Steps

1. Parse the input securely; verify XLIFF 1.2 and inventory files, units, inline codes, namespaces, and extensions.
2. Select untranslated units, respecting `translate` settings and any existing content that must be retained.
3. Represent inline codes as protected tokens, translate eligible text through the selected provider, and reject responses with missing, duplicated, or invalid tokens.
4. Insert `<target>` content, set each applicable `<file>` element’s `target-language`, and preserve all unrelated content.
5. Validate XML, the appropriate XLIFF 1.2 schema, code relationships, identifiers, and source invariants. Test representative output in the intended importer.

### Technical Notes

- XLIFF 1.2 has strict and transitional schemas; choose validation according to the input and supported extensions. Schema validation alone does not verify that a translation retained every required code. [OASIS XLIFF 1.2 specification](https://docs.oasis-open.org/xliff/v1.2/os/xliff-core.html).
- Treat paired codes, segmented text, and translatable `<sub>` content explicitly. Flag constructs the pipeline cannot safely reconstruct.
- Define whether “preserve the file” means equivalent XML structure or identical bytes outside targets; the latter requires a more restrictive writing method.

### Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Inline code lost or misplaced | High | Compare code identities and pairing before export |
| Valid XML with poor translation | Medium | Provide unit review and terminology checks |
| Provider exposes sensitive text | High | Show the selected provider and support a local model |
| Unusual XLIFF extension fails downstream | Medium | Preserve it, flag unsupported cases, and test importer compatibility |

## 5. Discussion

### Interpretation

The reliability problem sits at the boundary between language generation and file editing. A model can supply candidate translations; the workflow must own the document structure and decide whether each candidate is safe to insert.

### Challenge the Frame

| Challenge Question | Why It Matters |
|---|---|
| What assumption would most change the solution if false? | If byte-for-byte preservation is required, the writer design changes. |
| What has the analysis made seem inevitable? | A custom pipeline; an existing CAT tool may already meet the need. |
| What alternative problem definition might produce a different solution? | If import failures come from one provider’s output format, a narrower adapter may suffice. |
| What constraint is binding: money, time, labor, risk, knowledge, authority, tools, or attention? | It determines how much review and provider support to build first. |
| What would make the solution fail in practice? | Passing validation while producing text the downstream tool cannot use. |
| What is the smallest useful version of success? | One provider translates a representative file and passes validation and import. |

The proposed approach remains strong, provided importer compatibility is tested alongside formal validation.

### Alternatives Considered

| Alternative | Strength | Weakness |
|---|---|---|
| Send the whole XLIFF file to a model | Quick to prototype | Gives the model control over protected structure |
| Use an existing CAT translation workflow | Mature editing and review features | May limit provider choice or configuration |
| Build the bounded translation pipeline | Direct control over providers and checks | Requires maintenance of XLIFF edge cases |

### Open Questions

- Which downstream application must import the translated file?
- Must non-target bytes remain identical, or is equivalent XML structure sufficient?
- Which provider should the first version support, and may text leave the local environment?

### Recommended Next Step

Collect a small set of real input files and their expected importer. Build a one-provider prototype that translates eligible units, validates the output, and successfully imports a representative file.