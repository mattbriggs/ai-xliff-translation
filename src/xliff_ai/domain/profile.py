"""Versioned processing profile: which XLIFF constructs are supported.

REQ-011 requires every listed construct to be explicitly classified and no
unclassified construct to be processed silently. :func:`classify_inline` is the
single place that decides; anything it does not know is *unsupported*.

The conservative first-release profile supports plain text plus the five
code forms that have tokenizer, reconstruction, and fixture coverage:
``<g>``, ``<x/>``, ``<ph>``, ``<bpt>/<ept>``, and ``<bx/>/<ex/>``.
"""

from __future__ import annotations

from dataclasses import dataclass

from xliff_ai.contracts.inventory import Support
from xliff_ai.contracts.job import EmptyTargetPolicy, SchemaProfile

PROFILE_ID = "conservative-text-and-codes"
PROFILE_VERSION = "1.0.0"
XLIFF_NS = "urn:oasis:names:tc:xliff:document:1.2"

#: Inline element names that carry a protected-token role.
SUPPORTED_CODES: frozenset[str] = frozenset({"g", "x", "ph", "bpt", "ept", "bx", "ex"})


@dataclass(frozen=True)
class ConstructRule:
    """One row of the construct support matrix."""

    construct: str
    support: Support
    note: str


#: The explicit support matrix published in ``site/profiles.md``.
CONSTRUCT_MATRIX: tuple[ConstructRule, ...] = (
    ConstructRule("plain text", Support.SUPPORTED, "Sent to the provider with tokens."),
    ConstructRule("g", Support.SUPPORTED, "Open and close tokens; must nest properly."),
    ConstructRule("x", Support.SUPPORTED, "Standalone token."),
    ConstructRule("ph", Support.SUPPORTED, "Standalone token; native content stays local."),
    ConstructRule("bpt/ept", Support.SUPPORTED, "Paired tokens; pairing by rid, else id."),
    ConstructRule("bx/ex", Support.SUPPORTED, "Paired tokens; pairing by rid, else id."),
    ConstructRule("segmented content", Support.UNSUPPORTED, "seg-source or mrk mtype=seg."),
    ConstructRule("sub", Support.UNSUPPORTED, "Translatable sub-flow inside a code."),
    ConstructRule("it", Support.UNSUPPORTED, "Isolated code; no pairing partner to verify."),
    ConstructRule("mrk", Support.UNSUPPORTED, "Annotation markers are not reconstructed."),
    ConstructRule("merged translations", Support.UNSUPPORTED, "group merged-trans=yes."),
    ConstructRule("binary units", Support.UNSUPPORTED, "bin-unit and units nested in it."),
    ConstructRule(
        "extension in translatable content",
        Support.UNSUPPORTED,
        "Non-XLIFF element inside an eligible unit.",
    ),
    ConstructRule(
        "extension elsewhere",
        Support.SUPPORTED,
        "Preserved and verified by the preservation check; vocabulary is not validated.",
    ),
    ConstructRule("comment or processing instruction in source", Support.UNSUPPORTED, ""),
    ConstructRule("any other element in source", Support.UNSUPPORTED, "Unclassified."),
)


def classify_inline(local_name: str, mtype: str | None = None) -> tuple[str, Support]:
    """Classify an XLIFF-namespace element found inside ``<source>``.

    :param local_name: Local element name.
    :param mtype: ``mtype`` attribute for ``mrk`` elements.
    :return: ``(construct label, support)``. Unknown names are unsupported.
    """
    if local_name in SUPPORTED_CODES:
        return local_name, Support.SUPPORTED
    if local_name == "sub":
        return "sub", Support.UNSUPPORTED
    if local_name == "it":
        return "it", Support.UNSUPPORTED
    if local_name == "mrk":
        if mtype == "seg":
            return "segmented content", Support.UNSUPPORTED
        return "mrk", Support.UNSUPPORTED
    return f"unclassified:{local_name}", Support.UNSUPPORTED


@dataclass(frozen=True)
class ProcessingProfile:
    """Runtime view of the profile selected for one job."""

    schema_profile: SchemaProfile
    empty_target_policy: EmptyTargetPolicy
    block_unvalidated_extensions: bool
    profile_id: str = PROFILE_ID
    version: str = PROFILE_VERSION
