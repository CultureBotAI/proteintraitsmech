"""Exercise the carrier-first continuation of the #1603 registry cohort (2026-12-13)."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import select_plant_carbon_registry_cohort as selector  # noqa: E402
import verify_plant_sequence_links as pilot  # noqa: E402


def test_later_pilot_additions_do_not_expand_the_historical_cohort(monkeypatch, tmp_path):
    new = "UniProtKB:Q99999"
    monkeypatch.setitem(pilot.PILOTS, "InterPro:IPR999999", (new, tmp_path / "later.yaml"))
    carriers = {"UniProtKB:P10795", "UniProtKB:P56769", "UniProtKB:P56775",
                "UniProtKB:P56780", "UniProtKB:P56781", "UniProtKB:P62100"}
    registry = [{"protein_id": p, "taxon_id": selector.TAXON, "reviewed": True,
                 "protein_label": "not selected by label"} for p in sorted(carriers | {new})]

    def frozen_git(*args):
        if args[-1] == f"{selector.BASE}:data/grounding/protein_registry.jsonl":
            return "\n".join(map(json.dumps, registry)).encode()
        if args[-1] == f"{selector.BASE}:{selector.OLD_COHORT}":
            return b"trait_id\tprotein_id\trecord_path\n"
        assert args[:2] == ("ls-tree", "-r")
        return b""

    monkeypatch.setattr(selector, "git", frozen_git)
    profiles = tmp_path / "profiles.jsonl"
    profiles.write_bytes(b"")
    monkeypatch.setattr(selector, "PROFILE_HASH", hashlib.sha256(b"").hexdigest())
    _, counts = selector.select(profiles)
    assert counts["anchored_carriers"] == counts["registry_carriers"] == len(carriers)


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
