"""Application entry point for Python callers and the CLI."""

from __future__ import annotations

from xliff_ai.adapters.atomic_files import FileXliffRepository
from xliff_ai.adapters.json_report import JsonReportSink
from xliff_ai.adapters.provider_factory import create_provider
from xliff_ai.application.orchestrator import Orchestrator
from xliff_ai.contracts.job import JobConfig, JobResult
from xliff_ai.ports.provider import TranslationProvider
from xliff_ai.ports.report_sink import ReportSink
from xliff_ai.ports.repository import XliffRepository


def run_translation(
    config: JobConfig,
    *,
    provider: TranslationProvider | None = None,
    repository: XliffRepository | None = None,
    report_sink: ReportSink | None = None,
) -> JobResult:
    """Run one translation job.

    Collaborators default to the built-in file repository, JSON report sink,
    and the provider named by ``config.provider_id``. Tests and embedding
    applications may inject their own.

    :param config: Validated job configuration.
    :param provider: Optional pre-built provider (skips the factory).
    :param repository: Optional repository.
    :param report_sink: Optional report sink.
    :return: The job result; ``result.exit_code == 0`` only if validated output
        was published.
    :raises ConfigError: If the provider cannot be built.
    :raises KeyboardInterrupt: Propagated after the report is written.
    """
    chosen = provider or create_provider(
        config.provider_id, config.provider_options, config.credential_env
    )
    return Orchestrator(
        config, chosen, repository or FileXliffRepository(), report_sink or JsonReportSink()
    ).run()
