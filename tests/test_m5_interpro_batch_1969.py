"""M5 PTM after #1969, 2026-12-29. Synthetic tests for singleton and exhausted batch gates."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_interpro_batch_1969 as task  # noqa: E402
from test_m5_interpro_batch_1966 import hold, indexes, preview, records, roster  # noqa: E402


@pytest.fixture
def sample(monkeypatch):
    items = roster()
    state = SimpleNamespace(items=items, exclusions=indexes(), inventory={r["trait_id"]: {} for r in items},
                            paths={"dat": "dat", "fasta": "fasta"}, indexes=())
    seen, lookups, reasons, restricted = [], [], {}, set()

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected classifier or writer")

    def read(path, ids):
        lookups.append((path, set(ids)))
        return {}

    def lookup(base):
        assert base == task.prefix.BASE != task.pilot.BASE

        def get(trait):
            path, oid, raw, doc = records(trait)
            if trait in restricted:
                doc["synonyms"] = ["plant hosts"]
            return path, oid, raw, doc

        return get

    def inspect(row, *_):
        rank = row["rank"]
        seen.append(rank)
        return (hold(row, reasons[rank]) if rank in reasons else dict(preview(row), unchanged_siblings=2))

    pilot = task.pilot
    for module, key in ((pilot.d, "role"), (pilot.old, "context"), (pilot.tail.p, "source_reason"),
                        (pilot.tail, "assess"), (pilot.io.writer, "apply_eligible")):
        monkeypatch.setattr(module, key, forbidden)
    monkeypatch.setattr(task, "COUNT", len(items))
    monkeypatch.setattr(pilot.a, "_records", lookup)
    monkeypatch.setattr(pilot.q, "dat_index", read)
    monkeypatch.setattr(pilot.q, "fasta_index", read)
    monkeypatch.setattr(pilot, "inspect_one", inspect)
    original = task.prefix.control(state, task.PLAN)
    monkeypatch.setattr(task, "CONTROL", task.digest(original))
    first, = json.loads(original)["rows"]
    seen.clear()
    lookups.clear()
    return state, first, original, seen, lookups, reasons, restricted


def test_exact_original_singleton_then_replay_and_carrier_conflict(sample):
    state, first, expected, seen, lookups, reasons, restricted = sample
    assert task.run(state, first, 1, "pin") == expected
    assert seen == [1] and all(ids == {first["protein_id"]} for _, ids in lookups)
    seen.clear()
    lookups.clear()
    for n in (4, 5):
        restricted.add(state.items[n - 1]["trait_id"])
    reasons.update({4: "record_scope", 3: "profile_membership"})
    raw = task.run(state, first, task.COUNT, "pin")
    assert seen == [1, 3, 4, 6]
    assert all(state.items[1]["protein_id"] not in ids for _, ids in lookups)
    assert raw == task.run(state, first, task.COUNT, "pin")
    result = json.loads(raw)
    assert result["rows"][0] == first and result["record_scope_ranks"] == [4, 5]
    assert [r["rank"] for r in result["rows"]] == list(range(1, 7))
    assert result["rows"][1]["subject_hold_rank"] == result["rows"][4]["subject_hold_rank"] == 4
    report = json.loads(task.summary(raw))
    assert report["projected"] == 2 and report["held"] == 4 and report["subject_carriers"] == 1
    assert report["direct_record_triggers"] == 2 and report["held_reasons"]["record_scope"] == 1


def test_forward_and_reverse_subject_hold_no_evidence(sample):
    state, first, _, seen, _, reasons, _ = sample
    reasons[4] = "source_scope"
    rows = json.loads(task.run(state, first, task.COUNT, "pin"))["rows"]
    assert seen == [1, 2, 3, 4, 6]
    assert [r["rank"] for r in rows if r["disposition"] == "held"] == [2, 4, 5]
    assert all("projected_sha256" not in rows[i] for i in (1, 3, 4))


def test_no_partial_changed_or_reordered_batch(sample):
    state, first, _, seen, lookups, _, _ = sample
    with pytest.raises(ValueError, match="invalid scope"):
        task.run(state, first, 2, "pin")
    state.items.reverse()
    with pytest.raises(ValueError, match="reordered"):
        task.run(state, first, task.COUNT, "pin")
    assert not lookups and not seen
    state.items.reverse()
    with pytest.raises(ValueError, match="control replay"):
        task.run(state, dict(first, rank=3), task.COUNT, "pin")
    assert seen == [1]


def test_gate_requires_actual_saved_control_and_repeat_pin(sample, tmp_path):
    _, _, expected, *_ = sample
    root = tmp_path.resolve()
    plan = b"mock"
    args = SimpleNamespace(stage="full", batch_plan_sha256=task.digest(plan), control_sha256=task.CONTROL)
    (root / "plan.json").write_bytes(plan)
    with pytest.raises(ValueError, match="missing"):
        task.gate(args, root, plan)
    (root / "control.json").write_bytes(expected + b" ")
    with pytest.raises(ValueError, match="pin drift"):
        task.gate(args, root, plan)
    (root / "control.json").write_bytes(expected)
    task.gate(args, root, plan)
    args.stage, args.full_sha256 = "repeat", task.digest(b"old")
    (root / "full.json").write_bytes(b"new")
    with pytest.raises(ValueError, match="pin drift"):
        task.gate(args, root, plan)
