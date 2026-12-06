"""Secure XLIFF parsing and unit enumeration (REQ-002, REQ-003, REQ-038).

The local tree and SHA-256 digest exist
before any provider request. This module cannot call a provider.
"""

from __future__ import annotations

import hashlib
import io
from collections.abc import Iterator
from dataclasses import dataclass

from lxml import etree

from xliff_ai.domain.errors import ReasonCode, RunRejected
from xliff_ai.domain.profile import XLIFF_NS

PARSER_VERSION = f"lxml {'.'.join(map(str, etree.LXML_VERSION))}/libxml2 " + ".".join(
    map(str, etree.LIBXML_VERSION)
)


def tag(name: str) -> str:
    """Return the Clark-notation tag for an XLIFF 1.2 element name."""
    return f"{{{XLIFF_NS}}}{name}"


def secure_parser() -> etree.XMLParser:
    """Build a parser with entity resolution and network access disabled (REQ-003)."""
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_blank_text=False,
        remove_comments=False,
        remove_pis=False,
        strip_cdata=False,
    )


@dataclass(frozen=True)
class SourceSnapshot:
    """Immutable view of the input: bytes, digest, and a pristine tree.

    The pristine ``tree`` is never mutated. Mutations happen on a separate tree
    from :func:`parse_working_tree`.
    """

    raw: bytes
    sha256: str
    tree: etree._ElementTree
    parser_version: str = PARSER_VERSION


def parse_tree(raw: bytes) -> etree._ElementTree:
    """Securely parse ``raw`` or raise :class:`RunRejected` ``INVALID_XML``.

    DOCTYPE declarations are rejected outright: XLIFF 1.2 does not need them and
    they are the entry point for entity attacks.
    """
    try:
        tree = etree.parse(io.BytesIO(raw), secure_parser())
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise RunRejected(ReasonCode.INVALID_XML, f"Input is not well-formed XML: {_short(exc)}",
                          check="xml_wellformed") from exc
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:  # type: ignore[union-attr]
        raise RunRejected(ReasonCode.INVALID_XML,
                          "DOCTYPE/DTD declarations are not permitted.",
                          check="xml_wellformed")
    return tree


def _short(exc: Exception) -> str:
    text = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
    return text[:160]


def parse_snapshot(raw: bytes) -> SourceSnapshot:
    """Parse input bytes, fingerprint them, and check the root is XLIFF 1.2.

    :raises RunRejected: ``INVALID_XML`` or ``INVALID_XLIFF``.
    """
    tree = parse_tree(raw)
    root = tree.getroot()
    if root.tag != tag("xliff") or root.get("version") != "1.2":
        raise RunRejected(
            ReasonCode.INVALID_XLIFF,
            "Root element is not an XLIFF 1.2 <xliff> element.",
            check="xliff_root",
        )
    return SourceSnapshot(raw, hashlib.sha256(raw).hexdigest(), tree)


def parse_working_tree(snapshot: SourceSnapshot) -> etree._ElementTree:
    """Return a fresh, independent, mutable tree parsed from the snapshot bytes."""
    return parse_tree(snapshot.raw)


def local_name(element: etree._Element) -> str:
    """Local (namespace-free) element name."""
    return etree.QName(element).localname


def location_of(element: etree._Element) -> str:
    """XPath-like location using local names and per-name sibling positions."""
    parts: list[str] = []
    node: etree._Element | None = element
    while node is not None and isinstance(node.tag, str):
        name = local_name(node)
        parent = node.getparent()
        if parent is None:
            parts.append(name)
        else:
            same = [c for c in parent if isinstance(c.tag, str) and c.tag == node.tag]
            parts.append(f"{name}[{same.index(node) + 1}]")
        node = parent
    return "/" + "/".join(reversed(parts))


def file_key(index: int, original: str | None) -> str:
    """Stable file identity: 1-based document position plus ``original``."""
    return f"{index}:{original or ''}"


def iter_files(tree: etree._ElementTree) -> Iterator[tuple[str, etree._Element]]:
    """Yield ``(file key, <file>)`` for every ``<file>`` child of the root."""
    for index, element in enumerate(tree.getroot().iterchildren(tag("file")), start=1):
        yield file_key(index, element.get("original")), element


def iter_units(tree: etree._ElementTree) -> Iterator[tuple[str, str | None, etree._Element]]:
    """Yield ``(file key, unit id, <trans-unit>)`` for every unit at any depth."""
    for key, file_el in iter_files(tree):
        for unit in file_el.iter(tag("trans-unit")):
            yield key, unit.get("id"), unit
