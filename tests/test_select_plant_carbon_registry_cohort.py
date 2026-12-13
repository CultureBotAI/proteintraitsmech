"""Exercise the carrier-first continuation of the #1603 registry cohort (2026-12-13)."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import select_plant_carbon_registry_cohort as selector  # noqa: E402


def test_carriers_require_reviewed_plant_and_an_anchor_or_relevant_label():
    plant = {"taxon_id": selector.TAXON, "reviewed": True, "protein_label": "Sucrose synthase 5"}
    other = dict(plant, protein_label="Adenylate kinase")
    registry = {"new": plant, "anchor": other, "other": other,
                "different_species": dict(plant, taxon_id="NCBITaxon:9606"),
                "unreviewed": dict(plant, reviewed=False)}
    assert selector.carrier_set(registry, {"anchor", "different_species", "unreviewed"}) == {"anchor", "new"}


def test_only_original_matching_class_and_carrier_is_selected(tmp_path, monkeypatch):
    trait = "InterPro:IPR027934"
    raw = json.dumps({"accession": "A", "taxon": selector.TAXON, "reviewed": True,
                      "traits": [trait, "GO:0000000", "InterPro:IPR000001"]}).encode() + b"\n"
    path = tmp_path / "profiles.jsonl"
    path.write_bytes(raw)
    monkeypatch.setattr(selector, "PROFILE_HASH", hashlib.sha256(raw).hexdigest())
    classes, found = selector.associations(path, {"A", "B"}, trait)
    assert dict(classes) == {trait: {"A"}}
    assert found == {"A"}
    example = {"protein_id": "A", "taxon_id": selector.TAXON, "source": "SWISSPROT_PROFILE"}
    record = {"identifier": trait, "canonical_examples": [dict(example, protein_id="B"), example]}
    assert selector.choose_carrier(record, "test", classes[trait], {}) == ("A", "candidate")
    assert selector.choose_carrier(record, "test", {"B", "A"}, {}) == ("A", "candidate")
    record["canonical_examples"][0]["sequence"] = "ACDE"
    assert selector.choose_carrier(record, "test", {"A"}, {}) == (None, "already_sequence_backed")
    path.write_bytes(raw + b'{"accession":"unselected"}\n')
    with pytest.raises(ValueError, match="profile matrix digest"):
        selector.associations(path, {"A"}, trait)
