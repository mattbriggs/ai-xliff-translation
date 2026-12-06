"""Stage: enumerate and classify (REQ-004, REQ-006, REQ-011).

Every ``<file>``, nested ``<group>``, ``<trans-unit>``, existing ``<target>``,
inline code, namespace, and extension is accounted for. Constructs are
classified against the active profile; the stage never decides eligibility.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from lxml import etree

from xliff_ai.adapters.xliff_parser import (
    file_key,
    local_name,
    location_of,
    tag,
)
from xliff_ai.contracts.inventory import (
    ConstructFinding,
    FileRecord,
    Inventory,
    Support,
    TargetState,
    UnitRecord,
)
from xliff_ai.domain.profile import SUPPORTED_CODES, XLIFF_NS, classify_inline

_XML_NS = "http://www.w3.org/XML/1998/namespace"


@dataclass(frozen=True)
class InventoryResult:
    """Inventory plus handles to the elements it describes.

    :ivar unit_elements: ``UnitRecord.ordinal`` to its ``<trans-unit>``.
    :ivar file_elements: file key to its ``<file>``.
    """

    inventory: Inventory
    unit_elements: dict[int, etree._Element]
    file_elements: dict[str, etree._Element]


def _is_blank(element: etree._Element) -> bool:
    return len(element) == 0 and not (element.text or "").strip()


class _Builder:
    def __init__(self) -> None:
        self.units: list[UnitRecord] = []
        self.constructs: list[ConstructFinding] = []
        self.unit_elements: dict[int, etree._Element] = {}
        self.group_count = 0
        self.existing_targets = 0
        self.code_counts: Counter[str] = Counter()
        self.ordinal = 0

    def walk(self, container: etree._Element, fkey: str, ancestors: tuple[str, ...],
             merged: str | None, blocked: str | None, dup_ids: set[str | None]) -> None:
        for child in container:
            if not isinstance(child.tag, str):
                continue
            name = local_name(child) if child.tag.startswith(f"{{{XLIFF_NS}}}") else None
            if name == "group":
                self.group_count += 1
                translate = child.get("translate")
                new_anc = (translate, *ancestors) if translate is not None else ancestors
                new_merged = merged
                if child.get("merged-trans") == "yes":
                    new_merged = location_of(child)
                    self.constructs.append(ConstructFinding(
                        name="merged translations", support=Support.UNSUPPORTED,
                        file_key=fkey, unit_id=None, location=location_of(child),
                        detail="group merged-trans=yes"))
                self.walk(child, fkey, new_anc, new_merged, blocked, dup_ids)
            elif name == "trans-unit":
                self._unit(child, fkey, ancestors, merged, blocked, dup_ids)
            elif name == "bin-unit":
                loc = location_of(child)
                self.constructs.append(ConstructFinding(
                    name="binary units", support=Support.UNSUPPORTED, file_key=fkey,
                    unit_id=child.get("id"), location=loc, detail="bin-unit"))
                self.walk(child, fkey, ancestors, merged, "bin-unit", dup_ids)

    def _unit(self, unit: etree._Element, fkey: str, ancestors: tuple[str, ...],
              merged: str | None, blocked: str | None, dup_ids: set[str | None]) -> None:
        self.ordinal += 1
        uid = unit.get("id")
        loc = location_of(unit)
        found: list[ConstructFinding] = []

        def add(name: str, support: Support, where: str, detail: str = "") -> None:
            found.append(ConstructFinding(name=name, support=support, file_key=fkey,
                                          unit_id=uid, location=where, detail=detail))

        if merged is not None:
            add("merged translations", Support.UNSUPPORTED, merged, "enclosing group")
        source = unit.find(tag("source"))
        target = unit.find(tag("target"))
        for child in unit:
            if not isinstance(child.tag, str):
                continue
            if etree.QName(child).namespace != XLIFF_NS:
                add("extension in translatable content", Support.UNSUPPORTED,
                    location_of(child), "non-XLIFF element inside <trans-unit>")
            elif local_name(child) == "seg-source":
                add("segmented content", Support.UNSUPPORTED, location_of(child), "seg-source")
        if source is not None:
            for node in source.iterdescendants():
                if not isinstance(node.tag, str):
                    add("comment or processing instruction in source", Support.UNSUPPORTED,
                        loc + "/source", "")
                    continue
                if etree.QName(node).namespace != XLIFF_NS:
                    add("extension in translatable content", Support.UNSUPPORTED,
                        location_of(node), "non-XLIFF element inside <source>")
                    continue
                label, support = classify_inline(local_name(node), node.get("mtype"))
                if support is Support.UNSUPPORTED:
                    add(label, support, location_of(node))
                elif label in SUPPORTED_CODES:
                    self.code_counts[label] += 1
        if target is None:
            state = TargetState.ABSENT
        else:
            self.existing_targets += 1
            state = TargetState.EMPTY if _is_blank(target) else TargetState.POPULATED
        self.units.append(UnitRecord(
            file_key=fkey, unit_id=uid, location=loc, ordinal=self.ordinal,
            translate_attr=unit.get("translate"), ancestor_translate=ancestors,
            has_source=source is not None, source_empty=source is None or _is_blank(source),
            target_state=state, duplicate_id=uid is None or uid in dup_ids,
            blocked_context=blocked, constructs=tuple(found)))
        self.unit_elements[self.ordinal] = unit
        self.constructs.extend(found)


def _extension_namespaces(tree: etree._ElementTree) -> tuple[str, ...]:
    found: set[str] = set()
    for node in tree.iter():
        if not isinstance(node.tag, str):
            continue
        ns = etree.QName(node).namespace
        if ns and ns != XLIFF_NS:
            found.add(ns)
        for attr in node.attrib:
            ans = etree.QName(attr).namespace
            if ans and ans not in (XLIFF_NS, _XML_NS):
                found.add(ans)
    return tuple(sorted(found))


def build_inventory(tree: etree._ElementTree) -> InventoryResult:
    """Inventory a parsed, schema-valid XLIFF 1.2 document.

    :param tree: Parsed document (not mutated).
    :return: Inventory records and element handles.
    """
    builder = _Builder()
    files: list[FileRecord] = []
    file_elements: dict[str, etree._Element] = {}
    root = tree.getroot()
    for index, file_el in enumerate(root.iterchildren(tag("file")), start=1):
        fkey = file_key(index, file_el.get("original"))
        file_elements[fkey] = file_el
        ids = Counter(tu.get("id") for tu in file_el.iter(tag("trans-unit")))
        dup = {uid for uid, n in ids.items() if n > 1}
        before = len(builder.units)
        body = file_el.find(tag("body"))
        if body is not None:
            builder.walk(body, fkey, (), None, None, dup)
        files.append(FileRecord(
            file_key=fkey, index=index, original=file_el.get("original") or "",
            source_language=file_el.get("source-language") or "",
            target_language=file_el.get("target-language"),
            location=location_of(file_el), unit_count=len(builder.units) - before))
    inventory = Inventory(
        files=tuple(files), units=tuple(builder.units), constructs=tuple(builder.constructs),
        group_count=builder.group_count, existing_target_count=builder.existing_targets,
        inline_code_counts=dict(sorted(builder.code_counts.items())),
        extension_namespaces=_extension_namespaces(tree))
    return InventoryResult(inventory, builder.unit_elements, file_elements)
