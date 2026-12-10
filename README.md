# xliff-ai: reliable AI translation of XLIFF 1.2

[![GitHub stars](https://img.shields.io/github/stars/mattbriggs/ai-xliff-translation)](https://github.com/mattbriggs/ai-xliff-translation/stargazers)
[![GitHub issues](https://img.shields.io/github/issues/mattbriggs/ai-xliff-translation)](https://github.com/mattbriggs/ai-xliff-translation/issues)
[![GitHub last commit](https://img.shields.io/github/last-commit/mattbriggs/ai-xliff-translation)](https://github.com/mattbriggs/ai-xliff-translation/commits/main)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)](pyproject.toml)

`xliff-ai` is a local Python command-line tool that translates eligible text in **one XLIFF 1.2
file into one target locale** using **one configured provider**. A provider (a local model or
script) only *proposes* a string for each unit. Parsing, eligibility, code protection,
`<target>` construction, validation, and publication all stay on your machine, and anything the
tool cannot handle safely is **blocked**, not guessed at.

Key terms:

* **Eligible unit**: a `<trans-unit>` with a source, effective `translate="yes"`, no existing
  target content, and only supported constructs.
* **Protected code**: inline markup such as `<g>` or `<ph>`. The provider never sees it; it sees an
  opaque token like `⟦1⟧` instead.
* **Blocking finding**: any condition that prevents the output file from being published.

**Status.** Ready for a controlled pilot. A published file proves structural integrity, not
translation quality or importer compatibility. See the
[technical notes](_design/_notes/2026-12-06-Tech-Notes1.md) for release status and open work.

## Quick start

Requires Python 3.11+. From a clean checkout:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,docs]'
xliff-ai translate tests/fixtures/multi_file_groups.xlf \
  -o out/multi_file_groups.fr.xlf --target-locale fr-FR --provider pseudo
cat out/multi_file_groups.fr.xlf.report.json | head -30
```

The `pseudo` provider is a local stand-in that prefixes each string with the locale (for example
`[fr-FR] Plain unit one`). It exercises the whole pipeline but is not a translator. Expected
console output ends with `Status: SUCCEEDED`, `Translated: 4`, `Skipped: 3`, `Blocked: 0`.

### Numbered translation jobs

Create the next numbered workspace under `job/`:

```bash
xliff-ai job create
```

If `job1` and `job2` exist, this creates:

```text
job/job3/
├── in/
│   └── lm-studio-provider.json
└── out/
```

The serial is one greater than the highest existing direct child named `jobN`. The provider file
starts as the valid empty JSON object `{}` and must be configured before using the `command`
provider. Use `--jobs-dir PATH` to create the sequence somewhere else. See
[Translation jobs](site/jobs.md) for setup, local-model selection, running, and evaluation.

## How it works

A single workflow with a fixed stage chain. A normal success produces a validated output and
report; a blocked run produces a diagnostic report without changing the output. A report-write
failure after publication is an exception described under [technical notes](_design/_notes/2026-12-06-Tech-Notes1.md).

```text
read → secure parse → input schema check → inventory → eligibility
     → protect codes → bounded provider attempts → build targets (local)
     → validate whole document → release gate → atomic publish → report
```

| Who | Does |
|---|---|
| Provider | Returns a candidate string for one unit. Cannot edit XML or publish. |
| Local code | Decides eligibility, makes tokens, accepts or rejects candidates, builds targets, validates, publishes. |
| Human | Reviews language quality and importer results (outside this tool). |

The tool writes only the output file and the report. It never modifies the input and calls no
external service unless the `command` provider you configure does.

## Installation and configuration

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev,docs]'     # runtime needs only pydantic and lxml; dev and docs are optional
xliff-ai --version
```

There is no required service. The OASIS schemas are packaged in
[src/xliff_ai/schemas/xliff_1_2/](src/xliff_ai/schemas/xliff_1_2/) and checked against
recorded SHA-256 values; nothing is fetched at run time.

### Providers

| `--provider` | Data handling | Use |
|---|---|---|
| `pseudo` | local | Dry runs and tests. |
| `command` | you declare `local` or `hosted` | Runs your command (for example a local-model wrapper) once per unit. |

No hosted-service adapter ships, because none was approved in phase 0.

Example `provider.json` for `command` (placeholder values):

```json
{
  "command": ["python3", "/path/to/my_translator.py"],
  "data_handling": "local",
  "timeout_seconds": 60,
  "max_response_bytes": 1048576
}
```

```bash
export MY_TRANSLATOR_TOKEN='...'        # only if your command needs one
xliff-ai translate in.xlf -o out.xlf --target-locale de-DE \
  --provider command --provider-config provider.json --credential-env MY_TRANSLATOR_TOKEN
```

`--credential-env` takes the **name** of an environment variable. The value is passed to your
command as `XLIFF_AI_CREDENTIAL` and appears in no report, log, or console output. Do not put
secrets in `provider.json`. The command's stdin/stdout contract is in
[site/operations.md](site/operations.md).

#### LM Studio

The repository includes [`tools/lm_studio_translator.py`](tools/lm_studio_translator.py), a
reference command-provider wrapper for LM Studio's OpenAI-compatible local API. Start LM Studio's
local server (normally `http://localhost:1234`), load an instruction-tuned multilingual model,
and get its exact model ID:

```bash
curl http://localhost:1234/v1/models
```

Configure the wrapper with that ID:

```json
{
  "command": [
    ".venv/bin/python",
    "tools/lm_studio_translator.py",
    "--model",
    "YOUR_MODEL_ID"
  ],
  "data_handling": "local",
  "timeout_seconds": 390,
  "max_response_bytes": 1048576
}
```

Then run from the repository root so the relative command paths resolve:

```bash
xliff-ai translate in.xlf -o out.es.xlf --target-locale es \
  --provider command --provider-config lm-studio-provider.json
```

The wrapper requests deterministic, non-streaming completions. If LM Studio omits, duplicates,
or invents a protected token, the wrapper gives the model token-specific feedback and makes up
to two corrective requests (`--token-retry-limit 2`). The core pipeline still independently
checks the final candidate and blocks publication if any token is unsafe. Budget the command
provider's `timeout_seconds` for as many as three local requests. LM Studio authentication is
optional; if enabled, use `--credential-env` as described above.

### Settings

| Option | Default | Effect |
|---|---|---|
| `--profile strict\|transitional` | `transitional` | Which OASIS XLIFF 1.2 schema validates input and output. |
| `--retry-limit N` | 2 | Retries after the first attempt, per unit. |
| `--retry-delay S` | 0 | Seconds between attempts. |
| `--empty-target-policy block\|fill` | `block` | What to do with an existing empty `<target/>`. |
| `--block-unvalidated-extensions` | off | Turn the "extension vocabulary not validated" warning into a blocking error. |
| `--max-input-bytes` / `--max-units` / `--max-response-chars` / `--max-runtime-seconds` | 10 MiB / 5000 / 20000 / 3600 | Run limits. These are placeholders, not measured values; see [limits](site/operations.md#limits-req-037). |
| `--report PATH` | `<output>.report.json` | Report location. |
| `--log-level` | `WARNING` | JSON logs to stderr, never containing text or credentials. |

## Setting up inputs

One well-formed, **untranslated** XLIFF 1.2 file. Minimal valid input:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<xliff version="1.2" xmlns="urn:oasis:names:tc:xliff:document:1.2">
  <file original="app.txt" source-language="en" datatype="plaintext">
    <body>
      <trans-unit id="1"><source>Hello <g id="g1">world</g>!</source></trans-unit>
      <trans-unit id="2" translate="no"><source>Brand</source></trans-unit>
    </body>
  </file>
</xliff>
```

Rules that decide what happens to a unit:

| Condition | Result |
|---|---|
| Effective `translate="no"` (unit value, else nearest group with a value, else `yes`) | Skipped, unchanged. |
| No source content | Skipped (`EMPTY_SOURCE`). |
| Source has only codes or whitespace | Skipped (`NO_TRANSLATABLE_TEXT`). |
| Existing non-empty `<target>` | Skipped, never overwritten (`INELIGIBLE_EXISTING_TARGET`). |
| Existing empty `<target/>` | Blocked, or filled with `--empty-target-policy fill`. |
| Unsupported construct in an eligible unit | Blocked (`UNSUPPORTED_CONSTRUCT`). |
| Otherwise | Translated. |

Some exporters create English placeholder `<target>` elements. They are non-empty targets, so
`xliff-ai` correctly treats them as existing translations and will not overwrite them. If—and
only if—those targets are disposable placeholders, create a separate source-only copy:

```bash
python tools/create_source_only_xliff.py input.xlf -o input.source-only.xlf
```

[`tools/create_source_only_xliff.py`](tools/create_source_only_xliff.py) validates the XLIFF 1.2
root, refuses to overwrite its input, removes direct `<target>` children of `<trans-unit>`, and
atomically writes the new file. Never use it on targets that must be retained.

Not accepted: DOCTYPE/DTD declarations, a root that is not XLIFF 1.2, files that fail the
selected schema. Supported constructs are listed in [site/profiles.md](site/profiles.md) and by
`xliff-ai profile`. A multi-file, nested-group sample is
[tests/fixtures/multi_file_groups.xlf](tests/fixtures/multi_file_groups.xlf).

## End-to-end process

1. **Read and parse.** Read once under the size limit, fingerprint with SHA-256, parse with
   entity resolution and network access off. Validate against the selected schema. Failure:
   `INVALID_XML` / `INVALID_XLIFF`, no provider call.
2. **Inventory.** Count files, groups, units, existing targets, inline codes, extension
   namespaces; classify every construct against the profile; check locales.
3. **Eligibility and protection.** Decide each unit; replace codes with tokens. Anything that
   blocks here stops the run **before any text is sent**.
4. **Provider attempts.** One unit per request, at most `retry-limit + 1` calls. A candidate is
   accepted only if it has exactly the expected tokens, once each, validly nested and paired.
   Authentication failure stops the run; other exhausted units are blocked while remaining
   units are still tried, so one report lists every failure. If a provider returns after the
   run deadline, its response is blocked.
5. **Build.** Targets are built locally from the candidate text and copies of the original code
   nodes, inserted after `<source>`; `target-language` is set on every `<file>` where absent.
6. **Validate** the serialized bytes: well-formed, core schema, extension vocabulary (reported
   separately, never claimed valid), preservation, locale, unit identity, code relationships.
7. **Release gate and publish.** The gate checks the validation receipt matches the exact bytes
   to write; the file is written to a temporary file in the output directory, fsynced, and swapped in
   with `os.replace`, then read back and digest-checked. A deadline check also runs before
   publication.
8. **Report** is attempted on every path; a failed report write makes the exit status nonzero.

An interrupt or provider failure never leaves partial output; a pre-existing output survives
any failure before the final swap.

## Running the main workflow

```bash
xliff-ai translate INPUT.xlf -o OUTPUT.xlf --target-locale fr-FR --provider pseudo
```

Exit status: `0` validated output published and report written; `1` blocked or failed; `2`
invalid invocation or configuration; `130` interrupted. The console shows counts, paths, and up to
10 blocker lines (codes and locations only, never source or candidate text).

Side effects: creates or **atomically overwrites** `OUTPUT.xlf` and, separately, the report.
Rerunning replaces both. The input is opened read-only. Output, input, and the effective report
path (including its default) must differ. The two writes are not one transaction.

## Reading results

Read `<output>.report.json` in this order:

1. `status` (`SUCCEEDED`, `BLOCKED`, `FAILED`) and `counts`. `translated` counts units in the
   *published* output; `accepted_unpublished` counts good candidates from a run that published
   nothing.
2. `findings`: each has `code`, `severity`, `check`, `message`, and a location. Only `ERROR`
   blocks.
3. `units`: one row per `trans-unit` with `state`, `reason_code`, `explanation`, and every
   provider attempt (unique attempt ID, status, error code, rejection findings).
4. `checks`: each validation check as `PASSED`, `FAILED`, `NOT_RUN`, or `NOT_VALIDATED`.
5. `provider` (including `data_handling`), `profile`, `input_sha256`, `output_sha256`,
   `receipts` (per-stage handoffs tied to the input digest and profile version).

`NOT_VALIDATED` on `extension_vocabulary` means extension content was preserved but its
vocabulary was not checked. The report holds no source text, candidate text, or credentials.
Reason codes are defined in [site/validation.md](site/validation.md).

## Other commands

| Command | Purpose | Writes |
|---|---|---|
| `xliff-ai job create [--jobs-dir PATH]` | Create the next numbered `jobN/in` and `jobN/out` workspace. | New job directory and empty provider JSON |
| `xliff-ai profile [--format markdown]` | Print the construct support matrix. | Nothing |
| `xliff-ai --version` | Version. | Nothing |
| `python -m xliff_ai.cli ...` | Same CLI. | Same |
| `xliff_ai.api.run_translation(JobConfig)` | Python entry point; accepts injected provider, repository, report sink. | Same |

There is no dry-run mode; use `--provider pseudo` and a throwaway `-o` path.

## GitHub Pages

MkDocs reads Markdown from [`site/`](site/) and builds static pages into [`docs/`](docs/).
Run `mkdocs build --strict`, commit the regenerated `docs/` files, then configure GitHub Pages
under **Settings → Pages** to deploy from the `main` branch and `/docs` folder. The project
Pages URL is `https://mattbriggs.github.io/ai-xliff-translation/` after publishing is enabled.
The [build hook](tools/mkdocs_hooks.py) creates `docs/.nojekyll` so GitHub Pages serves assets
whose names begin with an underscore. Commit that file with the rest of `docs/`. See
[GitHub's publishing-source guide](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site).

## Developer notes

The [technical notes](_design/_notes/2026-12-06-Tech-Notes1.md) contain the SRS and
implementation plan links, architecture, quality results, limitations, and release blockers.

## Troubleshooting

| Symptom | Cause / check | Action |
|---|---|---|
| Exit `1`, `INVALID_XLIFF` with `line N: SCHEMAV_...` | Input fails the selected schema (also: duplicate unit ids, foreign element in `<source>`). | Fix the file, or try `--profile transitional`. |
| `INVALID_XML` "DOCTYPE/DTD not permitted" | Input has a DOCTYPE. | Remove it. |
| `UNSUPPORTED_CONSTRUCT` | `blocker:` lines or `findings[].location` name the construct. | Remove or set `translate="no"` on the unit, or wait for profile support. |
| `LOCALE_CONFLICT` | `<file target-language>` differs from `--target-locale`, or equals the source language. | Use the matching locale or clear the attribute. |
| `EMPTY_TARGET_UNRESOLVED` | Empty `<target/>` under the default `block` policy. | `--empty-target-policy fill`. |
| `TOKEN_MISMATCH` after retries | Provider dropped, duplicated, or altered tokens. Check `units[].attempts[].findings[].check`. | Fix the provider/prompt or use a model that copies tokens reliably. The LM Studio wrapper performs token-specific corrective retries before the core retry loop. |
| `PROVIDER_FAILURE` with `AUTHENTICATION` | Credential rejected (not retried). | Check the env var named by `--credential-env`. |
| Exit `2`, `credential environment variable ... is not set` | Named variable empty. | Export it. |
| `LIMIT_EXCEEDED` | A configured limit was hit, including a provider response arriving after the deadline. | Check the matching `--max-*` option and provider timeout. |
| `Report: could not be written`, exit `1` | Output may already be published but the report path failed. | Inspect the output before rerunning; check report-path permissions. |
