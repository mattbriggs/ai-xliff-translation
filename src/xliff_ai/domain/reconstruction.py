"""Candidate validation and local target reconstruction (REQ-014, 017 to 019).

Three responsibilities, all deterministic and provider-independent:

1. :func:`check_candidate` decides whether a provider string may be accepted:
   token multiset exactness first, then code structure.
2. :func:`build_target_content` builds ``<target>`` mixed content from an
   accepted candidate and *copies of the protected source nodes*.
3. :func:`verify_target_codes` re-checks the *built* target against its source,
   independently of the candidate that produced it.

Movement rule (the only movement the structure checker can validate): text and
codes may be reordered freely provided that ``<g>`` elements nest properly, an
opener precedes its closer, and both ends of a ``bpt/ept`` or ``bx/ex`` pair
sit in the same enclosing ``<g>``.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from lxml import etree

from xliff_ai.domain.errors import ReasonCode
from xliff_ai.domain.profile import XLIFF_NS
from xliff_ai.domain.protection import (
    TOKEN_SCAN_RE,
    TOKEN_SHAPE_RE,
    ProtectedCode,
    ProtectedUnit,
)

_XML_ILLEGAL = re.compile("[^\u0009\u000a\u000d -퟿-�\U00010000-\U0010ffff]")


@dataclass(frozen=True)
class CandidateFinding:
    """A reason a candidate or target was rejected. Never echoes candidate text."""

    code: ReasonCode
    check: str
    message: str


@dataclass(frozen=True)
class CodeEvent:
    """One code occurrence in document order, for pair and nesting checks."""

    role: str  # open | close | standalone
    kind: str
    key: str


def parse_token(raw: str) -> tuple[str, str] | None:
    """Return ``(role, number)`` if ``raw`` is a valid token, else ``None``."""
    match = TOKEN_SHAPE_RE.fullmatch(raw)
    if match is None:
        return None
    lead, number, trail = match.groups()
    if lead and trail:
        return None
    if lead:
        return "close", number
    if trail:
        return "standalone", number
    return "open", number


def scan_tokens(text: str) -> list[tuple[str, int]]:
    """Return every bracket-like span in ``text`` as ``(raw, offset)``."""
    return [(m.group(0), m.start()) for m in TOKEN_SCAN_RE.finditer(text)]


def check_structure(events: list[CodeEvent]) -> list[CandidateFinding]:
    """Validate nesting and pairing of a code event sequence.

    :param events: Events in document order.
    :return: Findings; empty means valid.
    """
    findings: list[CandidateFinding] = []
    stack: list[str] = []
    opened: dict[tuple[str, str], tuple[str, ...]] = {}
    closed: set[tuple[str, str]] = set()
    for event in events:
        if event.kind == "g":
            if event.role == "open":
                stack.append(event.key)
            elif not stack or stack[-1] != event.key:
                findings.append(CandidateFinding(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_nesting",
                    "Group codes are not properly nested."))
                return findings
            else:
                stack.pop()
            continue
        if event.kind in ("x", "ph"):
            continue
        family = "bpt" if event.kind in ("bpt", "ept") else "bx"
        ident = (family, event.key)
        if event.role == "open":
            if ident in opened:
                findings.append(CandidateFinding(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_pairing",
                    f"Duplicate opening code for pair {event.key}."))
            opened[ident] = tuple(stack)
        else:
            if ident not in opened or ident in closed:
                findings.append(CandidateFinding(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_pairing",
                    f"Closing code for pair {event.key} has no earlier opener."))
            elif opened[ident] != tuple(stack):
                findings.append(CandidateFinding(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_pairing",
                    f"Pair {event.key} spans different enclosing groups."))
            closed.add(ident)
    if stack:
        findings.append(CandidateFinding(
            ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_nesting",
            "A group code is never closed."))
    for ident in opened:
        if ident not in closed:
            findings.append(CandidateFinding(
                ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_pairing",
                f"Opening code for pair {ident[1]} is never closed."))
    return findings


def check_candidate(candidate_text: str, protected: ProtectedUnit) -> list[CandidateFinding]:
    """Decide whether a provider candidate may be accepted.

    Token checks (each a distinct ``check`` name so reports are specific):
    ``token_malformed``, ``token_unknown``, ``token_duplicate``, ``token_missing``.
    Then ``code_nesting`` / ``code_pairing``. Candidate text is never echoed.

    :param candidate_text: String returned by the provider.
    :param protected: Ledger for the unit.
    :return: Empty list when the candidate is acceptable.
    """
    findings: list[CandidateFinding] = []
    if _XML_ILLEGAL.search(candidate_text):
        return [CandidateFinding(ReasonCode.INVALID_CANDIDATE, "candidate_xml_chars",
                                 "Candidate contains characters that are illegal in XML.")]
    spans = scan_tokens(candidate_text)
    found: list[str] = []
    malformed = 0
    for raw, _ in spans:
        if parse_token(raw) is None:
            malformed += 1
        else:
            found.append(raw)
    counts = Counter(found)
    if malformed:
        findings.append(CandidateFinding(
            ReasonCode.TOKEN_MISMATCH, "token_malformed",
            f"{malformed} malformed token(s) in candidate."))
    unknown = sorted(t for t in counts if t not in protected.codes)
    if unknown:
        findings.append(CandidateFinding(
            ReasonCode.TOKEN_MISMATCH, "token_unknown",
            f"Unknown token(s): {', '.join(unknown)}."))
    duplicate = sorted(t for t, n in counts.items() if n > 1 and t in protected.codes)
    if duplicate:
        findings.append(CandidateFinding(
            ReasonCode.TOKEN_MISMATCH, "token_duplicate",
            f"Duplicated token(s): {', '.join(duplicate)}."))
    missing = sorted(t for t in protected.codes if t not in counts)
    if missing:
        findings.append(CandidateFinding(
            ReasonCode.TOKEN_MISMATCH, "token_missing",
            f"Missing token(s): {', '.join(missing)}."))
    if findings:
        return findings
    if protected.has_translatable_text:
        residue = TOKEN_SCAN_RE.sub("", candidate_text)
        if not residue.strip():
            return [CandidateFinding(ReasonCode.INVALID_CANDIDATE, "candidate_empty",
                                     "Candidate has no text outside protected tokens.")]
    events = []
    for raw, _ in spans:
        code = protected.codes[raw]
        events.append(CodeEvent(code.role, code.kind, code.key))
    return check_structure(events)


def build_target_content(target: etree._Element, candidate_text: str,
                         protected: ProtectedUnit) -> None:
    """Fill ``target`` with candidate text and copies of the source code nodes.

    The candidate must already have passed :func:`check_candidate`. Existing
    children and text of ``target`` are replaced (it is a new or empty target).

    :param target: Target element to populate (mutated in place).
    :param candidate_text: Accepted candidate string.
    :param protected: Ledger holding the detached source nodes.
    """
    import copy

    for child in list(target):
        target.remove(child)
    target.text = None

    # Each frame: [container, last child appended to it].
    stack: list[list[etree._Element | None]] = [[target, None]]

    def add_text(text: str) -> None:
        if not text:
            return
        container, last = stack[-1]
        assert container is not None
        if last is None:
            container.text = (container.text or "") + text
        else:
            last.tail = (last.tail or "") + text

    def add_node(node: etree._Element) -> etree._Element:
        container = stack[-1][0]
        assert container is not None
        container.append(node)
        stack[-1][1] = node
        return node

    position = 0
    for raw, start in scan_tokens(candidate_text):
        add_text(candidate_text[position:start])
        position = start + len(raw)
        code: ProtectedCode = protected.codes[raw]
        if code.kind == "g":
            if code.role == "open":
                node = add_node(copy.deepcopy(code.node))
                stack.append([node, None])
            else:
                stack.pop()
        else:
            add_node(copy.deepcopy(code.node))
    add_text(candidate_text[position:])


def _local(element: etree._Element) -> str:
    return etree.QName(element).localname


def _signature(element: etree._Element) -> tuple[object, ...]:
    attrs = tuple(sorted(element.attrib.items()))
    if _local(element) == "g":
        return ("g", attrs)
    return (element.tag, attrs, element.text or "", tuple(_signature(c) for c in element))


def _code_elements(parent: etree._Element) -> list[etree._Element]:
    found: list[etree._Element] = []
    for child in parent:
        if not isinstance(child.tag, str):
            continue
        found.append(child)
        if _local(child) == "g":
            found.extend(_code_elements(child))
    return found


def _events(parent: etree._Element, out: list[CodeEvent]) -> None:
    for child in parent:
        if not isinstance(child.tag, str):
            continue
        kind = _local(child)
        key = child.get("rid") or child.get("id") or ""
        if kind == "g":
            out.append(CodeEvent("open", "g", key))
            _events(child, out)
            out.append(CodeEvent("close", "g", key))
        elif kind in ("bpt", "bx"):
            out.append(CodeEvent("open", kind, key))
        elif kind in ("ept", "ex"):
            out.append(CodeEvent("close", kind, key))
        else:
            out.append(CodeEvent("standalone", kind, key))


def verify_target_codes(source: etree._Element, target: etree._Element) -> list[CandidateFinding]:
    """Check a built target against its source, independently of the candidate.

    Verifies that code identity, attributes, native content, and count match the
    source, that no unexpected element appears, and that pairing and nesting
    are valid in the actual target tree.
    """
    findings: list[CandidateFinding] = []
    for element in _code_elements(target):
        if element.tag != f"{{{XLIFF_NS}}}{_local(element)}" or _local(element) not in {
            "g", "x", "ph", "bpt", "ept", "bx", "ex"
        }:
            findings.append(CandidateFinding(
                ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_identity",
                f"Unexpected element <{_local(element)}> in target."))
            return findings
    src_sigs = Counter(_signature(e) for e in _code_elements(source))
    tgt_sigs = Counter(_signature(e) for e in _code_elements(target))
    if src_sigs != tgt_sigs:
        findings.append(CandidateFinding(
            ReasonCode.CODE_RELATIONSHIP_FAILURE, "code_identity",
            "Target codes differ from source codes in identity, attributes, or content."))
        return findings
    events: list[CodeEvent] = []
    _events(target, events)
    findings.extend(check_structure(events))
    return findings
