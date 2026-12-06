"""Protected-token ledger and provider request text (REQ-012, REQ-014, REQ-018).

Inline codes never reach the provider. Each supported code occurrence is
replaced by an opaque token drawn from this grammar::

    ⟦N⟧    opening code (g, bpt, bx)
    ⟦/N⟧   closing code (g, ept, ex); N is the number of its opener
    ⟦N/⟧   standalone code (x, ph)

``N`` is unique per occurrence (pairs share one number). Source text that
already contains ``⟦`` or ``⟧`` collides with the grammar and is blocked with
``TOKEN_COLLISION`` rather than escaped: an escape rule would add a second
syntax the provider could corrupt, and real files with these characters are
not yet known (see ``site/decisions.md``).

The original code nodes stay local as detached copies in
:class:`ProtectedCode`; the provider only sees the token string.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Literal

from lxml import etree

from xliff_ai.contracts.inventory import Support
from xliff_ai.domain.errors import ReasonCode
from xliff_ai.domain.profile import XLIFF_NS, classify_inline

TOKEN_OPEN = "⟦"  # ⟦
TOKEN_CLOSE = "⟧"  # ⟧

#: Exactly the three valid token shapes (a malformed ``⟦/1/⟧`` still matches the
#: regex and is rejected by :func:`parse_token`).
TOKEN_SHAPE_RE = re.compile(r"⟦(/?)([0-9]+)(/?)⟧")
#: Any bracketed span, or a stray bracket, so nothing bracket-like escapes the scan.
TOKEN_SCAN_RE = re.compile(r"⟦[^⟦⟧]*⟧|[⟦⟧]")

Role = Literal["open", "close", "standalone"]


@dataclass(frozen=True)
class ProtectedCode:
    """A protected inline code occurrence kept local to the pipeline.

    :ivar token: Token string sent to the provider.
    :ivar role: ``open``, ``close``, or ``standalone``.
    :ivar kind: XLIFF element local name.
    :ivar key: Pair number shared by an opener and its closer ("" if standalone).
    :ivar node: Detached copy of the source node. For ``g`` it is a childless shell.
    :ivar location: XPath-like source location.
    """

    token: str
    role: Role
    kind: str
    key: str
    node: etree._Element
    location: str


@dataclass(frozen=True)
class ProtectedUnit:
    """Provider-facing text plus the local ledger needed to rebuild the target."""

    text: str
    codes: dict[str, ProtectedCode]
    has_translatable_text: bool

    @property
    def expected_tokens(self) -> frozenset[str]:
        """Tokens that must appear exactly once in an accepted candidate."""
        return frozenset(self.codes)


@dataclass(frozen=True)
class ProtectionIssue:
    """A reason a unit cannot be protected safely."""

    code: ReasonCode
    check: str
    message: str
    location: str


@dataclass
class _Walker:
    parts: list[str] = field(default_factory=list)
    codes: dict[str, ProtectedCode] = field(default_factory=dict)
    issues: list[ProtectionIssue] = field(default_factory=list)
    counter: int = 0
    translatable: bool = False
    open_pairs: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)
    closed_pairs: set[tuple[str, str]] = field(default_factory=set)

    def _issue(self, code: ReasonCode, check: str, message: str, location: str) -> None:
        self.issues.append(ProtectionIssue(code, check, message, location))

    def _text(self, value: str | None, location: str) -> None:
        if not value:
            return
        if TOKEN_OPEN in value or TOKEN_CLOSE in value:
            self._issue(
                ReasonCode.TOKEN_COLLISION,
                "token_collision",
                "Source text contains a character reserved for protected tokens.",
                location,
            )
            return
        if value.strip():
            self.translatable = True
        self.parts.append(value)

    def _next(self) -> int:
        self.counter += 1
        return self.counter

    def _add(self, token: str, role: Role, kind: str, key: str, node: etree._Element,
             location: str) -> None:
        self.codes[token] = ProtectedCode(token, role, kind, key, node, location)
        self.parts.append(token)

    @staticmethod
    def _detached(node: etree._Element, *, shell: bool = False) -> etree._Element:
        duplicate = copy.deepcopy(node)
        if shell:
            for child in list(duplicate):
                duplicate.remove(child)
            duplicate.text = None
        duplicate.tail = None
        return duplicate

    def content(self, element: etree._Element, location: str) -> None:
        """Walk mixed content of ``element`` appending text and tokens."""
        self._text(element.text, location)
        counts: dict[str, int] = {}
        for child in element:
            if not isinstance(child.tag, str):
                self._issue(
                    ReasonCode.UNSUPPORTED_CONSTRUCT,
                    "unsupported_node",
                    "Comment, processing instruction, or entity inside source.",
                    location,
                )
                self._text(child.tail, location)
                continue
            qname = etree.QName(child)
            counts[qname.localname] = counts.get(qname.localname, 0) + 1
            child_loc = f"{location}/{qname.localname}[{counts[qname.localname]}]"
            if qname.namespace != XLIFF_NS:
                self._issue(
                    ReasonCode.UNSUPPORTED_CONSTRUCT,
                    "unsupported_extension",
                    "Extension element inside translatable content.",
                    child_loc,
                )
            else:
                label, support = classify_inline(qname.localname, child.get("mtype"))
                if support is Support.UNSUPPORTED:
                    self._issue(
                        ReasonCode.UNSUPPORTED_CONSTRUCT,
                        "unsupported_construct",
                        f"Unsupported construct: {label}.",
                        child_loc,
                    )
                else:
                    self._code(child, qname.localname, child_loc)
            self._text(child.tail, location)

    def _code(self, child: etree._Element, kind: str, location: str) -> None:
        if kind != "g" and len(child) > 0:
            self._issue(
                ReasonCode.UNSUPPORTED_CONSTRUCT,
                "unsupported_construct",
                f"Unsupported nested element inside <{kind}>.",
                location,
            )
            return
        if kind == "g":
            number = str(self._next())
            self._add(f"{TOKEN_OPEN}{number}{TOKEN_CLOSE}", "open", "g", number,
                      self._detached(child, shell=True), location)
            self.content(child, location)
            self._add(f"{TOKEN_OPEN}/{number}{TOKEN_CLOSE}", "close", "g", number,
                      self._detached(child, shell=True), location)
        elif kind in ("x", "ph"):
            number = str(self._next())
            self._add(f"{TOKEN_OPEN}{number}/{TOKEN_CLOSE}", "standalone", kind, "",
                      self._detached(child), location)
        else:
            self._paired(child, kind, location)

    def _paired(self, child: etree._Element, kind: str, location: str) -> None:
        family = "bpt" if kind in ("bpt", "ept") else "bx"
        pair_key = child.get("rid") or child.get("id") or ""
        ident = (family, pair_key)
        if kind in ("bpt", "bx"):
            if not pair_key or ident in self.open_pairs or ident in self.closed_pairs:
                self._issue(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE,
                    "code_pairing",
                    f"<{kind}> has a missing or duplicated pairing key.",
                    location,
                )
                return
            number = str(self._next())
            self.open_pairs[ident] = (number, kind)
            self._add(f"{TOKEN_OPEN}{number}{TOKEN_CLOSE}", "open", kind, number,
                      self._detached(child), location)
        else:
            opener = self.open_pairs.pop(ident, None)
            if opener is None:
                self._issue(
                    ReasonCode.CODE_RELATIONSHIP_FAILURE,
                    "code_pairing",
                    f"<{kind}> has no matching opening code before it.",
                    location,
                )
                return
            self.closed_pairs.add(ident)
            number = opener[0]
            self._add(f"{TOKEN_OPEN}/{number}{TOKEN_CLOSE}", "close", kind, number,
                      self._detached(child), location)


def protect_unit(source: etree._Element, location: str) -> tuple[ProtectedUnit | None,
                                                                 list[ProtectionIssue]]:
    """Turn a ``<source>`` element into provider text plus a local code ledger.

    :param source: The unit's ``<source>`` element (never mutated).
    :param location: XPath-like location for diagnostics.
    :return: ``(protected unit, [])`` or ``(None, issues)``. Any issue means the
        unit must be blocked; a unit is never partially protected.
    """
    walker = _Walker()
    walker.content(source, location)
    for (family, key), (_, kind) in walker.open_pairs.items():
        walker.issues.append(
            ProtectionIssue(
                ReasonCode.CODE_RELATIONSHIP_FAILURE,
                "code_pairing",
                f"<{kind}> with pairing key {key!r} ({family}) has no closing code.",
                location,
            )
        )
    if walker.issues:
        return None, walker.issues
    return (
        ProtectedUnit("".join(walker.parts), walker.codes, walker.translatable),
        [],
    )
