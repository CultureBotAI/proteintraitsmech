"""PTM #1937, 2026-12-27. Exercise the bounded identity follow-up with invented rows only."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_yeast_identity_followup as task  # noqa: E402


def cohort():
    rows, selected = [], []
    for pos in range(1, 23):
        key = dict(trait_id=f"Fixture:{pos}", protein_id=f"Synthetic:{pos % 16}")
        packet, result = dict(key, position=pos), dict(key, decision="example")
        selected.append((packet, result))
        rows.append(dict(packet, record_path=f"data/traits/sequence/test/{pos}.yaml",
                         packet_sha256=task.digest(task.serialized(packet)),
                         role_review_sha256=task.digest(task.serialized(result)),
                         identity=dict(version=1), record_sha256=f"before-{pos}",
                         projected_sha256=f"after-{pos}", added_fields={"version": 1}))
    return rows, deepcopy(rows[4]), selected, task.pair(rows[4])


@pytest.mark.parametrize("drift", ["none", "order", "key", "packet", "decision", "control", "size", "position"])
def test_exclude_only_the_merged_control(drift):
    rows, control, selected, root = cohort()
    if drift == "order":
        rows.reverse()
    elif drift == "key":
        rows[0]["protein_id"] = "Synthetic:other"
    elif drift == "packet":
        selected[-1][0]["other"] = 1
    elif drift == "decision":
        selected[0][1]["decision"] = "different"
    elif drift == "control":
        control["projected_sha256"] = "changed"
    elif drift == "size":
        rows.pop()
    elif drift == "position":
        rows[0]["position"] = True
    if drift != "none":
        with pytest.raises(ValueError):
            task.followup(rows, control, selected, root)
        return
    targets = task.followup(rows, control, selected, root)
    assert [r for r, _, _ in targets] == rows[:4] + rows[5:]
    assert any(r["protein_id"] == control["protein_id"] for r, _, _ in targets)


@pytest.mark.parametrize("scope,linked", [
    ("one", [1]), ("rest", []), ("rest", [1]), ("rest", [0, 2]),
    ("one", [0, 1]), ("rest", list(range(20))), ("batch", [0]),
])
def test_unexpected_phase(scope, linked):
    with pytest.raises(ValueError):
        task.phase(scope, [i in linked for i in range(21)], True)


@pytest.mark.parametrize("argv", [
    ["one", "--apply"], ["one", "--plan", "wrong"], ["one", "--first-sha256", "wrong"],
    ["rest"], ["rest", "--first", "wrong"], ["rest", "--first-sha256", "wrong"],
])
def test_required_files_before_source_access(monkeypatch, argv):
    monkeypatch.setattr(task, "execute", lambda *_: pytest.fail("unexpected execution"))
    with pytest.raises(ValueError, match="unexpected or missing"):
        task.main([*argv, "--work-root", ".", "--main", "."])


@pytest.fixture
def run(monkeypatch):
    rows, control, selected, root = cohort()
    targets = task.followup(rows, control, selected, root)
    live, calls = {control["record_path"]}, []
    args = SimpleNamespace(work_root=Path("."), main=Path("."))
    data = {r["record_path"]: r for r in rows}

    def current(args, rows, images):
        flags = [r["record_path"] in live for r in rows]
        return task.phase(args.scope, flags, args.apply), sorted(live)

    def apply(requests, directory):
        called = []
        for r in requests:
            path = r["record_path"]
            assert path != control["record_path"]
            assert (path in live) == (r["status"] == "already_linked")
            if path not in live:
                live.add(path)
                called.append(dict(trait_id=r["trait_id"], protein_id=r["protein_id"],
                                   record_sha256=data[path]["projected_sha256"]))
        calls.append(called)
        return dict(count=len(called), rows=called)

    def compare(rows, images, refs):
        assert all(r["record_path"] in live for r in rows)
        return {"strict_gains": len(rows)}

    monkeypatch.setattr(task, "workspace", lambda *_: None)
    monkeypatch.setattr(task, "inputs", lambda *_: (control, targets, []))
    monkeypatch.setattr(task, "current", current)
    monkeypatch.setattr(task.one, "images", lambda *_: (b"old", b"new"))
    monkeypatch.setattr(task.install, "read", lambda *_: b"new")
    monkeypatch.setattr(task.install, "blob", lambda *_: b"new")
    monkeypatch.setattr(task.install, "metadata", lambda *_: {k: k in live for k in data})
    monkeypatch.setattr(task.install, "load_sources", lambda *_: (({},), {}))
    monkeypatch.setattr(task.pre.adapter, "_shared_pins", lambda *_: None)
    monkeypatch.setattr(task.pre.q, "identity", lambda *_: ({"version": 1},))
    monkeypatch.setattr(task.pre, "project", lambda p, *_: rows[p["position"] - 1])
    monkeypatch.setattr(task.one.writer, "apply_eligible", apply)
    monkeypatch.setattr(task, "compare", compare)

    def invoke(scope, plan=None, first=None):
        args.scope, args.apply = scope, plan is not None
        return task.execute(args, plan, first)

    return invoke, calls, rows


def test_full_sequence_and_replays(run):
    invoke, calls, rows = run
    canary = invoke("one")
    assert not calls
    first = invoke("one", canary)
    assert json.loads(invoke("one", canary))["writes"] == 0
    rest = invoke("rest", first=first)
    assert json.loads(rest)["rows"] == rows[1:4] + rows[5:]
    receipt = json.loads(invoke("rest", rest, first))
    assert receipt["writes"] == 20 and receipt["readback"] == {"strict_gains": 21}
    assert json.loads(invoke("rest", rest, first))["writes"] == 0
    assert list(map(len, calls)) == [1, 0, 20, 0]
    assert [task.pair(x) for call in calls for x in call] == list(map(task.pair, rows[:4] + rows[5:]))


@pytest.mark.parametrize("drift", ["plan", "receipt", "repeat", "source", "control", "last"])
def test_fail_before_remaining_writes(run, monkeypatch, drift):
    invoke, calls, _ = run
    first = invoke("one", invoke("one"))
    rest = invoke("rest", first=first)
    if drift == "plan":
        rest += b" "
    elif drift == "receipt":
        first += b" "
    elif drift == "repeat":
        first = task.serialized({**json.loads(first), "writes": 0})
    elif drift == "source":
        monkeypatch.setattr(task.pre.q, "identity", lambda *_: ({"version": True},))
    elif drift == "control":
        monkeypatch.setattr(task.install, "blob", lambda *_: b"old")
    else:
        original = task.pre.project
        monkeypatch.setattr(task.pre, "project", lambda p, *args: {} if p["position"] == 22 else original(p, *args))
    with pytest.raises(ValueError, match="plan differs|receipt differs|identity drift|control drift|projection differs"):
        invoke("rest", rest, first)
    assert list(map(len, calls)) == [1]
