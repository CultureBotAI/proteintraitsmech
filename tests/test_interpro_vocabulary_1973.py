"""PTM #1973, 2026-12-29. Offline synthetic name, closure and manual replay checks."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import interpro_vocabulary_1973 as task  # noqa: E402


@pytest.fixture
def case():
    taxa = task.selector.d.TAXA
    refs = {"UniProtKB:MOCK" + letter: dict(taxon_id=taxa[i % 2], protein_label="Mock widget " + letter,
                                           uniprot_release=task.selector.q.RELEASE, reviewed=True, line=i+1)
            for i, letter in enumerate("ABC")}
    hits = [dict(protein_id=p, number=i, profile=True, stored=True)
            for i, p in enumerate(refs, 1)]
    row = dict(trait_id="InterPro:IPR000000", source="InterPro", blob="synthetic",
               path="data/traits/sequence/domain/interpro/mock-ipr000000.yaml",
               matches=[dict(hits[0], number=8), *hits])
    limits = SimpleNamespace(closed=set(), avoid={hits[-1]["protein_id"]}, paths=set())
    slot = dict(trait_id=row["trait_id"], source="InterPro", route="vocabulary", support=2, taxa=2)
    return slot, row, limits, refs


def test_frozen_prefix(case):
    a = case[0]
    b = dict(a, trait_id="mock-b")
    end = dict(b, trait_id="mock-tail", taxa=1)
    assert task.scope([a, b, end], 2) == [a, b]
    for bad in ([a], [b, a], [a, a], [a, end, b], [a, b, b], [a, dict(b, source="mock")]):
        with pytest.raises(ValueError):
            task.scope(bad, 2)


def test_deduplicate_and_preserve_reservations(case):
    result = task.explain(*case)
    assert [r["example"] for r in result["choices"]] == [1, 2]
    assert all(len(r["current_misses"]) == 7 for r in result["choices"])
    assert result["category"] == "domain"
    assert len(result["choices"][0]["applicable_earlier_misses"]) + 1 == len(
        result["choices"][1]["applicable_earlier_misses"])


@pytest.mark.parametrize("field", ["trait", "carrier", "path", "mixed_flags", "support",
                                   "release", "taxon", "reviewed", "fragment", "uncertainty", "category"])
def test_no_substitution(case, field):
    slot, row, limits, refs = case
    key = next(iter(refs))
    if field == "trait":
        limits.closed.add(row["trait_id"])
    elif field == "carrier":
        limits.avoid.add(key)
    elif field == "path":
        limits.paths.add(row["path"])
    elif field == "mixed_flags":
        row["matches"][0]["profile"] = False
        row["matches"][1]["stored"] = False
    elif field == "support":
        slot["support"] += 1
    elif field == "category":
        row["path"] = row["path"].replace("domain", "mock")
    else:
        refs[key].update({"release": dict(uniprot_release="other"), "taxon": dict(taxon_id="other"),
                          "reviewed": dict(reviewed=False), "fragment": dict(protein_label="Mock fragment"),
                          "uncertainty": dict(protein_label="Possible mock")}[field])
    with pytest.raises(ValueError):
        task.explain(*case)


def test_projection_limits(case, tmp_path):
    path = tmp_path / "fake.jsonl"
    data = [dict(r, protein_id=pid, private_field="hidden") for pid, r in case[-1].items()]
    path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in data))
    wanted = {data[1]["protein_id"]}
    assert task.metadata(path, wanted) == {p: dict(case[-1][p], protein_id=p) for p in wanted}
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="duplicate"):
        task.metadata(path, wanted)


@pytest.fixture
def gate(case):
    row = task.explain(*case)
    slots = [case[0], dict(case[0], trait_id="second")]
    seen = []

    def visit(slot):
        seen.append(slot)
        return dict(row, slot=slot)

    first = task.review(slots, visit, "pin", "control")
    assert seen == slots[:1]
    seen.clear()
    choices = [dict(protein_id=c["protein_id"], taxon=c["taxon"], label=c["label"],
                    reason="ambiguous_defer", family=None, basis="Synthetic context",
                    comparisons=[f"Comparison {i}" for i in range(7)]) for c in row["choices"]]
    choices[-1].update(reason="wording_variant", family=2)
    note = dict(rank=1, trait_id=case[0]["trait_id"], category=row["category"], judgments=choices,
                rationale="Synthetic distinction", recommendation="Synthetic follow-up")
    doc = dict(reviewer_kind="AI manual review", human_decision=False,
               diagnostic_sha256=task.digest(first), rows=[note])
    return slots, visit, seen, first, doc


def test_full_replays_first_and_requires_both_controls(gate):
    slots, visit, seen, first, doc = gate
    raw = task.encode(doc)
    assert task.review(slots, visit, "pin", "repeat", first) == first
    checked = task.review(slots, visit, "pin", "manual", first, raw)
    assert task.review(slots, visit, "pin", "manual-repeat", first, raw, checked) == checked
    assert seen == slots[:1] * 3
    for diag, notes, manual in [(first+b" ", raw, checked), (first, None, checked),
                                (first, raw, None), (first, raw, checked+b" ")]:
        seen.clear()
        with pytest.raises(ValueError):
            task.review(slots, visit, "pin", "full", diag, notes, manual)
        assert seen == slots[:1]
    seen.clear()
    result = json.loads(task.review(slots, visit, "pin", "full", first, raw, checked))
    assert seen == slots and result["rows"][0] == json.loads(first)["rows"][0]
    notes = [doc["rows"][0], dict(deepcopy(doc["rows"][0]), rank=2, trait_id="second")]
    counts = task.manual_counts(result["rows"], notes)
    assert counts["mixed_ranks"] == [1, 2] and counts["choices"] == 4
    assert counts["distinct_proteins"] == len(counts["repeated"]) == 2
    assert sum(c["count"] for c in counts["by_category_taxon_reason"]) == 4


@pytest.mark.parametrize("change", ["human", "hash", "missing", "altered", "family", "reason", "blank"])
def test_manual_provenance_and_completeness(gate, change):
    slots, visit, seen, first, doc = gate
    note = doc["rows"][0]
    item = note["judgments"][0]
    if change == "human":
        doc["human_decision"] = True
    elif change == "hash":
        doc["diagnostic_sha256"] = "other"
    elif change == "missing":
        note["judgments"].pop()
    elif change == "altered":
        item["label"] = "changed"
    elif change == "family":
        item["comparisons"].pop()
    elif change == "reason":
        item["reason"] = "approval"
    else:
        note["rationale"] = ""
    with pytest.raises(ValueError):
        task.review(slots, visit, "pin", "manual", first, task.encode(doc))
    assert seen == slots[:1]
