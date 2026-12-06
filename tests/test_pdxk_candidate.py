"""Resolver contracts for a synthetic two-release PDXK site projection."""

import hashlib
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import ground_uniprot_examples as resolver  # noqa: E402
from pdxk_candidate import propose  # noqa: E402
from build_ecod_sifts_candidates import mapping_entry_sha256  # noqa: E402
from validate_uniprot_grounding import compute_evidence_id  # noqa: E402


@pytest.fixture
def site(tmp_path):
    # Synthetic sequence and author addresses. No source responses are redistributed.
    sequence = "MATDT"
    anchor = {
        "protein_id": "UniProtKB:O00764",
        "protein_label": "Fixture kinase",
        "taxon_id": "NCBITaxon:9606",
        "taxon_label": "Homo sapiens",
        "reviewed": True,
        "sequence": sequence,
        "sequence_length": len(sequence),
        "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
        "uniprot_release": "2026_03",
    }
    mapping = {
        "kind": "metalpdb_pdxk_sifts_mapping",
        "metalpdb_site": {"site_id": "4en4_2"},
        "trait_id": "proteintraitsmech:METAL_BINDING_SITE",
        "protein_id": anchor["protein_id"],
        "sequence_sha256": anchor["sequence_sha256"],
        "structure_id": "PDB:4en4",
        "chain_id": "A",
        "metalpdb_release": "2026-11-01",
        "sifts_entry_date": "2026-11-30",
        "sifts_uniprot_release": "2026_04",
        "uniprot_release": "2026_04",
        "mapped_residues": [
            {
                "author_residue_number": number,
                "author_insertion_code": insertion,
                "pdbe_sequence_position": pos + 1,
                "chain_id": "A",
                "pdb_amino_acid": aa,
                "uniprot_amino_acid": aa,
                "uniprot_position": pos,
            }
            for number, insertion, pos, aa in [
                (118, "", 4, "D"),
                (148, "A", 3, "T"),
                (186, "", 5, "T"),
            ]
        ],
    }
    mapping["mapping_id"] = "metalpdb-sifts-mapping:" + mapping_entry_sha256(mapping)
    return tmp_path / "mapping.jsonl", mapping, anchor


def _resolve(candidate, path, mapping, reference):
    context = resolver.ProviderContext(
        providers={"sifts-mapping", "protein-registry"},
        residue_path=path.parent / "residue",
        registry={reference["protein_id"]: reference},
        registry_path=path.parent / "registry",
        sifts_path=path,
        sifts_mappings={candidate["sifts_mapping_id"]: mapping},
    )
    resolved, _ = resolver._resolve_candidate(candidate, context, REPO / "data/traits")
    assert resolved["qualification_status"] == "REJECTED"
    assert "trait_occurrence" not in resolved and "grounding_evidence" not in resolved
    return resolved


def test_same_release_reaches_metalpdb_semantic_receipt_gate(site):
    path, mapping, anchor = site
    candidate = propose(mapping, path, anchor)
    fetched = {**anchor, "uniprot_release": "2026_04"}
    assert candidate["sequence_release"] == fetched["uniprot_release"]
    assert anchor["uniprot_release"] == "2026_03"
    assert candidate["residue_positions"] == [3, 4, 5]
    assert candidate["expected_residues"] == "TDT"
    assert candidate["source_residue_count"] == candidate["mapped_residue_count"] == 3
    assert candidate["qualification_status"] == "CANDIDATE_PROTEIN"
    assert candidate["candidate_status"] == "LOCATION_VERIFIED"
    assert candidate["staging_validation_findings"] == ["metalpdb_provider_receipt_required"]
    occurrence = candidate["trait_occurrence"]
    evidence = candidate["grounding_evidence"]
    assert (
        occurrence["source_evidence_id"] == evidence["evidence_id"] == compute_evidence_id(evidence)
    )
    assert candidate["proposed_evidence_id"] == evidence["evidence_id"]
    assert candidate["provider_evidence"][0]["key"] == mapping["mapping_id"]
    resolved = _resolve(candidate, path, mapping, fetched)
    assert resolved["candidate_id"] == candidate["candidate_id"]
    assert resolved["reasons"] == [
        "invalid:sifts_grounding_evidence:metalpdb_provider_receipt_required"
    ]


def test_older_reference_cannot_satisfy_newer_sifts_release(site):
    path, mapping, anchor = site
    candidate = propose(mapping, path, anchor)
    row = _resolve(candidate, path, mapping, anchor)
    assert "mismatch:uniprot_release" in row["reasons"]
    assert "mismatch:sifts_mapping_release" in row["reasons"]


@pytest.mark.parametrize(
    ("field", "forgery", "reason"),
    [
        ("evidence_source", "MetalPDB via PDBe SIFTS", "mismatch:sifts_candidate_evidence_source"),
        ("metalpdb_site_id", "4en4_1", "mismatch:sifts_candidate_metalpdb_site_id"),
        ("proposed_evidence_id", "ug-evidence:" + "0" * 64, "mismatch:sifts_proposed_evidence_id"),
        ("staging_validation_findings", [], "mismatch:sifts_staging_validation_findings"),
    ],
)
def test_sifts_resolver_rejects_changed_proposal(site, field, forgery, reason):
    path, mapping, anchor = site
    candidate = propose(mapping, path, anchor)
    candidate[field] = forgery
    fetched = {**anchor, "uniprot_release": "2026_04"}
    row = _resolve(candidate, path, mapping, fetched)
    assert reason in row["reasons"]
