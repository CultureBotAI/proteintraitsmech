"""PTM after #1981, 2026-12-29. Synthetic source and control gates, no live inputs."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import interpro_source_after_1981 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402


def forbidden(*args, **kwargs):
    pytest.fail("unexpected selector, role, projection or writer")


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    p = task.pilot
    for mod, name in ((p, "priority"), (p, "inspect_one"), (p.old, "context"), (p.d, "role"),
                      (p.d, "evidence"), (task.legacy.frozen, "evaluate"), (task.q, "project"),
                      (task.io.writer, "apply_eligible")):
        monkeypatch.setattr(mod, name, forbidden)


def matrix():
    rows, notes, gaps = [], [], {}
    for rank, size in enumerate((2, 1, 1), 1):
        trait = f"InterPro:MOCK{rank}"
        gap = gaps[trait] = dict(source="InterPro", blob=str(rank), matches=[],
                                 path=f"data/traits/sequence/domain/interpro/mock-{rank}.yaml")
        choices, judgments = [], []
        for i in range(2):
            parts = dict(protein_id=f"mock-{rank}-{i}", label="Invented", taxon=task.pilot.d.TAXA[i])
            choices.append(dict(parts, example=i + 1, registry_line=10 + i))
            variant = i < size
            judgments.append(dict(parts, reason="wording_variant" if variant else "ambiguous_defer",
                                  family=6 if variant else None))
            gap["matches"].append(dict(protein_id=parts["protein_id"], number=i + 1,
                                       profile=True, stored=True))
        rows.append(dict(rank=rank, slot=dict(trait_id=trait, route="vocabulary", source="InterPro"),
                         category="domain", inventory_blob=gap["blob"], choices=choices))
        notes.append(dict(rank=rank, category="domain", trait_id=trait, judgments=judgments))
    return rows, notes, gaps, set(), set()


def test_first_singleton_and_other_slots_closed():
    items = task.roster(*matrix())
    assert [r["original_rank"] for r in items] == [2, 1, 1, 3]
    assert [r["example_number"] for r in items] == [1, 1, 2, 1]


@pytest.mark.parametrize("fault", ["closed", "avoided", "position", "extra", "missing", "blob",
                                  "name", "duplicate", "stored", "foreign"])
def test_no_replacements(fault):
    rows, notes, gaps, closed, avoid = inputs = matrix()
    row, note = rows[1], notes[1]
    trait = note["trait_id"]
    gap = gaps[trait]
    if fault == "closed":
        closed.add(trait)
    elif fault == "avoided":
        avoid.add(row["choices"][0]["protein_id"])
    elif fault == "position":
        gap["matches"][0]["number"] += 1
    elif fault == "extra":
        note["judgments"][1].update(reason="wording_variant", family=6)
    elif fault == "missing":
        note["judgments"][0].update(reason="ambiguous_defer", family=None)
    elif fault == "blob":
        gap["blob"] = "other"
    elif fault == "name":
        note["judgments"][0]["label"] = "changed"
    elif fault == "duplicate":
        gap["matches"].append(gap["matches"][0])
    elif fault == "stored":
        gap["matches"][0]["stored"] = False
    else:
        gap["source"] = "other"
    with pytest.raises(ValueError):
        task.roster(*inputs)


def fixture(*blocks):
    case = make_case(*blocks, trait="InterPro:MOCK", pid="UniProtKB:MOCK1")
    v, data, raw = case["visit"], case["sources"], case["record_bytes"]
    ref = data[0][v.protein_id]
    item = dict(trait_id=v.trait_id, protein_id=v.protein_id, record_path=v.record_path,
                name_sha256=task.digest(ref["protein_label"].encode()), example_number=1,
                registry_line=2, taxon_id=ref["taxon_id"])
    return item, raw, json.loads(raw), data


def test_full_context_identity_only():
    inputs = fixture("Synthetic text.\nSecond line.", "Additional context.")
    item, raw, doc, _ = inputs
    result = task.audit(*inputs)
    assert result["disposition"] == "source_consistent"
    assert [s["field"] for s in result["context"]] == ["DE", "CC FUNCTION", "CC FUNCTION"]
    assert result["snapshot"]["issues"] == []
    assert result["identity"]["residues_equal"] is True
    assert result["dat_line"] > result["context"][-1]["end"]
    assert task.serialized(doc) == raw and result["protein_id"] == item["protein_id"]


@pytest.mark.parametrize("fault,reason", [
    ("empty", "missing_function_context"), ("duplicate", "missing_or_ambiguous_DAT_membership"),
    ("profile", "profile_membership"), ("date", "unverified_date"),
    ("label", "snapshot_protein_label"), ("qualified", "not_accession_only_profile"),
    ("source", "source_scope"), ("class", "classification_snapshot_mismatch"),
])
def test_holds_consume_slot_without_excerpts(fault, reason):
    item, raw, doc, sources = fixture(*([] if fault == "empty" else ["Synthetic context."]))
    ex = doc["canonical_examples"][0]
    pid = item["protein_id"]
    if fault == "duplicate":
        sources[3][pid] = sources[3][pid].replace(b"DR   ", b"DR   InterPro; MOCK; Stub.\nDR   ")
    if fault == "profile":
        sources[2][pid][0]["traits"] = []
    if fault == "date":
        ex["fetched_at"] = "1900-01-01"
    if fault == "label":
        ex["protein_label"] = "Changed"
    if fault == "qualified":
        ex["qualification_status"] = "QUALIFIED"
    if fault == "source":
        sources[2][pid][0]["reviewed"] = False
    if fault == "class":
        ex["family_classifications"] = [item["trait_id"], "InterPro:OTHER"]
    row = task.audit(item, raw, doc, sources)
    assert row["disposition"] == "held" and reason in row["reason"]
    assert "context" not in row and "dat_membership" not in row


@pytest.mark.parametrize("fault", ["slot", "taxon", "version", "length", "digest"])
def test_identity_drift_stops(fault):
    item, raw, doc, sources = inputs = fixture("Synthetic context.")
    if fault == "slot":
        doc["canonical_examples"][0]["protein_id"] = "other"
    elif fault == "taxon":
        item["taxon_id"] = "other"
    else:
        field = {"version": "sequence_version", "length": "sequence_length",
                 "digest": "sequence_sha256"}[fault]
        sources[0][item["protein_id"]][field] = 0
    with pytest.raises(ValueError):
        task.audit(*inputs)


def test_repeat_before_remainder(monkeypatch):
    visits = []

    def visit(items, paths):
        visits.append(len(items))
        return [dict(r, disposition="held") for r in items]

    monkeypatch.setattr(task, "visit", visit)
    plan = task.serialized(dict(rows=task.roster(*matrix())))
    first = task.run(plan, {})
    assert json.loads(first)["pending"] == 3 and task.run(plan, {}) == first
    with pytest.raises(ValueError, match="control replay drift"):
        task.run(plan, {}, b"stale")
    assert visits == [1, 1, 1]
    full = json.loads(task.run(plan, {}, first))
    assert visits[-2:] == [1, 3] and full["held"] == 4 and full["writes"] == 0
