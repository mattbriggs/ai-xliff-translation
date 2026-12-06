"""Local XLIFF 1.2 schema validation (REQ-022, REQ-023, section 4.3).

Both OASIS schemas and the W3C ``xml.xsd`` they import are packaged with the
code and verified against ``PROVENANCE.json`` checksums before use. A resolver
redirects the schemas' ``http://www.w3.org/2001/xml.xsd`` import to the local
copy, so validation never touches the network.

This validates the *core* XLIFF vocabulary only. It does not prove extension
content valid; the validator never repairs anything.
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from lxml import etree

from xliff_ai.contracts.job import SchemaProfile
from xliff_ai.domain.errors import XliffAiError

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas" / "xliff_1_2"
_FILES = {
    SchemaProfile.STRICT: "xliff-core-1.2-strict.xsd",
    SchemaProfile.TRANSITIONAL: "xliff-core-1.2-transitional.xsd",
}


class SchemaIntegrityError(XliffAiError):
    """A packaged schema file does not match its recorded checksum."""


def verify_pinned_schemas() -> dict[str, str]:
    """Check every packaged schema against ``PROVENANCE.json``.

    :return: Mapping of file name to verified SHA-256.
    :raises SchemaIntegrityError: On any mismatch or missing file.
    """
    provenance = json.loads((SCHEMA_DIR / "PROVENANCE.json").read_text(encoding="utf-8"))
    verified: dict[str, str] = {}
    for name, meta in provenance["files"].items():
        path = SCHEMA_DIR / name
        if not path.is_file():
            raise SchemaIntegrityError(f"missing pinned schema {name}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != meta["sha256"]:
            raise SchemaIntegrityError(f"checksum mismatch for {name}")
        verified[name] = digest
    return verified


class _LocalXmlXsd(etree.Resolver):
    def resolve(self, system_url: str, public_id: str, context: Any = None) -> Any:
        if system_url.endswith("/2001/xml.xsd"):
            return self.resolve_filename(  # type: ignore[attr-defined]
                str(SCHEMA_DIR / "xml.xsd"), context)
        return None


@lru_cache(maxsize=2)
def _schema(profile: SchemaProfile) -> etree.XMLSchema:
    verify_pinned_schemas()
    parser = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)
    parser.resolvers.add(_LocalXmlXsd())
    doc = etree.parse(str(SCHEMA_DIR / _FILES[profile]), parser)
    return etree.XMLSchema(doc)


def schema_version_info(profile: SchemaProfile) -> str:
    """Identify the pinned schema file for the report."""
    return f"{_FILES[profile]}@{verify_pinned_schemas()[_FILES[profile]][:12]}"


def validate_core(tree: etree._ElementTree, profile: SchemaProfile) -> list[str]:
    """Validate ``tree`` against the selected core XLIFF schema.

    :param tree: Parsed document.
    :param profile: Strict or transitional.
    :return: Error descriptions (line, type, XPath) without document text, so
        reports cannot leak source content. Empty means valid.
    """
    schema = _schema(profile)
    if schema.validate(tree):
        return []
    return [
        f"line {e.line}: {e.type_name} at {e.path}" for e in schema.error_log  # type: ignore[attr-defined]
    ][:50]
