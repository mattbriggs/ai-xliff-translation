# Operations

## Providers

| ID | Data handling | Use |
|---|---|---|
| `pseudo` | local | Deterministic `[locale] text` prefixing. Dry runs and tests only; not a translator. |
| `command` | declared by you | Runs a local command once per unit. |

No hosted-service adapter ships (phase 0 approved none). Add one behind
`xliff_ai.ports.provider.TranslationProvider`.

### `command` provider contract

Options JSON (`--provider-config`): `command` (argv list, no shell), `data_handling`
(`local` or `hosted`, required: the pipeline cannot know where your command sends text),
`timeout_seconds` (60), `max_response_bytes` (1048576).
Both values must be positive; `timeout_seconds` must also be finite. Invalid values fail
configuration before any provider call.

* stdin: JSON with `instruction` (the packaged prompt `translate_unit_v1`) and the request
  fields `correlation_id`, `source_locale`, `target_locale`, `protected_text`,
  `expected_tokens`, `contract_version`.
* stdout: `{"candidate_text": "...", "provider_attempt_id": "..."}`.
* exit `0` ok, `10` rate limited, `11` authentication failed, other non-zero unavailable.
  Timeout maps to `TIMEOUT`; unparseable or oversize output to `INVALID_RESPONSE`.
* stdout, stderr, and stdin are never logged.

## Credentials

Pass the **name** of an environment variable with `--credential-env NAME`. The value is held
as a `SecretStr`, handed to the command only as `XLIFF_AI_CREDENTIAL`, and has no field in
`JobConfig` or the report. Do not put secrets in provider options. The config fingerprint
hashes option keys only.

## Limits (REQ-037)

Defaults are placeholders (see [decisions](decisions.md)): input 10 MiB, 5000 units, 20000
response characters, 3600 s. Exceeding one is reported as `LIMIT_EXCEEDED`. The run deadline
is checked before and after each provider call and again before publication. It prevents a
late response from being published, but cannot interrupt an arbitrary provider call already
running. The command adapter's `max_response_bytes` is checked after stdout capture, so it
does not cap memory used by an unbounded command response. These are outstanding REQ-037 gaps.

## Retries

`--retry-limit N` allows N retries after the first attempt (default 2). Timeout, rate limit,
unavailable, invalid response, internal errors, and rejected candidates are retried;
authentication is not and stops the run.

## Exit status

`0` validated output published and report written; `1` blocked or failed; `2` invalid
invocation or configuration; `130` interrupted. If output is published but the report cannot
be written, the status is `1` and the CLI says so. Inspect the output file before rerunning.

## Recovery

The input is opened read-only. Output is written to a same-directory temporary file, fsynced,
and swapped in with `os.replace`; a pre-existing output survives any earlier failure. Read the
report's `findings` and per-unit `reason_code`, fix the cause, rerun. Reruns atomically replace
each file separately. A report-write failure after output publication can leave changed output
without a new report; the two files are not committed as one transaction (REQ-025 gap). The
default report path is checked against both input and output paths before a run starts.

## Retention

The report is a file you own. No retention period is set; that is an open question.
