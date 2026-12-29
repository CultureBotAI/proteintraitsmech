"""PTM #1959 follow-up, 2026-12-28. Test scope, revalidation and writes with invented inputs."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_interpro_deferred_37 as task  # noqa: E402
from test_m5_registry_component_install import example  # noqa: E402,F401


@pytest.fixture
def preview(example, monkeypatch):  # noqa: F811
    _, paths, rows = example
    refs = task.tail.landed.replay()
    monkeypatch.setattr(task, "ROOT", task.io.ROOT)
    monkeypatch.setattr(task, "BASE", task.tail.landed.BASE)
    monkeypatch.setattr(task, "COUNT", len(rows))
    monkeypatch.setattr(task, "workspace", lambda: "a" * 64)
    monkeypatch.setattr(task, "prepare", lambda args: (refs, rows[:1] if args.scope == "one" else rows))

    def run(scope, plan=None, first=None):
        return task.execute(SimpleNamespace(scope=scope, apply=plan is not None), plan, first)

    return run, paths, rows


def test_real_writer_and_repeat(preview):
    run, files, rows = preview
    before = task.io.metadata(rows)
    plan = run("one")
    assert task.io.metadata(rows) == before
    first = run("one", plan)
    assert json.loads(first)["writes"] == 1
    assert json.loads(run("one", plan))["writes"] == 0
    rest = run("rest", first=first)
    assert json.loads(rest)["rows"] == rows[1:]
    result = json.loads(run("rest", rest, first))
    assert result["writes"] == 2
    assert result["readback"] == {"examples": 6, "strict_gains": 3, "unchanged_siblings": 3,
                                 "reversals": 3, "qualification_changes": 0, "coordinate_changes": 0}
    after = task.io.metadata(rows)
    assert json.loads(run("rest", rest, first))["writes"] == 0
    assert after == task.io.metadata(rows)
    assert [task.digest(p.read_bytes()) for p in files] == [r["projected_sha256"] for r in rows]


@pytest.mark.parametrize("fault", ["receipt", "plan", "control", "partial", "changed", "pin"])
def test_fail_closed_before_writing(preview, monkeypatch, fault):
    run, files, rows = preview
    plan = run("one")
    first = run("one", plan)
    rest = run("rest", first=first)
    if fault == "receipt":
        first = run("one", plan)
    elif fault == "plan":
        rest += b"\n"
    elif fault == "control":
        files[0].write_bytes(files[0].read_bytes() + b"\n")
    elif fault == "partial":
        files[1].write_bytes(task.previous.image(task.BASE, rows[1], task.tail.landed.replay())[1])
    elif fault == "changed":
        rows.reverse()
    else:
        rows[-1]["added_fields"]["sequence_version"] = True
    monkeypatch.setattr(task.io.writer, "apply_eligible", lambda *_: pytest.fail("unexpected write"))
    with pytest.raises(ValueError):
        run("rest", rest, first)


def test_carrier_hold_blocked_even_on_another_trait(monkeypatch):
    monkeypatch.setattr(task.previous, "COUNT", 0)
    monkeypatch.setattr(task, "COUNT", 1)
    monkeypatch.setattr(task.tail, "LAST", task.tail.FIRST + 1)
    row = dict(trait_id="InterPro:IPR000001", rank=1, position=task.tail.FIRST,
               record_path="data/traits/sequence/a.yaml", protein_id="UniProtKB:TEST")
    skip = dict(trait_id="InterPro:IPR000002", position=task.tail.LAST,
                record_path="data/traits/sequence/b.yaml", reason="excluded_record")
    batch = dict(rows=[row], skipped=[skip], base=task.tail.BASE, revalidate_after_installations=True,
                 writes=0, promotions=0, approvals=0, carrier_context_only={})
    earlier = dict(skipped=[], role_notes={})
    assert task.partition([], earlier, batch) == set()
    skip.update(reason="excluded_source", protein_id=row["protein_id"])
    with pytest.raises(ValueError, match="held carrier"):
        task.partition([], earlier, batch)
    skip["trait_id"] = row["trait_id"]
    with pytest.raises(ValueError, match="overlap"):
        task.partition([], earlier, batch)


@pytest.mark.parametrize("fault", ["gap", "held", "projection", "replacement"])
def test_replay_rejects_drift(monkeypatch, fault):
    trait = "InterPro:IPR000001"
    state = SimpleNamespace(sources=({},), sealed=SimpleNamespace(index={trait: {"n": 1}}),
                            window=[(trait, [])])
    row = dict(trait_id=trait, position=1, rank=1, protein_id="UniProtKB:TEST", projected_sha256="a" * 64)
    monkeypatch.setattr(task.inventory, "entry", lambda *_: ("match", {"n": 2 if fault == "gap" else 1}))
    live = dict(row)
    if fault == "projection":
        live["projected_sha256"] = "b" * 64
    if fault == "replacement":
        live["protein_id"] = "UniProtKB:OTHER"
    monkeypatch.setattr(task.tail, "visit", lambda *_: (live, "excluded_source" if fault == "held" else ""))
    with pytest.raises(ValueError, match="inventory drift|failed revalidation"):
        task.replay(state, {"carrier_context_only": {}}, [row], lambda _: ("file", "oid", b"", {}))
