"""REQ-027 to REQ-030: command-line surface, exit status, and printed output."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.conftest import FIXTURES, unit, xliff
from xliff_ai.cli import build_parser, main


def args(tmp_path, *extra, src=None):
    inp = tmp_path / "in.xlf"
    inp.write_text(src or xliff(unit("1", "TOPSECRETSOURCE")))
    return ["translate", str(inp), "-o", str(tmp_path / "out.xlf"), "--target-locale", "de",
            "--provider", "pseudo", *extra]


def test_success_prints_counts_and_paths_only(tmp_path, capsys):
    assert main(args(tmp_path)) == 0
    out = capsys.readouterr()
    assert "Translated: 1" in out.out and "Skipped:    0" in out.out and "Blocked:    0" in out.out
    assert str(tmp_path / "out.xlf") in out.out and "out.xlf.report.json" in out.out
    assert "TOPSECRETSOURCE" not in out.out + out.err           # REQ-030
    assert "[de]" not in out.out + out.err                       # no candidate text either


def test_blocked_run_exit_1_lists_blockers_without_text(tmp_path, capsys):
    src = xliff(unit("1", '<ph id="1">TOPSECRETSOURCE<sub>x</sub></ph>'))
    assert main(args(tmp_path, src=src)) == 1
    out = capsys.readouterr().out
    assert "Output:     not published" in out and "blocker: UNSUPPORTED_CONSTRUCT" in out
    assert "TOPSECRETSOURCE" not in out
    assert not (tmp_path / "out.xlf").exists()


def test_many_blockers_are_truncated_with_pointer_to_report(tmp_path, capsys):
    src = xliff("".join(unit(str(i), '<it id="1" pos="open">x</it>') for i in range(15)))
    assert main(args(tmp_path, src=src)) == 1
    assert "... 5 more in the report" in capsys.readouterr().out


@pytest.mark.parametrize(
    "extra",
    [["--target-locale", "bad locale!"], ["--retry-limit", "-3"]],
)
def test_invalid_configuration_exit_2(tmp_path, capsys, extra):
    a = args(tmp_path)
    assert main(a + extra) == 2
    assert capsys.readouterr().err.startswith("error:")


def test_unknown_provider_and_bad_provider_config_exit_2(tmp_path, capsys):
    a = args(tmp_path)
    a[a.index("pseudo")] = "nonesuch"
    assert main(a) == 2
    assert main(args(tmp_path, "--provider-config", str(tmp_path / "missing.json"))) == 2
    assert main(args(tmp_path, "--credential-env", "DEFINITELY_UNSET_VAR_XYZ")) == 0  # pseudo ignores it


def test_missing_required_arguments_exit_2_via_argparse():
    with pytest.raises(SystemExit) as exc:
        main(["translate", "x.xlf"])
    assert exc.value.code == 2


def test_all_srs_cli_inputs_are_exposed():
    help_text = build_parser().parse_args(
        ["translate", "i", "-o", "o", "--target-locale", "fr", "--provider", "pseudo"])
    for attr in ("input", "output", "target_locale", "provider", "provider_config", "profile",
                 "retry_limit", "report", "max_input_bytes", "max_units", "max_response_chars",
                 "max_runtime_seconds"):
        assert hasattr(help_text, attr)


def test_report_path_option_and_policy_flags(tmp_path):
    rp = tmp_path / "custom" / "r.json"
    assert main(args(tmp_path, "--report", str(rp), "--profile", "strict",
                     "--empty-target-policy", "fill", "--block-unvalidated-extensions")) == 0
    assert json.loads(rp.read_text())["status"] == "SUCCEEDED"


def test_interrupt_exit_130(tmp_path, monkeypatch, capsys):
    import xliff_ai.cli as cli

    def boom(config):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_translation", boom)
    assert main(args(tmp_path)) == 130
    assert "no output was published" in capsys.readouterr().err


def test_profile_command_lists_every_required_construct(capsys):
    assert main(["profile"]) == 0
    text = capsys.readouterr().out
    for construct in ("g", "x", "ph", "bpt/ept", "bx/ex", "segmented content", "sub", "it",
                      "merged translations", "binary units", "extension in translatable content"):
        assert construct in text
    assert main(["profile", "--format", "markdown"]) == 0
    assert "| Construct | Support | Note |" in capsys.readouterr().out


def test_job_create_command_numbers_and_prints_workspace(tmp_path, capsys):
    jobs = tmp_path / "job"
    (jobs / "job1").mkdir(parents=True)
    (jobs / "job4").mkdir()

    assert main(["job", "create", "--jobs-dir", str(jobs)]) == 0

    output = capsys.readouterr().out
    created = jobs / "job5"
    assert str(created) in output
    assert (created / "in" / "lm-studio-provider.json").read_text() == "{}\n"
    assert (created / "out").is_dir()


def test_console_script_and_module_entry_work(tmp_path):
    a = args(tmp_path)
    done = subprocess.run([sys.executable, "-m", "xliff_ai.cli", *a], capture_output=True, text=True)
    assert done.returncode == 0 and "SUCCEEDED" in done.stdout
    ver = subprocess.run([sys.executable, "-m", "xliff_ai.cli", "--version"], capture_output=True,
                         text=True)
    assert ver.stdout.startswith("xliff-ai ")


def test_fixture_end_to_end_through_cli(tmp_path, capsys):
    out = tmp_path / "o.xlf"
    code = main(["translate", str(FIXTURES / "multi_file_groups.xlf"), "-o", str(out),
                 "--target-locale", "ja-JP", "--provider", "pseudo"])
    assert code == 0 and "Translated: 4" in capsys.readouterr().out
