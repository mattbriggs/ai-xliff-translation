"""Shared test helpers: XLIFF builders, fake providers, and a job runner."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pytest

from xliff_ai.api import run_translation
from xliff_ai.config import build_job_config
from xliff_ai.contracts.job import JobResult
from xliff_ai.contracts.provider import ProviderError, TranslationCandidate, TranslationRequest

NS = "urn:oasis:names:tc:xliff:document:1.2"
FIXTURES = Path(__file__).parent / "fixtures"
FILE_ATTRS = 'original="f.txt" source-language="en" datatype="plaintext"'


def xliff(body: str, *, file_attrs: str = FILE_ATTRS, root_attrs: str = "") -> str:
    """Wrap ``body`` (trans-units) in a one-file XLIFF 1.2 document."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<xliff version="1.2" xmlns="{NS}"{root_attrs}>\n'
        f"  <file {file_attrs}>\n    <body>\n{body}\n    </body>\n  </file>\n</xliff>\n"
    )


def unit(uid: str, source: str, extra: str = "", attrs: str = "") -> str:
    """Build one ``<trans-unit>``."""
    return f'      <trans-unit id="{uid}"{(" " + attrs) if attrs else ""}>' \
           f"<source>{source}</source>{extra}</trans-unit>"


def sha(path: Path) -> str:
    """SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class FakeProvider:
    """Scripted provider recording every request."""

    responder: Callable[[TranslationRequest, int], TranslationCandidate | ProviderError | str]
    provider_id: str = "fake"
    data_handling: Literal["local", "hosted"] = "local"
    adapter_version: str = "test"
    calls: list[TranslationRequest] = field(default_factory=list)

    def translate(self, request: TranslationRequest) -> TranslationCandidate | ProviderError:
        self.calls.append(request)
        out = self.responder(request, len(self.calls))
        if isinstance(out, str):
            return TranslationCandidate(correlation_id=request.correlation_id,
                                        candidate_text=out,
                                        provider_attempt_id=f"fake-{len(self.calls)}")
        return out


def prefixing() -> FakeProvider:
    """Provider that returns ``T: <protected text>`` (tokens untouched)."""
    return FakeProvider(lambda r, n: f"T: {r.protected_text}")


@dataclass
class Run:
    """Outcome of :func:`run_job`."""

    result: JobResult
    report: dict[str, Any]
    output: Path
    input: Path
    report_path: Path

    def unit(self, uid: str, file_key: str | None = None) -> dict[str, Any]:
        rows = [u for u in self.report["units"]
                if u["unit_id"] == uid and (file_key is None or u["file_key"] == file_key)]
        assert len(rows) == 1, rows
        return rows[0]

    def codes(self) -> set[str]:
        return {f["code"] for f in self.report["findings"]}

    def checks(self) -> dict[str, str]:
        return {c["name"]: c["status"] for c in self.report["checks"]}


@pytest.fixture
def run_job(tmp_path: Path) -> Callable[..., Run]:
    """Return a runner: ``run_job(xlf_text_or_path, provider=..., **config)``."""

    def _run(source: str | Path, provider: Any = None, *, name: str = "in.xlf",
             **overrides: Any) -> Run:
        if isinstance(source, Path):
            inp = tmp_path / name
            inp.write_bytes(source.read_bytes())
        else:
            inp = tmp_path / name
            inp.write_text(source, encoding="utf-8")
        out = overrides.pop("output_path", tmp_path / "out.xlf")
        fields: dict[str, Any] = dict(
            input_path=inp, output_path=out, target_locale="fr-FR", provider_id="fake",
            job_id="testjob")
        fields.update(overrides)
        cfg = build_job_config(**fields)
        result = run_translation(cfg, provider=provider or prefixing())
        rp = cfg.effective_report_path()
        report = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
        return Run(result, report, out, inp, rp)

    return _run
