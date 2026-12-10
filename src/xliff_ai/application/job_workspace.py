"""Create sequential local workspaces for translation jobs.

Job directories are intentionally operational scaffolding, not pipeline state.
The next serial is one greater than the highest direct child named ``jobN``;
unrelated files and directories are ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_JOB_NAME = re.compile(r"job([1-9][0-9]*)")
_PROVIDER_CONFIG = "lm-studio-provider.json"


@dataclass(frozen=True)
class JobWorkspace:
    """Paths created for one numbered translation job."""

    serial: int
    root: Path
    input_dir: Path
    output_dir: Path
    provider_config: Path


def _next_serial(jobs_dir: Path) -> int:
    """Return one greater than the largest existing ``jobN`` serial."""
    highest = 0
    for child in jobs_dir.iterdir():
        match = _JOB_NAME.fullmatch(child.name)
        if match and child.is_dir():
            highest = max(highest, int(match.group(1)))
    return highest + 1


def create_next_job(jobs_dir: Path) -> JobWorkspace:
    """Create the next numbered job with input, output, and empty JSON config.

    The final job directory is claimed with an exclusive ``mkdir``. If another
    process creates the same serial between discovery and creation, this
    function advances to the next number instead of modifying that directory.
    """
    jobs_dir.mkdir(parents=True, exist_ok=True)
    serial = _next_serial(jobs_dir)
    while True:
        root = jobs_dir / f"job{serial}"
        try:
            root.mkdir()
            break
        except FileExistsError:
            serial += 1

    input_dir = root / "in"
    output_dir = root / "out"
    provider_config = input_dir / _PROVIDER_CONFIG
    try:
        input_dir.mkdir()
        output_dir.mkdir()
        provider_config.write_text("{}\n", encoding="utf-8")
    except BaseException:
        provider_config.unlink(missing_ok=True)
        for directory in (output_dir, input_dir, root):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise

    return JobWorkspace(serial, root, input_dir, output_dir, provider_config)
