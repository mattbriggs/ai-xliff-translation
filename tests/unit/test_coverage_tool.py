"""The coverage gate itself must fail below either threshold."""

import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_coverage", Path(__file__).parents[2] / "tools" / "check_coverage.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)


def report(tmp_path, lines, branches):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"totals": {"covered_lines": lines, "num_statements": 100,
                                        "covered_branches": branches, "num_branches": 100}}))
    return str(p)


def test_gate_thresholds(tmp_path, capsys):
    assert cc.main(["x", report(tmp_path, 95, 90)]) == 0
    assert cc.main(["x", report(tmp_path, 89, 90)]) == 1
    assert cc.main(["x", report(tmp_path, 95, 84)]) == 1
    assert cc.main(["x", str(tmp_path / "missing.json")]) == 2


def test_empty_report_counts_as_full():
    assert cc.measure({"totals": {"covered_lines": 0, "num_statements": 0}}) == (100.0, 100.0)
