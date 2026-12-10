# Translation jobs

A job workspace keeps one input, its provider configuration, output, and report together. Job
folders are organizational scaffolding: the translation pipeline still processes one XLIFF file
and one target locale per command.

## 1. Create the next numbered job

From the repository root:

```bash
xliff-ai job create
```

The command scans direct children of `job/` named `jobN`, takes the highest positive integer, and
creates the next serial. If `job1` and `job2` exist, the result is:

```text
job/job3/
├── in/
│   └── lm-studio-provider.json
└── out/
```

`lm-studio-provider.json` initially contains `{}`, a valid empty JSON object. Fill it before using
the command provider. Other names, such as `archive` or `job-old`, do not affect numbering. A gap
is not reused: if `job1` and `job7` exist, the next folder is `job8`.

To keep jobs elsewhere:

```bash
xliff-ai job create --jobs-dir /path/to/jobs
```

## 2. Configure a local language model

The included LM Studio wrapper calls the OpenAI-compatible API on
`http://localhost:1234/v1` by default. In LM Studio, load a model and start the local server, then
read the exact loaded model ID:

```bash
curl http://localhost:1234/v1/models
```

Replace the contents of the new job's `in/lm-studio-provider.json`:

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

Run from the repository root when using these relative paths. If the LM Studio server uses a
different address, add `"--base-url", "http://HOST:PORT/v1"` after the model ID. If API
authentication is enabled, keep the secret out of JSON and pass its environment-variable name
with `--credential-env` when translating.

### Choosing a local model

Prefer a multilingual instruction or translation-tuned model with strong support for both the
source and target languages. General coding models may follow token instructions while producing
weak terminology or unnatural prose. For this workflow:

* use an instruction-tuned, non-reasoning mode that returns only the requested translation;
* choose the largest model and least aggressive quantization that run reliably in available
  memory, then measure quality rather than assuming size guarantees it;
* test exact copying of protected tokens such as `⟦1⟧` and `⟦/1⟧`;
* evaluate domain terminology, commands, warnings, numbers, units, names, and punctuation;
* keep the server bound to loopback when the source must remain on the workstation;
* record the exact model ID, quantization, LM Studio version, and any server settings with the
  job so results can be reproduced.

The wrapper uses temperature zero and makes up to two token-specific corrective requests when a
model drops, duplicates, or invents protected tokens. The core pipeline still validates the final
candidate independently. Token reliability does not imply good translation quality.

## 3. Prepare the XLIFF input

Copy one XLIFF 1.2 file into the job's `in/` directory. Each `<file>` needs the correct
`source-language`. An existing `target-language` must be absent or match the requested locale.

Non-empty `<target>` elements are treated as existing translations and are never overwritten. If
an exporter populated them with disposable source-language placeholders, create a separate
source-only copy:

```bash
python tools/create_source_only_xliff.py \
  job/job3/in/input.xlf \
  -o job/job3/in/input.source-only.xlf
```

Do not remove real translations that must be retained. The preparation tool cannot determine
whether target content is valuable; that decision belongs to the operator.

For a pipeline-only smoke test, use the pseudo provider and a throwaway output. It validates the
input and XLIFF processing path but does not translate language:

```bash
xliff-ai translate job/job3/in/input.source-only.xlf \
  -o job/job3/out/smoke.xlf \
  --target-locale es \
  --provider pseudo
```

## 4. Run the translation

With LM Studio running and the configured model loaded:

```bash
xliff-ai translate job/job3/in/input.source-only.xlf \
  -o job/job3/out/input.es.xlf \
  --target-locale es \
  --provider command \
  --provider-config job/job3/in/lm-studio-provider.json
```

A fully translated run should report `SUCCEEDED`, a translated count matching the eligible unit
count, and zero blocked units. Skipped units are not necessarily errors: inspect their reason codes
to distinguish `translate="no"`, empty source, and existing targets.

The command writes `input.es.xlf` and `input.es.xlf.report.json` in `out/`. Rerunning atomically
replaces each file separately. A blocked run does not replace a pre-existing output.

## 5. Evaluate the job

Evaluation has three separate gates. Do not treat one as evidence for another.

### Pipeline and structural gate

Read the JSON report first:

1. `status` must be `SUCCEEDED` and `output_published` must be `true`.
2. Compare `translated`, `skipped`, `blocked`, and `total_units` with expectations.
3. Investigate every skipped unit's `reason_code`; a run can succeed after translating zero units
   when every source already has a non-empty target.
4. Confirm all named checks passed. `NOT_VALIDATED` is not the same as `PASSED`.
5. Retain the input and output SHA-256 values with the job report.

This gate proves that the output is well-formed, passes the selected core XLIFF schema, preserves
protected codes, and contains only authorized structural changes. It does not judge language.

### Linguistic gate

Review target text independently of the status code. At minimum, check:

* untranslated source-language words and mixed-language sentences;
* incorrect or inconsistent domain terminology;
* meaning omissions, additions, hallucinations, and mistranslations;
* grammar, fluency, register, command voice, and regional locale;
* safety warnings, negation, numbers, measurements, product names, and legal text;
* consistency across repeated or closely related units;
* awkward text created around protected inline-code boundaries.

Use a qualified target-language reviewer for representative pilot files. Safety-critical or
regulated content needs review appropriate to its risk. A few fluent samples are useful for early
model screening but are not enough to approve an entire job.

When comparing local models, translate the same source into separate jobs, keep prompts and locale
constant, and record corrections or post-editing effort. Prefer the model with the best reviewed
language and acceptable runtime—not merely the one with zero structural blockers.

### Importer gate

Import the published XLIFF into the named downstream application and record its name and version.
Check that all files and units load, inline codes render correctly, and no manual XML repair is
required. Successful pipeline validation does not guarantee importer compatibility.

## 6. Diagnose and rerun

For `BLOCKED` or `FAILED`, inspect top-level `findings` and then the affected `units[].attempts`.
Common actions include correcting an incompatible locale, preparing a source-only input, choosing
a model that copies tokens reliably, or increasing a limit only after confirming the workload is
legitimate. See [Operations](operations.md) for retry, recovery, and retention behavior and
[Validation](validation.md) for checks and reason codes.
