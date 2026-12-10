"""Command-line interface (REQ-027 to REQ-030).

``xliff-ai translate INPUT --output OUT --target-locale fr-FR --provider pseudo``

Exit status: ``0`` validated output published; ``1`` run blocked or failed (a
report is written wherever possible); ``2`` invalid invocation or
configuration; ``130`` interrupted. Output is counts and paths only: source
text, candidate text, and credentials are never printed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from xliff_ai import __version__
from xliff_ai.api import run_translation
from xliff_ai.application.job_workspace import create_next_job
from xliff_ai.config import build_job_config, load_provider_options
from xliff_ai.contracts.job import EmptyTargetPolicy, ProcessingLimits, SchemaProfile
from xliff_ai.domain.errors import ConfigError
from xliff_ai.domain.profile import CONSTRUCT_MATRIX, PROFILE_ID, PROFILE_VERSION
from xliff_ai.logging_config import configure_logging

_MAX_BLOCKERS_SHOWN = 10


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(prog="xliff-ai", description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", action="version", version=f"xliff-ai {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    t = sub.add_parser("translate", help="translate one XLIFF 1.2 file to one locale")
    t.add_argument("input", type=Path, help="input XLIFF 1.2 file (never modified)")
    t.add_argument("--output", "-o", type=Path, required=True, help="output XLIFF path")
    t.add_argument("--target-locale", required=True, help="BCP 47 tag, e.g. fr-FR")
    t.add_argument("--provider", required=True, help="provider id: pseudo | command")
    t.add_argument("--provider-config", type=Path, help="JSON file of provider options")
    t.add_argument("--credential-env", help="NAME of an env var holding a provider credential")
    t.add_argument("--profile", choices=[p.value for p in SchemaProfile],
                   default=SchemaProfile.TRANSITIONAL.value, help="XLIFF 1.2 schema profile")
    t.add_argument("--retry-limit", type=int, default=2, help="retries after the first attempt")
    t.add_argument("--retry-delay", type=float, default=0.0, help="seconds between attempts")
    t.add_argument("--report", type=Path, help="report path (default: <output>.report.json)")
    t.add_argument("--empty-target-policy", choices=[p.value for p in EmptyTargetPolicy],
                   default=EmptyTargetPolicy.BLOCK.value,
                   help="how to treat an existing empty <target>")
    t.add_argument("--block-unvalidated-extensions", action="store_true",
                   help="treat extension content whose vocabulary is not validated as an error")
    d = ProcessingLimits()
    t.add_argument("--max-input-bytes", type=int, default=d.max_input_bytes)
    t.add_argument("--max-units", type=int, default=d.max_units)
    t.add_argument("--max-response-chars", type=int, default=d.max_response_chars)
    t.add_argument("--max-runtime-seconds", type=float, default=d.max_runtime_seconds)
    t.add_argument("--log-level", default="WARNING",
                   choices=["DEBUG", "INFO", "WARNING", "ERROR"])

    p = sub.add_parser("profile", help="print the construct support matrix")
    p.add_argument("--format", choices=["text", "markdown"], default="text")

    j = sub.add_parser("job", help="create and manage numbered translation jobs")
    job_sub = j.add_subparsers(dest="job_command", required=True)
    create = job_sub.add_parser("create", help="create the next jobN workspace")
    create.add_argument(
        "--jobs-dir",
        type=Path,
        default=Path("job"),
        help="directory containing jobN folders (default: job)",
    )
    return parser


def _cmd_profile(fmt: str) -> int:
    print(f"profile {PROFILE_ID} v{PROFILE_VERSION}")
    if fmt == "markdown":
        print("\n| Construct | Support | Note |\n|---|---|---|")
        for r in CONSTRUCT_MATRIX:
            print(f"| {r.construct} | {r.support.value} | {r.note} |")
    else:
        for r in CONSTRUCT_MATRIX:
            print(f"  {r.support.value:<12} {r.construct}")
    return 0


def _cmd_job_create(jobs_dir: Path) -> int:
    try:
        workspace = create_next_job(jobs_dir)
    except OSError as exc:
        print(f"error: could not create job workspace ({exc.__class__.__name__})", file=sys.stderr)
        return 1
    print(f"Created:         {workspace.root.resolve()}")
    print(f"Input:           {workspace.input_dir.resolve()}")
    print(f"Output:          {workspace.output_dir.resolve()}")
    print(f"Provider config: {workspace.provider_config.resolve()}")
    return 0


def _cmd_translate(args: argparse.Namespace) -> int:
    configure_logging(args.log_level)
    try:
        config = build_job_config(
            input_path=args.input, output_path=args.output, report_path=args.report,
            target_locale=args.target_locale, provider_id=args.provider,
            provider_options=load_provider_options(args.provider_config),
            credential_env=args.credential_env, validation_profile=args.profile,
            empty_target_policy=args.empty_target_policy,
            block_unvalidated_extensions=args.block_unvalidated_extensions,
            retry_limit=args.retry_limit, retry_delay_seconds=args.retry_delay,
            limits=ProcessingLimits(
                max_input_bytes=args.max_input_bytes, max_units=args.max_units,
                max_response_chars=args.max_response_chars,
                max_runtime_seconds=args.max_runtime_seconds))
        result = run_translation(config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted: no output was published", file=sys.stderr)
        return 130

    print(f"Status:     {result.status.value}")
    print(f"Translated: {result.translated}")
    print(f"Skipped:    {result.skipped}")
    print(f"Blocked:    {result.blocked}")
    if result.output_published:
        print(f"Output:     {result.output_path}")
    else:
        print("Output:     not published")
    print(f"Report:     {result.report_path}" if result.report_written
          else "Report:     could not be written")
    for line in result.blocker_summaries[:_MAX_BLOCKERS_SHOWN]:
        print(f"  blocker: {line}")
    hidden = len(result.blocker_summaries) - _MAX_BLOCKERS_SHOWN
    if hidden > 0:
        print(f"  ... {hidden} more in the report")
    return result.exit_code


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns the process exit status."""
    args = build_parser().parse_args(argv)
    if args.command == "profile":
        return _cmd_profile(args.format)
    if args.command == "job":
        return _cmd_job_create(args.jobs_dir)
    return _cmd_translate(args)


if __name__ == "__main__":
    sys.exit(main())
