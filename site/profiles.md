# Processing profile

Profile `conservative-text-and-codes` v1.0.0. Every construct named in REQ-011 is classified;
**anything not listed is unsupported**, never silently processed. The table below is the
output of `xliff-ai profile --format markdown`.

| Construct | Support | Note |
|---|---|---|
| plain text | supported | Sent to the provider with tokens. |
| g | supported | Open and close tokens; must nest properly. |
| x | supported | Standalone token. |
| ph | supported | Standalone token; native content stays local. |
| bpt/ept | supported | Paired tokens; pairing by `rid`, else `id`. |
| bx/ex | supported | Paired tokens; pairing by `rid`, else `id`. |
| segmented content | unsupported | `seg-source` or `mrk mtype="seg"`. |
| sub | unsupported | Translatable sub-flow inside a code. |
| it | unsupported | Isolated code; no pairing partner to verify. |
| mrk | unsupported | Annotation markers are not reconstructed. |
| merged translations | unsupported | `group merged-trans="yes"`. |
| binary units | unsupported | `bin-unit` and units nested in it. |
| extension in translatable content | unsupported | Non-XLIFF element inside an eligible `trans-unit`. |
| extension elsewhere | supported | Preserved and verified by the preservation check; vocabulary is **not** validated. |
| comment or PI in source | unsupported | |
| any other element in source | unsupported | Unclassified. |

An unsupported construct blocks only when it affects an **eligible** unit. Inside a
`translate="no"` unit or a unit with an existing target it is left untouched. `bin-unit`
always blocks.

## Schema profiles

`transitional` (default) and `strict` are the pinned OASIS schemas
(`src/xliff_ai/schemas/xliff_1_2/`, checksums in `PROVENANCE.json`, verified before use). They
differ: for example, strict rejects an extension element inside a `trans-unit`. XLIFF 1.2
itself forbids foreign elements inside `<source>` and duplicate `trans-unit` ids in a file, so
those fail at intake as `INVALID_XLIFF` before classification.
