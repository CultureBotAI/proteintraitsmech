"""Regression tests for the frozen #1886 post-install audit."""

from pathlib import Path
import shlex
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_registry_1884_control as yeast  # noqa: E402
import m5_registry_post_install as audit  # noqa: E402


def test_wrong_checkout_leaves_no_directory(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(yeast, "ROOT", root)
    monkeypatch.setattr(yeast, "OUTPUT", root / ".temp/registry-1884.json")
    monkeypatch.setattr(yeast, "git", lambda *args: b"wrong revision\n")
    with pytest.raises(ValueError, match="unexpected checkout"):
        yeast.write_receipt(root, root / "profiles.jsonl")
    assert not (root / ".temp").exists()


def test_yeast_receipt_preflight(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    path = root / ".temp/registry-1884.json"
    monkeypatch.setattr(yeast, "ROOT", root)
    monkeypatch.setattr(yeast, "OUTPUT", path)
    monkeypatch.setattr(yeast, "check_checkout", lambda: None)
    monkeypatch.setattr(yeast, "_control", lambda *_: {"rows": [{}]})
    yeast.write_receipt(root, root / "profiles.jsonl")
    original = path.read_bytes()
    assert original
    monkeypatch.setattr(yeast, "_control", lambda *_: pytest.fail("unexpected archive scan"))
    with pytest.raises(ValueError, match="receipt already exists"):
        yeast.write_receipt(root, root / "profiles.jsonl")
    assert path.read_bytes() == original
    saved = path.parent.rename(root / "saved")
    path.parent.symlink_to(saved, target_is_directory=True)
    with pytest.raises(ValueError, match="unexpected receipt directory"):
        yeast.write_receipt(root, root / "profiles.jsonl")


@pytest.mark.parametrize("dependency", ["scripts/validator.py", "pyproject.toml", "uv.lock"])
def test_yeast_rejects_changed_dependencies(tmp_path, monkeypatch, dependency):
    root = tmp_path.resolve()
    monkeypatch.setattr(yeast, "ROOT", root)
    audit.git(root, "init", "-q")
    module = root / dependency
    module.parent.mkdir(exist_ok=True)
    module.write_text("version = 1\n")
    audit.git(root, "add", dependency)
    # A tree object suffices for the diff. Supply just the revision lookup.
    pin = yeast.git("write-tree").decode().strip()
    monkeypatch.setattr(yeast, "PIN", pin)
    git = yeast.git
    monkeypatch.setattr(yeast, "git", lambda *args: pin.encode() if args == ("rev-parse", "HEAD") else git(*args))
    yeast.check_checkout()
    module.write_text("version = 2\n")
    with pytest.raises(ValueError, match="modified audit dependencies"):
        yeast.check_checkout()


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

    lock = work / "data/grounding/.grounding-registries.lock"
    lock.parent.mkdir()
    lock.touch()
    assert audit.patch(tmp_path, rows) == expected
    lock.unlink()
    assert audit.patch(tmp_path, rows) == expected
    (work / ".gitignore").write_text("*.extra\n")
    stray = lock.with_suffix(".extra")
    stray.touch()
    with pytest.raises(ValueError, match="extra data files"):
        audit.patch(tmp_path, rows)
    stray.unlink()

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


def test_registry_control_input_paths(tmp_path, monkeypatch, capsys):
    work = tmp_path / "archive root"
    profiles = tmp_path / "original profiles.jsonl"
    guide = (yeast.ROOT / "research/model-organism-sequence-links.md").read_text(encoding="utf-8")
    script = "scripts/adhoc/m5_registry_1884_control.py"
    command, = (line for line in guide.replace("\\\n", "").splitlines()
                if line.startswith("uv ") and script in line)
    command = command.replace("$PTM_WORK_ROOT", str(work)).replace("$PTM_PROFILES", str(profiles))
    monkeypatch.setattr(sys, "argv", shlex.split(command[command.index(script):]))
    calls = []
    monkeypatch.setattr(yeast, "write_receipt", lambda *paths: calls.append(paths))
    for option, create in [("--work-root", work.mkdir), ("--profiles", profiles.touch)]:
        with pytest.raises(SystemExit) as exc:
            yeast.main()
        assert exc.value.code == 2 and option in capsys.readouterr().err
        assert not calls
        create()
    yeast.main()
    assert calls == [(work.resolve(), profiles.resolve())]
