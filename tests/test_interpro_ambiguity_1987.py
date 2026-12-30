"""PTM after #1987, 2026-12-30. Synthetic private vocabulary replay boundaries."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import interpro_ambiguity_1987 as task  # noqa: E402


def forbidden(*args, **kwargs):
    pytest.fail("unexpected matcher, role evaluation, projection or write")


@pytest.fixture(autouse=True)
def block(monkeypatch):
    p = task.pilot
    for mod, name in ((p, "priority"), (p, "inspect_one"), (p.old, "context"), (p.d, "role"),
                      (p.d, "evidence"), (task.prior.legacy.frozen, "evaluate"), (task.q, "project"),
                      (task.io.writer, "apply_eligible")):
        monkeypatch.setattr(mod, name, forbidden)


def packet(rank=2):
    refs = [dict(rank=rank, protein_id=k, label_sha256="same", later_links=[], later_hold=False,
                 prior=task.DEFER if k == "example" else "wording_variant") for k in ("example", "other")]
    return dict(plan_sha256="plan", references=refs, subjects={"example": dict(label="Invented")})


def author(p, **changes):
    d = dict(kind=task.DEFER, category="partial head", family=None, basis="Incomplete designation",
             counterexample="A mock partner is a separate subject", recommendation="Retain the hold")
    return task.serialized(dict(packet_sha256=task.digest(task.serialized(p)),
                                decisions={"example": dict(d, **changes)}))


def test_closed_mixed_and_shared_label():
    p = packet()
    out = task.receipt(p, author(p))
    obj = json.loads(out)
    assert obj["counts"] == dict(traits=1, references=2, proteins=2, labels=1)
    assert obj["observations"][0]["proteins"] == 1 and obj["links_added"] == 0
    assert not obj["human_decision"] and set(obj["decisions"]) == {"example"}
    assert task.receipt(json.loads(task.serialized(p)), author(p)) == out


@pytest.mark.parametrize("field,value", [("family", 3), ("kind", "approved"), ("basis", ""),
                                         ("counterexample", ""), ("recommendation", ""), ("role", "x")])
def test_no_inference_or_incomplete_decision(field, value):
    p = packet()
    with pytest.raises(ValueError):
        task.receipt(p, author(p, **{field: value}))


def test_written_equivalence_never_changes_routing():
    p = packet()
    raw = author(p, kind="same_meaning", family=4)
    assert json.loads(task.receipt(p, raw))["routing_changes"] == 0
    with pytest.raises(ValueError):
        task.receipt(p, author(p, kind="same_meaning"))
    with pytest.raises(ValueError):
        task.receipt(p, author(p, kind="same_meaning", family=True))


def test_release_is_exact_and_bound_to_this_run():
    plan, control = "a" * 64, "b" * 64
    note = f"PASS interpro {plan} {control}\n".encode()
    task.release(note, plan, control)
    for wrong in (b"", b"NOT " + note, note + b"HOLD\n", note * 2, note.replace(b"interpro", b"pfam"),
                  note.replace(plan.encode(), control.encode()), note.replace(control.encode(), plan.encode())):
        with pytest.raises(ValueError):
            task.release(wrong, plan, control)


def test_preserve_control_and_repeated_subject():
    a, b = packet(), packet(1)
    joined = task.extend(a, b)
    assert [r["rank"] for r in joined["references"]] == [1, 1, 2, 2]
    first = json.loads(task.receipt(a, author(a)))["decisions"]
    empty = task.serialized(dict(packet_sha256=task.digest(task.serialized(joined)), decisions={}))
    result = json.loads(task.receipt(joined, empty, first))
    assert result["decisions"] == first
    assert result["observations"][0]["references"] == 2 and result["observations"][0]["proteins"] == 1
    with pytest.raises(ValueError):
        task.receipt(joined, author(joined), first)
    with pytest.raises(ValueError):
        task.extend(a, a)
    b["subjects"]["example"] = dict(hold="prior")
    with pytest.raises(ValueError):
        task.extend(a, b)


@pytest.mark.parametrize("change", ["duplicate", "omit", "held", "packet", "closed"])
def test_exact_coverage(change):
    p = packet()
    note = json.loads(author(p))
    if change == "duplicate":
        note["decisions"]["new"] = note["decisions"]["example"]
    elif change == "omit":
        note["decisions"].clear()
    elif change == "held":
        p["subjects"]["example"] = dict(hold="prior")
        note["packet_sha256"] = task.digest(task.serialized(p))
    elif change == "packet":
        p["references"][0]["rank"] += 1
    else:
        note["decisions"]["other"] = note["decisions"].pop("example")
    with pytest.raises(ValueError):
        task.receipt(p, task.serialized(note))


def test_context_limits(monkeypatch):
    raw = (b"ID   MOCK Reviewed; 1 AA.\nDE   RecName: Full=Example;\nDE   AltName: Full=Other;\n"
           b"OX   NCBI_TaxID=42;\nCC   -!- FUNCTION: Example only.\nCC       Continued.\n"
           b"CC   -!- FUNCTION: Another paragraph.\nSQ   outside\n")
    result = task.context(raw, "Example", "mock:42")
    assert [(f["start"], f["end"]) for f in result["fields"]] == [(2, 3), (5, 6), (7, 7)]
    assert "outside" not in str(result)
    assert task.context(raw.split(b"CC")[0], "Example", "mock:42") == dict(hold="missing_function_context")
    with pytest.raises(ValueError):
        task.context(raw, "Other", "mock:42")
    monkeypatch.setattr(task.pilot.tail, "source_blocked", lambda *a: True)
    assert task.context(raw, "Example", "mock:42") == dict(hold="source_scope")


def test_one_original_set_and_held_subject(monkeypatch):
    choices, regs, matches, examples = [], [], [], []
    for n, taxon in enumerate(task.pilot.d.TAXA, 1):
        pid = f"example-{n}"
        examples.append(dict(protein_id=pid))
        choices.append(dict(protein_id=pid, taxon=taxon, example=n, registry_line=n, label="Invented",
                            current_misses=list(range(1, 8))))
        regs.append(task.serialized(dict(protein_id=pid, taxon_id=taxon, reviewed=True,
                                         uniprot_release=task.q.RELEASE, protein_label="Invented")))
        matches.append(dict(protein_id=pid, number=n, stored=True, profile=True))
    row = dict(inventory_blob="blob", slot=dict(taxa=2, support=2), category="test", choices=choices)
    note = dict(trait_id="mock", judgments=[dict(reason=task.DEFER), dict(reason="wording_variant")])
    gap = dict(blob="blob", path="mock", source="InterPro", matches=matches)
    s = SimpleNamespace(rows=[row], notes=[note], gaps={"mock": gap}, registry=regs, plan=b"test",
                        links={"example-2": ["later"]}, holds={"example-1"})
    doc = dict(identifier="mock", label="Invented", trait_axis="SEQUENCE", canonical_examples=examples)
    monkeypatch.setattr(task.io, "revision", lambda spec: "blob")
    monkeypatch.setattr(task.io, "blob", lambda *a: task.serialized(doc))
    monkeypatch.setattr(task.q, "dat_index", forbidden)
    result = task.visit(s, [1])
    assert result["subjects"] == {"example-1": dict(hold="prior_or_scope_hold")}
    assert result["references"][1]["later_links"] == ["later"]
    s.links["example-2"].append("mock")
    with pytest.raises(ValueError):
        task.visit(s, [1])
    s.links.clear()
    examples.reverse()
    with pytest.raises(ValueError):
        task.visit(s, [1])
