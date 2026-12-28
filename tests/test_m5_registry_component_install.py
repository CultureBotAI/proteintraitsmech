"""PTM #1945 installation, 2026-12-27. Exercise the gates on synthetic inputs only."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_registry_component_install as task  # noqa: E402
import record_io  # noqa: E402
from test_m5_filtered_role_review import MISSED, PID, make_case  # noqa: E402


@pytest.mark.parametrize("scope,linked", [
    ("one", [1]), ("one", [0, 1]), ("rest", []), ("rest", [0, 2]),
    ("rest", list(range(54))), ("all", [0]),
])
def test_only_the_control_can_precede_the_batch(scope, linked):
    with pytest.raises(ValueError):
        task.phase(scope, [i in linked for i in range(55)], True)


@pytest.mark.parametrize("argv", [
    ["one", "--apply"], ["one", "--plan", "unused"], ["one", "--first", "unused"],
    ["rest"], ["rest", "--first-sha256", "bad"], ["rest", "--first", "missing"],
])
def test_cli_rejects_unpaired_inputs_before_opening_sources(monkeypatch, argv):
    monkeypatch.setattr(task, "execute", lambda *_: pytest.fail("unexpected execution"))
    with pytest.raises(ValueError, match="unexpected or missing"):
        task.main([*argv, "--work-root", ".", "--main", "."])


@pytest.fixture
def example(tmp_path, monkeypatch):
    """Keep the real writer, filesystem, Git byte comparisons and receipt validation."""
    root = tmp_path.resolve()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(task, "ROOT", root)
    monkeypatch.setattr(task.install, "ROOT", root)
    monkeypatch.setattr(task, "COUNT", 3)
    git = task.install.git
    git("init", "--quiet")
    rows, files = [], []
    for number in range(3):
        trait = f"CDD:cd9900000{number}"
        case = make_case(MISSED, trait=trait)
        refs = case["sources"][0]
        pins = {k: refs[PID][k] for k in task.q.PIN_FIELDS}
        doc = json.loads(case["record_bytes"])
        original, = doc["canonical_examples"]
        doc["canonical_examples"] = [{"protein_id": PID, **original}, {"protein_id": "UniProtKB:OTHER"}]
        raw = yaml.safe_dump(doc, sort_keys=False).encode()
        name = case["visit"].record_path
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        files.append(path)
        git("add", "--", name)
        projected = task.install.writer.render_link(raw, trait, PID, pins).encode()
        rows.append(dict(record_path=name, record_sha256=task.digest(raw), added_fields=pins,
                         projected_sha256=task.digest(projected), trait_id=trait, protein_id=PID,
                         blob=task.install.revision(":" + name), example_number=1, unchanged_siblings=1,
                         prior={"examples": 2}))
    monkeypatch.setattr(task, "BASE", git("write-tree").decode().strip())
    monkeypatch.setattr(task, "workspace", lambda *_: "a" * 64)
    monkeypatch.setattr(task, "inputs", lambda *_: (b"archive", b"control", {"rows": rows}))
    monkeypatch.setattr(task, "replay", lambda *_: refs)
    # The synthetic records omit schema-required descriptions and real accessions.
    monkeypatch.setattr(task.q, "schema_ok", lambda *_: True)
    monkeypatch.setattr(task.preview.d, "check_record", lambda *_: None)
    monkeypatch.setattr(record_io, "validate_record_candidate", lambda *_: None)

    def invoke(scope, expected=None, first=None):
        args = SimpleNamespace(scope=scope, apply=expected is not None, work_root=root, main=root)
        return task.execute(args, expected, first)

    return invoke, files, rows


def test_real_writer_exactly_once_then_rest(example):
    invoke, files, rows = example
    originals = [p.read_bytes() for p in files]
    plan = invoke("one")
    assert [p.read_bytes() for p in files] == originals
    first = invoke("one", plan)
    assert json.loads(first)["writes"] == 1
    assert [p.read_bytes() for p in files[1:]] == originals[1:]
    control = task.install.metadata(rows[:1])
    assert json.loads(invoke("one", plan))["writes"] == 0
    rest = invoke("rest", first=first)
    assert json.loads(rest)["rows"] == rows[1:]
    result = json.loads(invoke("rest", rest, first))
    assert result["writes"] == 2 and result["readback"] == {
        "reversals": 3, "strict_gains": 3, "examples": 6, "unchanged_siblings": 3,
        "coordinate_changes": 0, "qualification_changes": 0,
    }
    assert task.install.metadata(rows[:1]) == control
    installed = task.install.metadata(rows)
    assert json.loads(invoke("rest", rest, first))["writes"] == 0
    assert task.install.metadata(rows) == installed
    for path, row in zip(files, rows, strict=True):
        assert task.digest(path.read_bytes()) == row["projected_sha256"]


@pytest.mark.parametrize("drift", ["first", "repeat", "order", "control", "last", "pin", "postimage", "source"])
def test_reject_drift_before_any_remaining_write(example, monkeypatch, drift):
    invoke, files, rows = example
    plan = invoke("one")
    first = invoke("one", plan)
    rest = invoke("rest", first=first)
    if drift == "first":
        first += b"\n"
    elif drift == "repeat":
        first = invoke("one", plan)
    elif drift == "order":
        rest = task.serialized({**json.loads(rest), "rows": rows[:0:-1]})
    elif drift in ("control", "last"):
        path = files[0 if drift == "control" else -1]
        path.write_bytes(path.read_bytes() + b"\n")
    elif drift == "pin":
        rows[-1]["added_fields"]["sequence_version"] = True
    elif drift == "postimage":
        rows[-1]["projected_sha256"] = "0" * 64
    else:
        monkeypatch.setattr(task, "replay", lambda *_: task.check(False, "source drift"))
    before = task.install.metadata(rows)
    monkeypatch.setattr(task.install.writer, "apply_eligible", lambda *_: pytest.fail("unexpected write"))
    with pytest.raises(ValueError):
        invoke("rest", rest, first)
    assert task.install.metadata(rows) == before


def test_allow_only_the_regular_persistent_registry_lock(tmp_path):
    root = tmp_path.resolve()
    name = "data/grounding/.grounding-registries.lock"
    path = root / name
    path.parent.mkdir(parents=True)
    path.touch()
    task.check_untracked(root, [task.HELPER])
    task.check_untracked(root, [name, task.HELPER])
    with pytest.raises(ValueError, match="unexpected inputs"):
        task.check_untracked(root, [name, name + ".extra", task.HELPER])
    with pytest.raises(ValueError, match="unexpected inputs"):
        task.check_untracked(root, [name])
    other = root / "other"
    path.rename(other)
    path.symlink_to(other)
    with pytest.raises(ValueError, match="lock path"):
        task.check_untracked(root, [name, task.HELPER])
