"""Regression tests for the frozen #1886 post-install audit."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_registry_post_install as audit  # noqa: E402


def test_patch_ignores_display_preferences_but_rejects_changed_bytes(tmp_path, monkeypatch):
    # Use a real Git tree without depending on a configured author or commit hooks.
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "0")
    work = tmp_path / "work"
    work.mkdir()
    audit.git(work, "init", "-q")
    paths = ["data/traits/a.yaml", "data/traits/b.yaml"]
    (work / "data/traits").mkdir(parents=True)
    for path in paths:
        (work / path).write_text("identifier: example\n\nend: true\n")
    audit.git(work, "add", "data/traits")
    pin = audit.git(work, "write-tree").decode().strip()
    monkeypatch.setattr(audit, "PIN", pin)
    for path in paths:
        with (work / path).open("a") as record:
            record.write("one: 1\ntwo: 2\nthree: 3\n")
    diff = audit.git(work, "diff", "--abbrev=11", pin, "--", "data/traits")
    monkeypatch.setattr(audit, "PATCH", audit.digest(diff))
    (tmp_path / "identity.patch").write_bytes(diff)
    (tmp_path / "changed.txt").write_text("".join(f"{path}\n" for path in paths))
    rows = [{"path": path, "projected_sha256": audit.digest((work / path).read_bytes())} for path in paths]
    expected = audit.patch(tmp_path, rows)
    assert expected["additions"] == 6

    (work / "reverse").write_text("data/traits/b.yaml\n")
    for key, value in (("diff.context", "0"), ("diff.noPrefix", "true"),
                       ("diff.suppressBlankEmpty", "true"), ("diff.orderFile", "reverse")):
        audit.git(work, "config", "--local", key, value)
    assert audit.git(work, "diff", "--abbrev=11", pin) != diff
    assert audit.patch(tmp_path, rows) == expected

    target = work / paths[0]
    target.write_text(target.read_text().replace("two: 2", "two: 9"))
    with pytest.raises(ValueError, match="live patch drift"):
        audit.patch(tmp_path, rows)
