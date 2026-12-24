"""Check every installed manifest target offline using independently verified receipt hashes (#1630)."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
from cp12_api_evidence import REGISTRY_SHA256, registry_carriers  # noqa: E402
from dated_pfam_manifest import load_manifest  # noqa: E402


CAPTURES, TARGETS = load_manifest()
RECEIPTS = json.loads((ROOT / "tests/fixtures/dated_pfam_receipts.json").read_bytes())


@pytest.fixture(scope="module")
def registry_rows():
    proteins = {capture.protein_id for capture in CAPTURES.values()}
    return registry_carriers((ROOT / "data/grounding/protein_registry.jsonl").read_bytes(), proteins)


def test_all_manifest_targets_have_reviewed_receipts():
    assert set(RECEIPTS) == set(TARGETS)
    assert len({row["receipt_sha256"] for row in RECEIPTS.values()}) == len(RECEIPTS)


@pytest.mark.parametrize("trait", sorted(RECEIPTS))
def test_installed_manifest_observation(trait, registry_rows):
    target = TARGETS[trait]
    capture = CAPTURES[target.accession]
    record = yaml.safe_load((ROOT / target.path).read_bytes())
    assert record["identifier"] == trait
    example, = [row for row in record["canonical_examples"] if row["protein_id"] == capture.protein_id]
    assert trait in example["family_classifications"]
    assert example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
    assert not example.get("trait_occurrences")

    reviewed = RECEIPTS[trait]
    assert target.blob == reviewed["historical_blob"]
    assert capture.http_date == reviewed["http_date"]
    receipt_sha = reviewed["receipt_sha256"]
    path = f"data/provenance/sequence_observations/{receipt_sha}.json"
    raw = (ROOT / path).read_bytes()
    assert sha256(raw).hexdigest() == receipt_sha
    blob = subprocess.check_output(["git", "-C", ROOT, "rev-parse", f"HEAD:{path}"], text=True).strip()
    assert subprocess.check_output(["git", "-C", ROOT, "cat-file", "blob", blob]) == raw
    assert example["reference"] == f"https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/{blob}"
    receipt = json.loads(raw)
    history, observed, source, ref = (receipt[k] for k in ("historical_example", "observation", "source",
                                                           "registry_reference"))
    assert (history["base_commit"], history["record_path"], history["record_sha256"]) == (
        target.base, target.path, target.sha256)
    assert history["trait_id"] == observed["trait_id"] == trait
    assert history["protein_id"] == observed["protein_id"] == ref["protein_id"] == capture.protein_id
    assert history["source"] == example["source"] == "UNIPROTKB_API"
    assert history["fetched_at"] == example["fetched_at"] == "2026-07-03"
    assert history["historical_response_verified"] is False
    assert observed["scope"] == "protein_family_membership"
    xref = observed["cross_reference"]
    assert f"{xref['database']}:{xref['id']}" == trait
    for field in ("retrieved_at", "body_sha256", "headers_sha256", "entry_version", "sequence_sha256",
                  "sequence_version"):
        assert source[field] == getattr(capture, field)
    assert source["sequence_length"] == capture.length
    assert source["uniprot_release"] == "2026_04"
    # The reviewed receipt hash pins the historical line. The carrier may move in
    # the live registry, including in a shallow checkout without the old blob.
    row, _, row_sha = registry_rows[capture.protein_id]
    assert ref["registry_sha256"] == REGISTRY_SHA256
    assert ref["registry_row_sha256"] == row_sha
    assert ref["uniprot_release"] == "2026_03"
    for field in ("sequence_sha256", "sequence_version", "sequence_length", "uniprot_release", "taxon_id", "reviewed"):
        assert example[field] == row[field] == ref[field]
    assert row["taxon_id"] == observed["taxon_id"] == "NCBITaxon:3702"
    assert row["reviewed"] is True
    residues = row["sequence"].encode("ascii")
    assert len(residues) == capture.length and sha256(residues).hexdigest() == capture.sequence_sha256
