"""Required checks must evaluate both PRs and native merge-group commits."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_WORKFLOWS = {
    "checks.yml": ["checks"],
    "history-and-vendored.yaml": ["vendored-sync", "validate-history"],
    "validate-strict.yaml": ["validate-strict"],
}


@pytest.mark.parametrize("filename", REQUIRED_WORKFLOWS)
def test_required_workflow_reports_for_every_pr_and_merge_group(filename):
    document = yaml.safe_load((ROOT / ".github/workflows" / filename).read_text())
    events = document.get("on", document.get(True))
    assert "pull_request" in events
    assert not events["pull_request"], "workflow filters can leave a required PR check pending"
    assert events["merge_group"] == {"types": ["checks_requested"]}
    assert document["permissions"] == {"contents": "read"}
    concurrency = document["concurrency"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    assert "github.run_id" in concurrency["group"]
    for job_id, job in document["jobs"].items():
        if filename == "checks.yml" and job_id == "checks":
            assert job["if"] == "${{ always() }}"
        else:
            assert "if" not in job, "a required job must not skip the queue commit"
        for step in job.get("steps", []):
            if step.get("uses", "").startswith("actions/checkout@"):
                assert "ref" not in step.get("with", {}), (
                    "checkout must evaluate the event's combined commit"
                )


def test_required_job_contexts_remain_stable():
    for filename, expected in REQUIRED_WORKFLOWS.items():
        document = yaml.safe_load((ROOT / ".github/workflows" / filename).read_text())
        observed = []
        for job_id, job in document["jobs"].items():
            versions = job.get("strategy", {}).get("matrix", {}).get("python-version")
            if "uses" in job:
                observed.append(f"{job_id} / {job_id}")
            elif versions:
                for version in versions:
                    name = job.get("name")
                    observed.append(
                        name.replace("${{ matrix.python-version }}", version)
                        if name
                        else f"{job_id} ({version})"
                    )
            else:
                observed.append(job.get("name", job_id))
        if filename == "checks.yml":
            expected = [*expected, "audits", "tests"]
            worker = document["jobs"]["tests"]
            assert worker["strategy"] == {"fail-fast": False, "matrix": {"part": [1, 2, 3]}}
            assert not worker.get("continue-on-error")
            assert not document["jobs"]["audits"].get("continue-on-error")
            assert set(worker["outputs"]) == {"part1", "part2", "part3"}
            runs = [s["run"] for s in worker["steps"]
                    if "run" in s and "if" not in s and not s.get("continue-on-error")]
            assert 'just test --ci-part=${{ matrix.part }} --durations=20' in runs
            gate = document["jobs"]["checks"]
            assert gate["needs"] == ["audits", "tests"]
            assert not gate.get("continue-on-error")
            step, = gate["steps"]
            assert "if" not in step and not step.get("continue-on-error")
            # Run the actual shell guard with each dependency absent in turn.
            values = {"needs.audits.result": "success", "needs.tests.result": "success"}
            for part in (1, 2, 3):
                key = f"part{part}"
                assert worker["outputs"][key] == "${{ steps.done.outputs." + key + " }}"
                values["needs.tests.outputs." + key] = "ok"
            for missing in (None, *values):
                command = step["run"]
                for key, value in values.items():
                    command = command.replace("${{ " + key + " }}", "" if key == missing else value)
                result = subprocess.run(["bash", "-c", command])
                assert (result.returncode == 0) == (missing is None)
        assert sorted(observed) == sorted(expected)


def test_merge_group_validates_the_full_corpus_without_pr_fields(tmp_path):
    document = yaml.safe_load((ROOT / ".github/workflows/validate-strict.yaml").read_text())
    step = next(s for s in document["jobs"]["validate-strict"]["steps"] if s.get("id") == "scope")
    run = step["run"].replace("${{ github.event_name }}", "merge_group")
    run = run.replace("${{ github.event.pull_request.base.sha }}", "")
    run = run.replace("${{ github.event.pull_request.head.sha }}", "")
    output = tmp_path / "output"
    result = subprocess.run(
        ["bash", "-c", run],
        cwd=tmp_path,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == ["mode=full", "changed_count=0"]


def test_checks_installs_dev_dependencies_from_the_committed_lock():
    workflow = yaml.safe_load((ROOT / ".github/workflows/checks.yml").read_text())
    for job in ("audits", "tests"):
        commands = [step.get("run", "").split() for step in workflow["jobs"][job]["steps"]]
        syncs = [cmd for cmd in commands if cmd[:2] == ["uv", "sync"]]
        assert syncs
        for cmd in syncs:
            assert "--locked" in cmd and cmd[cmd.index("--extra") + 1] == "dev"
