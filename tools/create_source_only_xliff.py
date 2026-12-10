"""Create a source-only XLIFF 1.2 copy by removing unit targets.

This utility is intended for source XLIFF files whose ``<target>`` elements
contain placeholder copies of the source text.  ``xliff-ai`` correctly treats
those targets as existing translations and will not overwrite them, so the
targets must be removed from a separate input copy before translation.

Usage::

    python tools/create_source_only_xliff.py INPUT.xlf -o SOURCE_ONLY.xlf
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from lxml import etree

XLIFF_NAMESPACE = "urn:oasis:names:tc:xliff:document:1.2"
XLIFF_ROOT = f"{{{XLIFF_NAMESPACE}}}xliff"


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Create an XLIFF 1.2 copy without <target> elements."
    )
    parser.add_argument("input", type=Path, help="source XLIFF 1.2 file")
    parser.add_argument("--output", "-o", type=Path, required=True, help="output XLIFF path")
    return parser


def create_source_only(input_path: Path, output_path: Path) -> tuple[int, int]:
    """Remove direct unit targets and atomically write a separate XLIFF copy.

    Returns ``(unit_count, removed_target_count)``.
    """
    source = input_path.resolve()
    destination = output_path.resolve()
    if source == destination:
        raise ValueError("input and output paths must differ")
    if not source.is_file():
        raise ValueError(f"input file does not exist: {input_path}")

    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        remove_blank_text=False,
    )
    try:
        tree = etree.parse(str(source), parser)
    except (OSError, etree.XMLSyntaxError) as exc:
        raise ValueError(f"cannot parse input as XML: {exc}") from exc

    if tree.docinfo.doctype:
        raise ValueError("DOCTYPE/DTD declarations are not permitted")
    if tree.getroot().tag != XLIFF_ROOT or tree.getroot().get("version") != "1.2":
        raise ValueError("input must have an XLIFF 1.2 root element")

    namespaces = {"x": XLIFF_NAMESPACE}
    units = tree.xpath("//x:trans-unit", namespaces=namespaces)
    targets = tree.xpath("//x:trans-unit/x:target", namespaces=namespaces)
    for target in targets:
        target.getparent().remove(target)

    encoding = tree.docinfo.encoding or "UTF-8"
    serialized = etree.tostring(tree, encoding=encoding, xml_declaration=True)

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return len(units), len(targets)


def main(argv: list[str] | None = None) -> int:
    """Run the source-only conversion command."""
    args = build_parser().parse_args(argv)
    try:
        units, removed = create_source_only(args.input, args.output)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Removed {removed} target elements from {units} translation units.")
    print(f"Output: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
