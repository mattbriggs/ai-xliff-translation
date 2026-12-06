"""Local tree edits and serialization (REQ-017, REQ-020, REQ-038).

Only the target builder path (this module plus
:mod:`xliff_ai.domain.reconstruction`) mutates the working tree. Operations are
minimal governed mutations: add a ``<target>`` where the precondition (no
target, or empty target under the ``fill`` policy) holds, and set
``target-language`` where it is absent.
"""

from __future__ import annotations

import re

from lxml import etree

from xliff_ai.adapters.xliff_parser import tag


def new_target_after_source(unit: etree._Element) -> etree._Element:
    """Insert and return an empty ``<target>`` directly after ``<source>``.

    The XLIFF 1.2 content model places ``<target>`` after ``<source>`` (and
    ``<seg-source>``, which is unsupported here). The target takes over the
    source's tail so indentation of following siblings is unchanged.

    :raises ValueError: If a target already exists or there is no source.
    """
    source = unit.find(tag("source"))
    if source is None:
        raise ValueError("unit has no <source>")
    if unit.find(tag("target")) is not None:
        raise ValueError("unit already has a <target>")
    target = etree.Element(tag("target"))
    target.tail = source.tail
    source.addnext(target)
    # addnext moves the tail with the source; restore the source's own tail.
    source.tail = target.tail
    return target


def existing_target(unit: etree._Element) -> etree._Element | None:
    """Return the unit's ``<target>`` or ``None``."""
    return unit.find(tag("target"))


def set_target_language(file_element: etree._Element, locale: str) -> None:
    """Set ``target-language`` only when absent; a present value is left as is.

    Compatibility of a present value is decided earlier (``LOCALE_CONFLICT``).
    """
    if file_element.get("target-language") is None:
        file_element.set("target-language", locale)


_STANDALONE_RE = re.compile(rb"^\s*<\?xml[^>]*\sstandalone\s*=\s*[\"'](yes|no)[\"']")


def declared_standalone(raw: bytes) -> bool | None:
    """Return the ``standalone`` value declared in ``raw``'s XML declaration, if any.

    lxml cannot distinguish "absent" from ``no``, so the raw header is read.
    """
    match = _STANDALONE_RE.match(raw[:512])
    if match is None:
        return None
    return match.group(1) == b"yes"


def serialize(tree: etree._ElementTree, standalone: bool | None = None) -> bytes:
    """Serialize ``tree`` as UTF-8 with an XML declaration.

    Output is equivalent XML, not byte-identical to the input (SRS A-03): the
    encoding is always UTF-8 and quote style in the declaration may differ.

    :param tree: Tree to serialize.
    :param standalone: Value to declare, or ``None`` to omit it.
    """
    data = etree.tostring(
        tree, xml_declaration=True, encoding="UTF-8",
        standalone=standalone,  # type: ignore[arg-type]
    )
    assert isinstance(data, bytes)
    return data
