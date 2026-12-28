"""PTM #1954 follow-up, 2026-12-28. Synthetic checks for the read-only shortlist replay."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import m5_registry_tail_20261228 as task  # noqa: E402


@pytest.fixture
def sample(monkeypatch):
    monkeypatch.setattr(task, "LAST", 106)
    monkeypatch.setattr(task.a, "_records", lambda _: None)
    calls = []

    def visit(state, records, position, trait, choices, saved, used, ask):
        calls.append((position, ask))
        item = dict(position=position, trait_id=trait, record_path=f"data/traits/sequence/{position}.yaml")
        if position == 104:
            return item, "no_match"
        return dict(item, protein_id="carrier", taxon_id="taxon", shortlist_category="group",
                    unchanged_siblings=2), ""

    monkeypatch.setattr(task, "visit", visit)
    state = SimpleNamespace(plan={}, sealed=SimpleNamespace(batch={"rows": []}),
                            historical=set(), closed=set(), tail=[(f"T:{i}", []) for i in range(3)])
    return state, calls


def test_one_gain_then_identical_replay(sample):
    state, calls = sample
    control = task.run(state, "control", {}, True, None)
    assert calls == [(104, True), (105, True)]
    calls.clear()
    batch = task.run(state, "batch", {}, True, control)
    assert calls == [(104, False), (105, False), (106, True)]
    assert batch == task.run(state, "batch", {}, False, control)
    assert task.ledger(batch).startswith(task.ledger(control))
    obj = json.loads(batch)
    assert obj["control_sha256"] == task.digest(control)
    assert obj["traits_checked"] == 3 and obj["reasons"] == {"no_match": 1}
    assert obj["projected_gains"] == 2 and obj["proteins"] == 1
    assert obj["unchanged_siblings"] == 4
    assert obj["approvals"] == obj["writes"] == obj["promotions"] == 0


def test_changed_control_stops_before_second_gain(sample):
    state, calls = sample
    control = task.run(state, "control", {}, True, None)
    calls.clear()
    with pytest.raises(ValueError, match="live control mismatch"):
        task.run(state, "batch", {}, True, control.replace(b"no_match", b"other"))
    assert calls == [(104, False), (105, False)]


def test_previously_closed_skip_is_also_excluded(sample):
    state, _ = sample
    control = task.run(state, "control", {}, True, None)
    state.closed.add("T:0")
    with pytest.raises(ValueError, match="incomplete tail"):
        task.run(state, "batch", {}, False, control)


def test_context_note_cannot_promote_or_change_source(monkeypatch):
    old = SimpleNamespace(context=lambda raw: (([[1, 5]], ["label"]), None))
    state = SimpleNamespace(sources=[None, None, None, {"p": b"entry"}],
                            sealed=SimpleNamespace(old=old), limits={})
    monkeypatch.setattr("builtins.input", lambda _: "support limited to this carrier")
    note = task.assess(state, "p", "group", {}, {}, True)
    assert note["direct_role_approved"] is False
    assert task.assess(state, "p", "group", {"p": note}, {}, False) == note
    for changed in [dict(note, direct_role_approved=True), dict(note, entry_sha256="changed")]:
        with pytest.raises(ValueError, match="binding drift"):
            task.assess(state, "p", "group", {"p": changed}, {}, False)
    with pytest.raises(ValueError, match="unseen note"):
        task.assess(state, "p", "group", {}, {}, False)
