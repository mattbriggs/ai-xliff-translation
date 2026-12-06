"""Preservation contract check (REQ-021, REQ-039; SRS A-03).

Files and units are matched by
stable identity (file position plus ``original``; file key plus unit ID) before
anything is compared. Then every *authorized* change is projected out of the
output and the remainder is compared structurally against the input:

* new ``<target>`` elements on the units we translated (or the content we
  filled into a previously empty target), and
* ``target-language`` on ``<file>`` elements.

What remains must be equivalent: tags (by namespace URI, not prefix),
attributes, text, tail text, comments, processing instructions, and ordering.
Equivalent XML is the contract; byte identity is *not* promised (A-03).
Difference descriptions contain locations only, never document text.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from lxml import etree

from xliff_ai.adapters.xliff_parser import iter_files, iter_units, location_of, tag

MAX_REPORTED = 20


@dataclass(frozen=True)
class TranslatedRef:
    """An authorized target addition, identified by stable identity."""

    file_key: str
    unit_id: str
    reused_empty_target: bool


def _kind(node: etree._Element) -> str:
    if isinstance(node.tag, str):
        return "element"
    if node.tag is etree.Comment:
        return "comment"
    if node.tag is etree.ProcessingInstruction:
        return "pi"
    return "entity"


def structural_diff(a: etree._Element, b: etree._Element) -> list[str]:
    """Compare two subtrees; return location-only difference descriptions."""
    diffs: list[str] = []
    stack: list[tuple[etree._Element, etree._Element]] = [(a, b)]
    while stack:
        left, right = stack.pop()
        where = location_of(left) if isinstance(left.tag, str) else "(non-element node)"
        kind = _kind(left)
        if kind != _kind(right):
            diffs.append(f"{where}: node kind differs")
            continue
        if kind != "element":
            if left.text != right.text or getattr(left, "target", None) != getattr(
                right, "target", None
            ):
                diffs.append(f"{where}: {kind} content differs")
            continue
        if left.tag != right.tag:
            diffs.append(f"{where}: element name differs")
            continue
        if dict(left.attrib.items()) != dict(right.attrib.items()):
            diffs.append(f"{where}: attributes differ")
        if (left.text or "") != (right.text or ""):
            diffs.append(f"{where}: text differs")
        lkids, rkids = list(left), list(right)
        if len(lkids) != len(rkids):
            diffs.append(f"{where}: child count differs ({len(lkids)} vs {len(rkids)})")
        for lk, rk in zip(lkids, rkids, strict=False):
            if (lk.tail or "") != (rk.tail or ""):
                diffs.append(f"{where}: text between children differs")
            stack.append((lk, rk))
    return diffs


def _doc_level(tree: etree._ElementTree) -> tuple[list[etree._Element], list[etree._Element]]:
    root = tree.getroot()
    return list(reversed(list(root.itersiblings(preceding=True)))), list(root.itersiblings())


def compare_documents(
    input_tree: etree._ElementTree,
    output_tree: etree._ElementTree,
    translated: list[TranslatedRef],
) -> list[str]:
    """Check the preservation contract.

    :param input_tree: Pristine parse of the input.
    :param output_tree: Fresh parse of the proposed output. **Mutated** by this
        function (authorized changes are projected out), so pass a throwaway parse.
    :param translated: Authorized target additions.
    :return: Up to ``MAX_REPORTED`` descriptions; empty means preserved.
    """
    diffs: list[str] = []
    in_files: dict[str, etree._Element] = dict(iter_files(input_tree))
    out_files: dict[str, etree._Element] = dict(iter_files(output_tree))
    if list(in_files) != list(out_files):
        return ["file set or order differs between input and output"]

    in_units = {(f, u): el for f, u, el in iter_units(input_tree)}
    out_units = {(f, u): el for f, u, el in iter_units(output_tree)}
    if in_units.keys() != out_units.keys():
        return ["trans-unit identities differ between input and output"]

    for ref in translated:
        unit_key = (ref.file_key, ref.unit_id)
        out_unit, in_unit = out_units[unit_key], in_units[unit_key]
        out_target = out_unit.find(tag("target"))
        in_target = in_unit.find(tag("target"))
        if out_target is None:
            diffs.append(f"{location_of(out_unit)}: expected new target is missing")
            continue
        if ref.reused_empty_target:
            if in_target is None:
                diffs.append(f"{location_of(out_unit)}: input target missing")
                continue
            for child in list(out_target):
                out_target.remove(child)
            out_target.text = in_target.text
            for child in in_target:
                out_target.append(copy.deepcopy(child))
        else:
            if in_target is not None:
                diffs.append(f"{location_of(out_unit)}: existing target would be overwritten")
                continue
            out_unit.remove(out_target)

    for key, in_file in in_files.items():
        out_file = out_files[key]
        in_lang, out_lang = in_file.get("target-language"), out_file.get("target-language")
        if out_lang is None:
            diffs.append(f"{location_of(out_file)}: target-language missing in output")
        elif in_lang is not None and in_lang != out_lang:
            diffs.append(f"{location_of(out_file)}: existing target-language was changed")
        for f in (in_file, out_file):
            if "target-language" in f.attrib:
                del f.attrib["target-language"]

    diffs.extend(structural_diff(input_tree.getroot(), output_tree.getroot()))
    in_before, in_after = _doc_level(input_tree)
    out_before, out_after = _doc_level(output_tree)
    if len(in_before) != len(out_before) or len(in_after) != len(out_after):
        diffs.append("document-level comments or processing instructions differ")
    else:
        for left, right in zip(in_before + in_after, out_before + out_after, strict=True):
            if structural_diff(left, right):
                diffs.append("document-level comment or processing instruction differs")
    if len(diffs) > MAX_REPORTED:
        extra = len(diffs) - MAX_REPORTED
        diffs = [*diffs[:MAX_REPORTED], f"... and {extra} more differences"]
    return diffs
