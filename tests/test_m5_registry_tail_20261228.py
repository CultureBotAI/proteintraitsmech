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


@pytest.mark.parametrize(("text", "blocked"), [
    ("antibacterial", True), ("anti-bacterial", True), ("plant hosts", True),
    ("host", True), ("histone cross-talk", False), ("backbone cross-linking", False),
    ("and rug", False), ("ghost", False),
])
def test_screen_preserves_words_and_checks_individual_synonyms(text, blocked):
    old = SimpleNamespace(blocked=lambda _: False)
    assert task.record_blocked(old, "path", {"label": "sample", "synonyms": ["a", text]}) is blocked
    assert task.source_blocked(old, b"KW   " + text.encode(), "sample", "label") is blocked


def test_wrapped_annotation_and_separate_fields():
    old = SimpleNamespace(blocked=lambda _: False)
    assert task.source_blocked(old, b"CC   -!- FUNCTION: anti-\nCC       bacterial", "", "")
    assert not task.source_blocked(old, b"CC   one\nDE   cross-link", "", "")
    assert not task.record_blocked(old, "path", {"label": "one", "synonyms": ["cross-link", "two"]})


@pytest.mark.parametrize("namespace", ["CATH", "SUPERFAMILY", "Pfam"])
def test_never_expand_the_frozen_dat_namespaces(namespace):
    with pytest.raises(ValueError, match="outside frozen shortlist"):
        task.dat_member(namespace + ":test", b"\nDR   Gene3D; test;\nDR   SUPFAM; test;\n")
    for db in ("CDD", "InterPro"):
        line = f"\nDR   {db}; test; description".encode()
        assert task.dat_member(db + ":test", line)
        assert not task.dat_member(db + ":test", line + line)


@pytest.mark.parametrize("reason", [
    "closed", "retained_subject_hold", "retained_role_hold", "excluded_source",
    "missing_or_ambiguous_DAT_membership", "insufficient_positive_context",
])
def test_visit_real_exclusion_order(monkeypatch, reason):
    trait, pid = "InterPro:IPR000001", "p"
    path, oid, choices = "record", "blob", [(0, pid, 0)]
    doc = {"label": "sample", "canonical_examples": [{"protein_id": pid}]}
    entry = b"DE   label\nDR   InterPro; IPR000001;"
    if reason == "missing_or_ambiguous_DAT_membership":
        entry += b"\nDR   InterPro; IPR000001;"
    if reason in ("excluded_source", "retained_subject_hold", "retained_role_hold"):
        entry += b"\nKW   plant hosts"
    old = SimpleNamespace(RULES=[("group", "")], blocked=lambda _: False, context=lambda _: (None, ""))
    match = dict(protein_id=pid, number=1, stored=True, profile=True)
    gap = dict(path=path, blob=oid, matches=[match])
    sources = ({pid: {"protein_label": "test"}}, {}, {pid: [{"name": "name"}]}, {pid: entry}, {})
    state = SimpleNamespace(window=[None] * (task.FIRST - 1) + [(trait, choices)],
                            closed={trait} if reason == "closed" else set(), bound=set(), sources=sources,
                            subjects={pid} if reason == "retained_subject_hold" else set(),
                            holds={pid} if reason.startswith("retained") else set(),
                            sealed=SimpleNamespace(old=old, index={trait: gap}))
    info = dict(taxon_id=task.d.TAXA[0], reviewed=True, residues_equal=True, uniprot_release=task.q.RELEASE)
    monkeypatch.setattr(task.d, "coverage", lambda *_: dict(strict=0, linked=0, qualified=0))
    monkeypatch.setattr(task.q, "identity", lambda *_: (info, None, None, [trait]))
    monkeypatch.setattr(task.p.pre.review, "_snapshot",
                        lambda *_: dict(classification_rank=1, example_number=1, issues=[]))
    monkeypatch.setattr(task, "assess", lambda *_: {"context": "hold"})
    monkeypatch.setattr(task.d, "evidence", lambda *_: pytest.fail("projected an excluded record"))

    def run():
        return task.visit(state, lambda _: (path, oid, b"sample", doc),
                          task.FIRST, trait, choices, {}, {}, False)

    if reason == "closed":
        with pytest.raises(ValueError, match="outside tail"):
            run()
    else:
        assert run()[1] == reason
