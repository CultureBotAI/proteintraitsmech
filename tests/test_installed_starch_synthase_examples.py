"""Check the two installed F4IAG2 family links against their committed source receipts."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
PROTEIN = "UniProtKB:F4IAG2"
SEQUENCE_SHA = "8a315b15d837278175345940a5433d4f4c4ca452e87fb50104e3675401fe11e9"
BODY_SHA = "51ec71fbea0a4ba67877eed339b8aef2963bae945a0710622ce68ba4d5e92e12"
HEADERS_SHA = "6c20a137f2c7014569f4dc569e8d894c2d2ea049be79f3f0b1a08ae28d41cd2c"


@pytest.fixture(scope="module")
def registered():
    with (ROOT / "data/grounding/protein_registry.jsonl").open("rb") as stream:
        row, = [entry for line in stream if (entry := json.loads(line))["protein_id"] == PROTEIN]
    return row


@pytest.mark.parametrize(("family", "relative_path", "entry_name", "match_status", "receipt_sha", "original_sha"), [
    ("PF13692", "data/traits/sequence/domain/pfam/glyco-trans-1-4-pf13692.yaml", "Glyco_trans_1_4", "1",
     "510fcd0cffabd43887645857df6627dec2621d4901967e222ea4b036f92698a8",
     "b480e61f71ac52d8275b84ab87be0794fa58de4675d004e5338c3ef9a2495ae5"),
    ("PF16760", "data/traits/sequence/family/pfam/cbm53-pf16760.yaml", "CBM53", "3",
     "9caafb7bf215b2f70930c59449c31703cbe137d0eb1c2b550d9fc5fef01b0d83",
     "fff360a9267532f4cf09e5a6b3fcc0b617a604bff221d7c2e781a77b66361b08"),
])
def test_installed_starch_synthase_example(family, relative_path, entry_name, match_status,
                                          receipt_sha, original_sha, registered):
    record = yaml.safe_load((ROOT / relative_path).read_bytes())
    trait = f"Pfam:{family}"
    assert record["identifier"] == trait
    example, = [row for row in record["canonical_examples"] if row["protein_id"] == PROTEIN]
    assert trait in example["family_classifications"]
    match = re.fullmatch(
        r"https://api\.github\.com/repos/CultureBotAI/proteintraitsmech/git/blobs/([0-9a-f]{40})",
        example["reference"],
    )
    assert match
    blob = match[1]
    raw = subprocess.check_output(["git", "-C", ROOT, "cat-file", "blob", blob])
    assert sha256(raw).hexdigest() == receipt_sha
    filename = f"data/provenance/sequence_observations/{receipt_sha}.json"
    assert subprocess.check_output(["git", "-C", ROOT, "rev-parse", f"HEAD:{filename}"]).decode().strip() == blob
    assert (ROOT / filename).read_bytes() == raw
    receipt = json.loads(raw)

    history = receipt["historical_example"]
    observation = receipt["observation"]
    source = receipt["source"]
    ref = receipt["registry_reference"]
    assert history["record_path"] == relative_path
    assert history["base_commit"] == "d258b44acc4b26a80d39151c0c722a8fd0133b13"
    assert history["record_sha256"] == original_sha
    assert history["trait_id"] == observation["trait_id"] == trait
    assert history["protein_id"] == observation["protein_id"] == ref["protein_id"] == PROTEIN
    assert history["source"] == example["source"] == "UNIPROTKB_API"
    assert history["fetched_at"] == example["fetched_at"] == "2026-07-03"
    assert history["historical_response_verified"] is False
    assert observation["scope"] == "protein_family_membership"
    assert observation["cross_reference"] == {
        "database": "Pfam", "id": family,
        "properties": [{"key": "EntryName", "value": entry_name}, {"key": "MatchStatus", "value": match_status}],
    }
    assert source["body_sha256"] == BODY_SHA and source["headers_sha256"] == HEADERS_SHA
    assert source["uniprot_release"] == "2026_04" and source["entry_version"] == 87
    assert source["retrieved_at"] == "2026-12-13T09:56:15Z"
    assert source["url"] == "https://rest.uniprot.org/uniprotkb/F4IAG2.json"
    assert observation["taxon_id"] == "NCBITaxon:3702"
    for row in (example, ref, registered):
        assert row["reviewed"] is True
        assert row["taxon_id"] == observation["taxon_id"]
        assert row["uniprot_release"] == "2026_03"
    for row in (source, example, ref, registered):
        assert row["sequence_version"] == 1 and type(row["sequence_version"]) is int
        assert row["sequence_length"] == 1042
        assert row["sequence_sha256"] == SEQUENCE_SHA
    residues = registered["sequence"].encode("ascii")
    assert len(residues) == 1042 and sha256(residues).hexdigest() == SEQUENCE_SHA
