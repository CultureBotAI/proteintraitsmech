"""M5 PTM #1973, 2026-12-29. Synthetic CDD scope, hold, identity and replay fixtures only."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/adhoc"), str(ROOT / "tests")]
import m5_cdd_review_1973 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402


def forbidden(*args, **kwargs):
    pytest.fail("unexpected visit, classifier or writer")


@pytest.fixture
def sample(monkeypatch):
    p = task.pilot
    for module, name in ((p.d, "role"), (p.old, "context"), (p.tail.p, "source_reason"),
                         (p.tail, "assess"), (task.io.writer, "apply_eligible")):
        monkeypatch.setattr(module, name, forbidden)
    limits = SimpleNamespace(closed=set(), paths=set(), avoid=set(), blocked=set())
    queue, gaps, refs, positions = [], {}, {}, {}
    for i in range(11):
        trait = f"CDD:cd99{100-i:06d}"
        pid = f"UniProtKB:Q9ZZ{(i if i != 3 else 1):02d}"
        path = f"data/traits/sequence/domain/cdd/synthetic-{trait.split(':')[1]}.yaml"
        refs[pid] = dict(reviewed=True, uniprot_release=task.q.RELEASE, protein_label="Splicing factor mock",
                         taxon_id=p.d.TAXA[0])
        positions[pid] = i + 1, "a" * 64
        gap = dict(source="CDD", trait_id=trait, path=path, blob=f"oid{i}",
                   matches=[dict(protein_id=pid, number=1, profile=True, stored=True)])
        gaps[trait] = gap
        queue.append(task.frozen.evaluate(gap, {pid: 1}, refs))
    queue.insert(1, dict(source="CDD", route="vocabulary"))
    args = queue, gaps, refs, positions, limits
    items = task.ordered(*args)
    return SimpleNamespace(items=items, gaps=gaps, limits=limits, plan=b"fixture", locations=positions,
                           inputs=args)


@pytest.mark.parametrize("fault", ["none", "closed", "avoid", "paths", "blocked", "stored",
                                   "altered", "repeat", "fewer", "shared_control"])
def test_frozen_order_without_substitution(sample, fault):
    queue, gaps, refs, _, limits = sample.inputs
    first = sample.items[0]
    if fault == "none":
        assert len(sample.items) == 10 and [s["priority_position"] for s in sample.items] == [1, *range(3, 12)]
        assert [r["trait_id"] for r in sample.items] == list(gaps)[:10]
        return
    if fault in ("closed", "avoid", "paths", "blocked"):
        getattr(limits, fault).add(first[dict(closed="trait_id", paths="record_path").get(fault, "protein_id")])
    elif fault == "stored":
        gaps[first["trait_id"]]["matches"][0]["stored"] = False
    elif fault == "altered":
        queue[0]["blob"] = "other"
    elif fault == "repeat":
        queue[2] = queue[0]
    elif fault == "fewer":
        del queue[-2:]
    else:
        gap = gaps[queue[2]["trait_id"]]
        gap["matches"][0]["protein_id"] = first["protein_id"]
        queue[2] = task.frozen.evaluate(gap, {first["protein_id"]: 1}, refs)
    with pytest.raises(ValueError):
        task.ordered(*sample.inputs)


@pytest.mark.parametrize("fault,reason", [
    ("ok", ""), ("fragment", "excluded_source"), ("no_context", "missing_function_context"),
    ("second_empty", "missing_function_context"), ("second_restricted", "source_scope"),
    ("other_field", "source_scope"), ("sibling", "record_scope"), ("nested", "record_scope"),
    ("missing", "missing_or_ambiguous_DAT_membership"), ("duplicate", "missing_or_ambiguous_DAT_membership"),
    ("other_db", "missing_or_ambiguous_DAT_membership"), ("cap", "outside_stored_cap"),
    ("date", "unverified_date"), ("profile", "profile_membership"), ("wrong_version", "drift"),
    ("wrong_residues", "drift"), ("wrong_example", "drift"), ("release", "drift")])
def test_identity_only_control(monkeypatch, sample, fault, reason):
    p = task.pilot
    item = sample.items[0]
    trait, pid = p.pair(item)
    comments = [] if fault == "no_context" else ["Imaginary fixture."]
    if fault.startswith("second"):
        comments.append(" ." if fault == "second_empty" else "plant hosts")
    dr = [f"DR   CDD; {trait.split(':')[1]}; Dummy."]
    if fault == "missing":
        dr[0] = dr[0].replace("; Dummy", "0; Dummy")
    if fault == "duplicate":
        dr *= 2
    if fault == "other_db":
        dr[0] = dr[0].replace("CDD;", "Other;")
    case = make_case(*comments, dr=dr, trait=trait, pid=pid, preceding=12 if fault == "cap" else 0,
                     flags="Fragment" if fault == "fragment" else "")
    refs, loc, profiles, dat, fasta = case["sources"]
    doc = json.loads(case["record_bytes"])
    doc.update(definition="Synthetic unit.", definition_source="CDD", trait_category="SEQ_DOMAIN",
               term_kind="CLASS", mapping_status="SEEDED")
    example = dict(protein_id=pid, **{k: v for k, v in doc["canonical_examples"][0].items() if k != "protein_id"})
    doc["canonical_examples"] = [example, dict(protein_id="UniProtKB:Q8ZZZ9", protein_label="Synthetic")]
    item.update(registry_line=loc[pid][0], registry_row_sha256=loc[pid][1])
    if fault == "other_field":
        dat[pid] = dat[pid].replace(b"SQ   ", b"KW   host\nSQ   ")
    if fault == "sibling":
        doc["canonical_examples"][1]["protein_label"] = "plant hosts"
    if fault == "nested":
        doc["extra"] = [{"notes": ["plant hosts"]}]
    if fault == "date":
        example["fetched_at"] = "1999-01-01"
    if fault == "profile":
        profiles[pid][0]["axes"][trait] = "other"
    if fault == "wrong_version":
        refs[pid]["sequence_version"] += 1
    if fault == "wrong_residues":
        fasta[pid][1] = b"YYYYYY\n"
    if fault == "release":
        refs[pid]["uniprot_release"] = "old"
    if fault == "wrong_example":
        item["example_number"] += 1
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    path, oid = item["record_path"], item["blob"]
    sample.gaps[trait] = p.refresh.index.entry(doc, path, oid, refs)[1]
    monkeypatch.setattr(task, "record", lambda row: (path, oid, raw, doc) if row == item else forbidden())
    monkeypatch.setattr(task, "sources", lambda _, ids, loc: case["sources"] if ids == {pid} else forbidden())
    monkeypatch.setattr(p, "priority", lambda _: item["name_rule"])
    monkeypatch.setattr(p.d, "git", lambda *_: oid.encode())
    if reason == "drift":
        with pytest.raises(ValueError):
            task.run(None, sample, False)
        return
    result = task.run(None, sample, False)
    assert result == task.run(None, sample, False)
    body = json.loads(result)
    assert body["examined"] == 1 and body["pending"] == 9 and body["writes"] == 0
    row, = body["rows"]
    assert not {"trait_label", "protein_label", "dat_dr", "sequence"} & row.keys()
    if reason:
        assert row["disposition"] == "held" and reason in row["reason"] and "added_fields" not in row
    else:
        assert row["full_byte_reversal"] and row["reversed_sha256"] == task.digest(raw)
        assert row["role_assigned"] is False and row["function_evidence"] is None
        assert row["unchanged_siblings"] == 1 and row["schema_and_semantics_before_after"] == "pass"
        assert set(row["added_fields"]) == set(task.q.PIN_FIELDS) and row["projected"]["strict"] == 1


def test_late_shared_record_hold_precedes_projection(monkeypatch, sample):
    def record(row):
        doc = dict(identifier=row["trait_id"], trait_axis="SEQUENCE", label="Mock")
        if row["rank"] == 4:
            doc["annotations"] = [{"note": "plant hosts"}]
        return row["record_path"], row["blob"], b"fixture", doc

    monkeypatch.setattr(task, "record", record)
    monkeypatch.setattr(task, "sources", forbidden)
    monkeypatch.setattr(task.pilot, "inspect_one", forbidden)
    rows = task.visit(None, sample, [sample.items[1], sample.items[3]])
    assert [r["reason"] for r in rows] == ["same_carrier_subject_hold", "record_scope"]
    assert all(r["subject_hold_rank"] == 4 for r in rows)


def test_missing_function_holds_the_whole_carrier(monkeypatch, sample):
    pair = [sample.items[1], sample.items[3]]
    pid = pair[0]["protein_id"]
    data = make_case(trait=pair[0]["trait_id"], pid=pid)["sources"]

    def record(row):
        doc = dict(identifier=row["trait_id"], trait_axis="SEQUENCE", label="Mock")
        return row["record_path"], row["blob"], b"fixture", doc

    monkeypatch.setattr(task, "record", record)
    monkeypatch.setattr(task, "sources", lambda *args: data)
    monkeypatch.setattr(task.pilot, "inspect_one", forbidden)
    rows = task.visit(None, sample, pair)
    assert [r["reason"] for r in rows] == ["missing_function_context", "same_carrier_subject_hold"]
    assert all("added_fields" not in r and r["subject_hold_rank"] == 2 for r in rows)


def test_replay_before_any_remainder(monkeypatch, sample):
    calls = []

    def visit(_, state, items):
        calls.append([r["rank"] for r in items])
        return [dict(r, disposition="held") for r in items]

    monkeypatch.setattr(task, "visit", visit)
    one = task.run(None, sample, False)
    with pytest.raises(ValueError, match="replay drift"):
        task.run(None, sample, True, one + b" ")
    assert calls == [[1], [1]]
    full = json.loads(task.run(None, sample, True, one))
    assert calls[2:] == [[1], list(range(2, 11))]
    assert full["held"] == 10 and full["rows"][0] == json.loads(one)["rows"][0]
