"""Local, fail-closed AI translation of XLIFF 1.2 files (SRS 041).

The package keeps XLIFF parsing, eligibility, token protection, target
reconstruction, validation, and publication local. A translation provider only
ever sees one protected text string per unit and returns a candidate string.

Public entry points:

* :func:`xliff_ai.api.run_translation` for Python callers.
* ``xliff-ai translate`` (:mod:`xliff_ai.cli`) for the command line.
"""

__version__ = "0.1.0"
