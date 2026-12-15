"""Exercise the two-release Calvin-cycle pilot boundary using synthetic unit data."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
from check_calvin_rhea_reference_merge import checked_registry  # noqa: E402
import select_calvin_rhea_candidates as pilot  # noqa: E402


def test_arbitrary_frozen_receipt_is_rejected():
    with pytest.raises(ValueError, match="unexpected frozen"):
        pilot.select(b'{"rows":[]}')


@pytest.mark.parametrize(("selected", "registry"), [([], []), (["A"], ["A", "A"]),
                                                   (["A", "A"], ["A"]), (["A"], ["B"])])
def test_registry_preflight_requires_one_nonempty_row_per_protein(selected, registry):
    with pytest.raises(ValueError, match="one nonempty"):
        checked_registry([{"protein_id": x} for x in selected], [{"protein_id": x} for x in registry])


@pytest.fixture
def example():
    protein = "UniProtKB:O03042"
    trait = "RHEA:23124"
    sha = pilot.digest(b"AS")
    frozen = {"batch": pilot.SOURCE_BATCH, "protein_id": protein, "trait_id": trait, "source_trait_id": trait, "sequence_sha256": sha,
              "source_release": "2026_03", "sequence_release": "2026_03",
              "calvin_rhea_discovery": {"receipt_sha256": pilot.CANARY}}
    frozen["candidate_id"] = pilot.derive_candidate_id(frozen)
    entry = {"primaryAccession": "O03042", "entryType": pilot.SWISSPROT_ENTRY_TYPE,
             "organism": {"taxonId": 3702}, "proteinDescription": {},
             "entryAudit": {"sequenceVersion": 1}, "sequence": {"value": "AS", "length": 2},
             "comments": [{"commentType": "CATALYTIC ACTIVITY",
                           "reaction": {"reactionCrossReferences": [{"database": "Rhea", "id": trait}]}}]}
    ref = {"protein_id": protein, "sequence": "AS", "sequence_length": 2, "sequence_version": 1,
           "sequence_sha256": sha, "taxon_id": "NCBITaxon:3702", "uniprot_release": "2026_04",
           "fragment": False, "reviewed": True}
    facts = pilot.extract_entry_memberships(entry, protein_id=protein, sequence_sha256=sha,
                                           uniprot_release="2026_04")
    return frozen, entry, ref, facts


def test_fresh_candidate_keeps_distinct_native_identity_and_qualifying_fact(example):
    frozen, _, _, facts = example
    row = pilot.dated_candidate(*example, {"response_sha256": "unit-test-original"})
    assert row["candidate_id"] == pilot.derive_candidate_id(row) != frozen["candidate_id"]
    assert frozen["source_release"] == "2026_03"
    assert row["source_release"] == row["sequence_release"] == "2026_04"
    assert row["dated_uniprot_observation"]["membership_id"] == facts[0]["membership_id"]
    assert row["dated_uniprot_observation"]["frozen_candidate_id"] == frozen["candidate_id"]


@pytest.mark.parametrize("mismatch", ["release", "scope", "fact", "protein", "sequence", "taxon", "reviewed"])
def test_dated_candidate_rejects_mismatched_source_or_evidence(example, mismatch):
    _, entry, ref, facts = example
    if mismatch == "release":
        ref["uniprot_release"] = "2026_03"
    elif mismatch == "scope":
        entry["comments"][0]["molecule"] = "Isoform 2"
    elif mismatch == "fact":
        facts[0]["membership_id"] = "altered"
    elif mismatch == "protein":
        entry["primaryAccession"] = "P25697"
    elif mismatch == "sequence":
        entry["sequence"]["value"] = "AG"
    elif mismatch == "taxon":
        entry["organism"]["taxonId"] = 1
    else:
        ref["reviewed"] = False
    with pytest.raises(ValueError):
        pilot.dated_candidate(*example, {})


def test_dated_selection_rejects_other_body_and_other_original_ids(example):
    frozen, *_ = example
    verified = SimpleNamespace(receipt={}, request_plan={"source_batch": pilot.SOURCE_BATCH},
                               candidate_jsonl_bytes=json.dumps({**frozen, "source_batch": pilot.SOURCE_BATCH}).encode())
    with pytest.raises(ValueError, match="source response bytes"):
        pilot.dated_selection([frozen], verified, b"changed")
    verified.candidate_jsonl_bytes = json.dumps({**frozen, "source_batch": pilot.SOURCE_BATCH,
                                                 "calvin_rhea_discovery": {}}).encode()
    with pytest.raises(ValueError, match="changed frozen discovery"):
        pilot.dated_selection([frozen], verified, b"changed")
    verified.candidate_jsonl_bytes = b'{"candidate_id":"another"}'
    with pytest.raises(ValueError, match="original frozen IDs"):
        pilot.dated_selection([frozen], verified, b"changed")
