"""Project test entry points must use the Python environment selected by uv."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("recipe", ["test *args", "test-record-reviews"])
def test_recipe_uses_project_python(recipe):
    source = (ROOT / "justfile").read_text()
    command = source.split(f"\n{recipe}:\n", 1)[1].splitlines()[0].split()
    assert command[:2] == ["uv", "run"]
    index = command.index("pytest")
    assert command[index - 2:index] == ["python", "-m"]
    assert ["--extra", "dev"] in [command[i:i + 2] for i in range(index)]


def test_wrong_interpreter_stops_before_collection(tmp_path):
    env = dict(os.environ, VIRTUAL_ENV=str(tmp_path / "moved-env"), UV_RUN_RECURSION_DEPTH="1")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", __file__],
        cwd=ROOT, env=env, capture_output=True, text=True,
    )
    assert proc.returncode == pytest.ExitCode.USAGE_ERROR
    assert "test interpreter" in proc.stderr and "uv sync" in proc.stderr
