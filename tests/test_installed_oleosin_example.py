"""Bind the installed PF01277/P29525 row to its independently recorded native preflight."""

from hashlib import sha256
import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_all_reviewed_oleosin_rows_survive_the_installation():
    evidence = ROOT / "data/provenance/plant_profile_reconciliation"
    raw = (evidence / "oleosin-pf01277-witness.json").read_bytes()
    assert sha256(raw).hexdigest() == "4a3fdee31d0b13153642e86a0056e03863e8f8cf11bc831529b10cc976047d11"
    witness = json.loads(raw)
    preflight = (evidence / "oleosin-pf01277.json").read_bytes()
    assert sha256(preflight).hexdigest() == witness["dry_run_sha256"]
    row, = json.loads(preflight)["rows"]
    original = witness["historical_examples"][row["trait_id"]]
    assert original["registry_matches"] == [row["protein_id"]]
    assert original["original_record_sha256"] == row["record_sha256"]
    assert original["record_path"] == row["record_path"]
    ids = original["protein_ids"]
    assert len(set(ids)) == witness["all_original_examples"] == 8
    record = yaml.safe_load((ROOT / row["record_path"]).read_bytes())
    # Later, independently reviewed carriers can be added. Compare all fields on
    # the original eight in their original order, removing just this installation.
    historical = [item for item in record["canonical_examples"] if item["protein_id"] in ids]
    assert [item["protein_id"] for item in historical] == ids
    selected, = [item for item in historical if item["protein_id"] == row["protein_id"]]
    assert {key: selected.pop(key) for key in row["pins"]} == row["pins"]
    normalized = json.dumps(historical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    assert sha256(normalized).hexdigest() == original["original_examples_sha256"]


def test_oleosin_installation_matches_the_original_profile_receipt():
    raw = (ROOT / "data/provenance/plant_profile_reconciliation/oleosin-pf01277.json").read_bytes()
    assert sha256(raw).hexdigest() == "971c91095649940ee478032af72b731f5702ec7502f37917a42e978d69371bfb"
    receipt = json.loads(raw)
    row, = receipt["rows"]
    assert row["trait_id"] == "Pfam:PF01277" and row["protein_id"] == "UniProtKB:P29525"
    assert row["status"] == "eligible" and row["sequence_backed_before"] is False
    assert row["coordinate_disposition"] == "no_asserted_coordinates"
    assert row["source"] == "SWISSPROT_PROFILE"
    legacy = row["legacy_receipt"]
    assert legacy["records"] == [{"trait": "Pfam:PF01277", "state": "unlinked", "qualification": "LEGACY_UNVERIFIED",
                                  "coordinate_claims": 0, "profile_source_date": "2026-07-27"}]

    with (ROOT / "data/grounding/protein_registry.jsonl").open("rb") as registry:
        registry_row, = [line for line in registry if json.loads(line)["protein_id"] == row["protein_id"]]
    assert sha256(registry_row).hexdigest() == legacy["registry_row_sha256"]
    registered = json.loads(registry_row)
    residues = registered["sequence"].encode("ascii")
    assert len(residues) == registered["sequence_length"] == legacy["sequence_length"] == 173
    assert sha256(residues).hexdigest() == row["pins"]["sequence_sha256"]
    assert registered["protein_id"] == legacy["protein_id"] == row["protein_id"]
    assert registered["taxon_id"] == legacy["taxon"] == "NCBITaxon:3702" and registered["reviewed"] is True
    assert {k: registered[k] for k in row["pins"]} == row["pins"]

    record = yaml.safe_load((ROOT / row["record_path"]).read_bytes())
    example, = [item for item in record["canonical_examples"] if item["protein_id"] == row["protein_id"]]
    assert record["identifier"] == row["trait_id"] and row["trait_id"] in example["family_classifications"]
    assert example["protein_label"] == registered["protein_label"]
    assert example["source"] == row["source"] and example["fetched_at"] == "2026-07-27"
    assert example["sequence_length"] == len(residues) and example["taxon_id"] == registered["taxon_id"]
    assert example["reviewed"] is True
    assert type(example["sequence_version"]) is int
    assert {key: example[key] for key in row["pins"]} == row["pins"]
