# Validation

## Checks (recorded by name in every report)

| Check | Scope | Meaning |
|---|---|---|
| `xml_wellformed` | local | Output re-parses securely. |
| `core_schema` | core_xliff | Output passes the selected XLIFF 1.2 XSD. |
| `extension_vocabulary` | extension | `NOT_VALIDATED` when extension namespaces exist. Never claimed valid. |
| `preservation` | local | Equivalent XML outside authorized changes. |
| `locale` | local | Every `<file>` has the requested `target-language`. |
| `unit_identity` | local | Same `(file, unit id)` set, each unique. |
| `code_relationships` | local | Built targets re-checked against source: identity, attributes, native content, pairing, nesting. |

Checks not reached are `NOT_RUN`. The validator reports; it never repairs.

## Preservation contract

Equivalent XML, not byte identity (SRS A-03). Files and units are matched by stable identity
first; then new targets (or content filled into an empty target) and `target-language` are
projected out, and the rest is compared: names by namespace URI, attributes, text, tail text,
comments, processing instructions, order. Output is always UTF-8; the XML declaration quote
style may differ.

## Reason codes

SRS 8.3: `INVALID_XML`, `INVALID_XLIFF`, `UNSUPPORTED_CONSTRUCT`, `INELIGIBLE_EXISTING_TARGET`,
`LOCALE_CONFLICT`, `PROVIDER_FAILURE`, `TOKEN_MISMATCH`, `CODE_RELATIONSHIP_FAILURE`,
`PRESERVATION_FAILURE`, `SCHEMA_FAILURE`, `EXTENSION_VALIDATION_UNAVAILABLE`, `OUTPUT_FAILURE`.

Additions: `TRANSLATE_NO`, `EMPTY_SOURCE`, `NO_TRANSLATABLE_TEXT`, `EMPTY_TARGET_UNRESOLVED`,
`DUPLICATE_UNIT_ID`, `TOKEN_COLLISION`, `INVALID_CANDIDATE`, `LIMIT_EXCEEDED`,
`INPUT_UNREADABLE`, `RUN_ABORTED`.

Candidate rejections use specific check names: `token_missing`, `token_duplicate`,
`token_unknown`, `token_malformed`, `code_nesting`, `code_pairing`, `candidate_empty`,
`candidate_xml_chars`, `correlation_mismatch`, `limit_response_chars`.

Schema findings carry line, error type, and XPath only, so reports do not leak document text.
