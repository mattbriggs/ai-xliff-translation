"""Versioned, data-only provider instructions."""

from __future__ import annotations

from importlib import resources

PROMPT_VERSION = "translate_unit_v1"


def load_prompt(version: str = PROMPT_VERSION) -> str:
    """Return the packaged instruction text for ``version``."""
    return resources.files(__package__).joinpath(f"{version}.txt").read_text(encoding="utf-8")
