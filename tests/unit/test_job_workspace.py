from __future__ import annotations

from xliff_ai.application.job_workspace import create_next_job


def test_create_next_job_starts_at_one_with_expected_layout(tmp_path) -> None:
    jobs = tmp_path / "job"

    workspace = create_next_job(jobs)

    assert workspace.serial == 1
    assert workspace.root == jobs / "job1"
    assert workspace.input_dir.is_dir()
    assert workspace.output_dir.is_dir()
    assert workspace.provider_config.read_text(encoding="utf-8") == "{}\n"
    assert sorted(path.name for path in workspace.root.iterdir()) == ["in", "out"]


def test_create_next_job_uses_highest_serial_and_ignores_other_names(tmp_path) -> None:
    jobs = tmp_path / "job"
    jobs.mkdir()
    for name in ("job1", "job2", "job7", "job0", "jobx", "archive"):
        (jobs / name).mkdir()
    (jobs / "job99").write_text("not a directory", encoding="utf-8")

    workspace = create_next_job(jobs)

    assert workspace.serial == 8
    assert workspace.root.name == "job8"


def test_create_next_job_advances_on_repeated_calls(tmp_path) -> None:
    jobs = tmp_path / "jobs"

    first = create_next_job(jobs)
    second = create_next_job(jobs)

    assert (first.root.name, second.root.name) == ("job1", "job2")
