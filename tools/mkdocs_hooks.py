"""Make the branch-published MkDocs output safe for GitHub Pages."""

from pathlib import Path
from typing import Any


def on_post_build(config: Any) -> None:
    """Keep GitHub Pages from filtering generated underscore-prefixed assets."""
    Path(config["site_dir"], ".nojekyll").touch()
