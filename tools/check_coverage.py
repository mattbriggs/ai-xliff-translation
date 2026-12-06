"""Fail unless line and branch coverage meet the plan's thresholds.

Usage::

    pytest --cov=xliff_ai --cov-branch --cov-report=json
    python tools/check_coverage.py [coverage.json]

Thresholds (implementation plan section 7): at least 90% line coverage and at
least 85% branch coverage for ``src/xliff_ai``. Coverage percentages do not
replace the named AC-01..AC-08 tests; they only gate regressions.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LINE_MIN = 90.0
BRANCH_MIN = 85.0


def measure(report: dict) -> tuple[float, float]:
    """Return ``(line %, branch %)`` from a coverage.py JSON report."""
    t = report["totals"]
    lines = 100.0 * t["covered_lines"] / t["num_statements"] if t["num_statements"] else 100.0
    branches = (
        100.0 * t["covered_branches"] / t["num_branches"] if t.get("num_branches") else 100.0
    )
    return lines, branches


def main(argv: list[str]) -> int:
    """Print measured coverage and return 1 if either threshold is missed."""
    path = Path(argv[1] if len(argv) > 1 else "coverage.json")
    if not path.is_file():
        print(f"coverage report not found: {path}", file=sys.stderr)
        return 2
    lines, branches = measure(json.loads(path.read_text(encoding="utf-8")))
    print(f"line coverage:   {lines:6.2f}%  (minimum {LINE_MIN}%)")
    print(f"branch coverage: {branches:6.2f}%  (minimum {BRANCH_MIN}%)")
    if lines < LINE_MIN or branches < BRANCH_MIN:
        print("coverage below threshold", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
