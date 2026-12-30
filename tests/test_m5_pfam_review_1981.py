"""M5 PTM after #1981, 2026-12-29. Offline synthetic Pfam source and gate checks.

Run focused pytest with Python -B. No record writer, selectors or live sources.
"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/adhoc"), str(ROOT / "tests")]
import m5_pfam_review_1981 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402


def forbidden(*args, **kwargs):
    pytest.fail("unexpected selection, classification, projection or write")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    p = task.pilot
    for module, name in ((task.cdd.frozen, "remaining"), (task.cdd.frozen, "evaluate"), (p, "priority"),
                         (p.d, "role"), (p.old, "context"), (p.tail.p, "source_reason"), (p.tail, "assess"),
                         (task.q, "project"), (task.io.writer, "apply_eligible"), (task.io, "git")):
        monkeypatch.setattr(module, name, forbidden)


def fixture():
    queue = [dict(source="Pfam", name="earlier") for _ in range(20)]
    gaps, refs, locations = [], {}, {}
    for n in range(35):
        trait = f"Pfam:PF99{n:03d}"
        path = f"data/traits/sequence/domain/pfam/synthetic-pf99{n:03d}.yaml"
        row = dict(trait_id=trait, path=path, source="Pfam", blob=f"blob{n}")
        options, matches = [], []
        for k in ([0, 31] if n == 0 else [n if n <= 30 else 2 + (n - 31)]):
            pid, taxon = f"UniProtKB:Q9ZZ{k:02d}", task.pilot.d.TAXA[0]
            refs[pid] = dict(reviewed=True, taxon_id=taxon, uniprot_release=task.q.RELEASE)
            locations[pid] = k + 1, "e" * 64
            matches.append(dict(number=1, protein_id=pid, stored=True, profile=True))
            options.append([pid, 1, taxon])
        queue.append(dict(row, name="current", route="source_review", support=len(options), taxa=1, options=options))
        gaps.append(dict(row, matches=matches))
    return queue, gaps, refs, locations, SimpleNamespace(closed=set(), paths=set(), avoid=set(), blocked=set())


@pytest.mark.parametrize("fault", ["none", "missing", "extra", "dropped", "duplicate", "held", "excluded",
                                   "reserved", "bound", "slot", "stored", "shared", "taxon", "release"])
def test_order(fault):
    queue, gaps, refs, locations, limits = fixture()
    pid = queue[21]["options"][0][0]
    if fault == "none":
        groups, first, _ = task.ordered(queue, gaps, refs, locations, limits)
        assert first == groups[1] and first["priority_position"] == 22
        assert [g["trait_id"] for g in groups] == [r["trait_id"] for r in queue[20:]]
        assert [o["protein_id"] for o in groups[0]["options"]] == [o[0] for o in queue[20]["options"]]
        return
    if fault == "missing":
        queue.pop()
    elif fault == "extra":
        queue.append(queue[-1])
    elif fault == "dropped":
        queue[20]["options"].pop()
    elif fault == "duplicate":
        queue[20]["options"][1] = queue[20]["options"][0]
    elif fault == "held":
        limits.blocked.add(pid)
    elif fault == "excluded":
        limits.closed.add(queue[21]["trait_id"])
    elif fault == "reserved":
        limits.avoid.add(pid)
    elif fault == "bound":
        limits.paths.add(queue[21]["path"])
    elif fault == "slot":
        queue[21]["options"][0][1] = 2
    elif fault == "stored":
        gaps[1]["matches"][0]["stored"] = False
    elif fault == "shared":
        queue[-1]["options"][0][0] = gaps[-1]["matches"][0]["protein_id"] = pid
    elif fault == "taxon":
        refs[pid]["taxon_id"] = "invalid"
    elif fault == "release":
        refs[pid]["uniprot_release"] = "1900_01"
    with pytest.raises(ValueError):
        task.ordered(queue, gaps, refs, locations, limits)


@pytest.mark.parametrize("value,ok", [
    ("Pfam; PF99001; Example_2; 11.", True), ("Pfam; PF99001; Example; 1.", True),
    ("Pfam; PF99001.2; Example; 1.", False), ("Pfam; PF990010; Example; 1.", False),
    ("Other; PF99001; Example; 1.", False), ("Pfam; PF99001; Example; 0.", False),
    ("Pfam; PF99001; Example.", False), ("Pfam; PF99001; Example; 1", False)])
def test_pfam_dr(value, ok):
    line = ("DR   " + value + "\n").encode()
    assert bool(task.membership("Pfam:PF99001", line)) is ok
    assert task.membership("Pfam:PF99001", line * 2) is None


@pytest.mark.parametrize("fault,reason", [
    ("ok", None), ("fragment", "excluded_source"), ("missing", "missing_function_context"),
    ("empty_second", "missing_function_context"), ("sibling", "record_scope"), ("context", "source_scope"),
    ("version", "drift"), ("residues", "drift"), ("wrong_blob", "drift"), ("wrong_slot", "drift"),
    ("wrong_dr", "missing_or_ambiguous_pfam_dr"), ("profile", "profile_membership"),
    ("dated", "unverified_date"), ("cap", "outside_stored_cap")])
def test_end_to_end(monkeypatch, fault, reason):
    p, q = task.pilot, task.q
    trait, pid = "Pfam:PF99001", "UniProtKB:Q9ZZZ1"
    comments = [] if fault == "missing" else ["Private synthetic text."]
    if fault == "empty_second":
        comments.append(" .")
    dr = "DR   Pfam; PF99001; Dummy; 2."
    case = make_case(*comments, trait=trait, pid=pid, dr=[dr.replace("2.", "0.") if fault == "wrong_dr" else dr],
                     flags="Fragment" if fault == "fragment" else "", preceding=12 if fault == "cap" else 0)
    refs, locations, profiles, dat, fasta = case["sources"]
    doc = json.loads(case["record_bytes"])
    doc.update(definition="Synthetic example.", definition_source="Pfam", trait_category="SEQ_DOMAIN",
               term_kind="CLASS", mapping_status="SEEDED")
    doc["canonical_examples"].append(dict(protein_id="UniProtKB:Q8ZZZ9", protein_label="Sibling"))
    if fault == "sibling":
        doc["canonical_examples"][1]["protein_label"] = "plant hosts"
    if fault == "context":
        dat[pid] = dat[pid].replace(b"SQ   ", b"KW   host\nSQ   ")
    if fault == "dated":
        doc["canonical_examples"][0]["fetched_at"] = "1999-01-02"
    if fault == "version":
        fasta[pid][0] = fasta[pid][0].replace(b"SV=1", b"SV=2")
    if fault == "residues":
        fasta[pid][1] = b"ZZZZZZ\n"
    if fault == "profile":
        profiles[pid][0]["axes"][trait] = "OTHER"
    raw = yaml.safe_dump(doc).encode()
    path = case["visit"].record_path
    oid = task.digest(raw)[:40]
    option = dict(alternative=1, protein_id=pid, taxon_id=refs[pid]["taxon_id"], example_number=1,
                  registry_line=locations[pid][0], registry_row_sha256=locations[pid][1])
    group = dict(rank=2, priority_position=22, trait_id=trait, record_path=path, blob=oid, options=[option])
    gap = p.refresh.index.entry(doc, path, oid, refs)[1]
    if fault == "wrong_slot":
        gap["matches"][0]["number"] = 2
    state = SimpleNamespace(refs=refs, locations=locations, gaps={trait: gap}, groups=[{}, group],
                            first=group, plan=b"test")
    monkeypatch.setattr(task.io, "revision", lambda spec: "bad" if fault == "wrong_blob" else oid)
    monkeypatch.setattr(task.io, "blob", lambda base, name: raw)
    monkeypatch.setattr(q, "indexed_lines", lambda *args: profiles)
    monkeypatch.setattr(q, "dat_index", lambda *args: dat)
    monkeypatch.setattr(q, "fasta_index", lambda *args: fasta)
    args = SimpleNamespace(stage="control", profiles=None, dat=None, fasta=None)
    if reason == "drift":
        with pytest.raises(ValueError):
            task.run(args, state, None)
        return
    control = task.run(args, state, None)
    args.stage = "repeat"
    assert task.run(args, state, control) == control
    row = json.loads(control)["rows"][0]
    evidence = row["options"][0]
    assert b"Private synthetic text" not in control and b"XXXXXX" not in control
    assert "added_fields" not in evidence and "projected_sha256" not in evidence
    if reason:
        assert row["disposition"] == "held" and reason in evidence["reasons"]
    else:
        assert row["disposition"] == "source_verified" and evidence["snapshot"]["issues"] == []
        assert [s["field"] for s in evidence["source_spans"]] == ["DE", "CC FUNCTION"]


def test_ambiguity_and_full_gate(monkeypatch):
    groups, first, _ = task.ordered(*fixture())
    state = SimpleNamespace(groups=groups, first=first, plan=b"synthetic")
    calls = []

    def visit(args, state, part):
        calls.append([r["rank"] for r in part])
        return [dict(r, disposition="ambiguous" if len(r["options"]) > 1 else "held") for r in part]

    monkeypatch.setattr(task, "visit", visit)
    args = SimpleNamespace(stage="control", release_full=False)
    one = task.run(args, state, None)
    args.stage = "full"
    with pytest.raises(ValueError):
        task.run(args, state, one)
    args.release_full = True
    with pytest.raises(ValueError):
        task.run(args, state, one + b" ")
    assert calls == [[2], [2], [2]]
    rows = json.loads(task.run(args, state, one))["rows"]
    assert rows[0]["disposition"] == "ambiguous" and rows[0]["options"] == groups[0]["options"]
    assert [r["rank"] for r in rows] == list(range(1, 36))
    assert calls[-2:] == [[2], [1, *range(3, 36)]]


def test_both_held_alternatives_retained(monkeypatch):
    groups, _, _ = task.ordered(*fixture())
    group = deepcopy(groups[0])
    monkeypatch.setattr(task.io, "revision", lambda spec: group["blob"])
    monkeypatch.setattr(task.io, "blob", lambda *_: task.serialized({"identifier": group["trait_id"],
                                                                   "label": "Synthetic", "trait_axis": "SEQUENCE"}))
    monkeypatch.setattr(task.pilot.tail, "record_blocked", lambda *_: True)
    monkeypatch.setattr(task.q, "dat_index", forbidden)
    row, = task.visit(None, None, [group])
    assert row["disposition"] == "ambiguous" and len(row["options"]) == 2
    assert all(o["reasons"] == ["record_scope"] for o in row["options"])
