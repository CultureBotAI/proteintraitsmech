"""After #1981, 2026-12-29. Test the private target export against invented slots."""

from hashlib import sha256
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

path = Path(__file__).resolve().parents[1] / "scripts/adhoc/review_slots_1981.py"
spec = importlib.util.spec_from_file_location("review_slots_1981", path)
task = importlib.util.module_from_spec(spec)
spec.loader.exec_module(task)


def test_reject_changed_receipt(tmp_path, monkeypatch):
    p = tmp_path / "test.json"
    p.write_bytes(b"{}")
    monkeypatch.setitem(task.PINS, "inventory", sha256(p.read_bytes()).hexdigest())
    args = SimpleNamespace(inventory=p)
    assert task.receipt(args, "inventory") == {}
    p.write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="changed"):
        task.receipt(args, "inventory")


def cases():
    rows, notes, records = [], [], []
    for i in range(3):
        trait = f"mock{i}"
        row = dict(rank=i, slot={"trait_id": trait}, inventory_blob="same", choices=[])
        note = dict(rank=i, trait_id=trait, judgments=[])
        record = dict(trait_id=trait, path=f"case{i}", source="InterPro", blob="same", matches=[])
        for j in range(2):
            name = f"example{2 * i + j}"
            row["choices"].append(dict(protein_id=name, example=2+j, taxon="plant"))
            note["judgments"].append(dict(protein_id=name, taxon="plant",
                                          reason="ambiguous_defer" if i and j else "wording_variant"))
            record["matches"].append(dict(protein_id=name, number=2+j, stored=True, profile=True))
        rows.append(row)
        notes.append(note)
        records.append(record)
    return {"inventory": dict(rows=records), "decisions": dict(rows=notes), "comparison": dict(rows=rows)}


def test_original_indices_and_first_singleton(monkeypatch):
    inputs = cases()
    monkeypatch.setattr(task, "receipt", lambda args, key: inputs[key])
    args = SimpleNamespace(source="InterPro")
    rows, first = task.slots(args)
    assert first == 1 and len(rows) == 3
    assert rows[0]["selector"] == "canonical_examples[1] example0 plant | canonical_examples[2] example1 plant"
    assert rows[1]["selector"] == "canonical_examples[1] example2 plant"
    inputs["inventory"]["rows"][1]["matches"][0]["stored"] = False
    with pytest.raises(ValueError, match="original association"):
        task.slots(args)


def test_only_current_pfam_options(monkeypatch):
    queue = []
    inventory = []
    for i in range(36):
        options = [(f"example{i}", 1, "plant")]
        if i == 1:
            options.append(("other", 4, "yeast"))
        queue.append(dict(trait_id=str(i), source="Pfam", name="current" if i else "older",
                          route="source_review", blob="same", options=options))
        inventory.append(dict(trait_id=str(i), path=f"case{i}", source="Pfam", blob="same",
                              matches=[dict(protein_id=p, number=n, stored=True, profile=True)
                                       for p, n, taxon in options]))
    inputs = dict(priority=dict(private_review_order=queue), inventory=dict(rows=inventory))
    monkeypatch.setattr(task, "receipt", lambda args, key: inputs[key])
    args = SimpleNamespace(source="Pfam")
    rows, first = task.slots(args)
    assert len(rows) == 35 and first == 1 and rows[0]["target_id"] == "1"
    assert "canonical_examples[3] other yeast" in rows[0]["selector"]
    queue[1]["options"].pop()
    with pytest.raises(ValueError, match="counts"):
        task.slots(args)
