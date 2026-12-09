"""Project the verified 4en4_2 protein donors into one grounding queue row."""

from pathlib import Path

import ground_uniprot_examples as grounding
from validate_uniprot_grounding import build_grounding_evidence, validate_grounding_evidence


def propose(mapping: dict, mapping_path: Path, reference: dict) -> dict:
    """Build candidate-only evidence and evaluate it with the native semantic validator."""
    capture_id = grounding._sifts_authoritative_source_release(mapping)
    if not capture_id:
        raise ValueError("missing or inconsistent MetalPDB site capture identity")
    residues = sorted(mapping["mapped_residues"], key=lambda row: row["uniprot_position"])
    positions = [row["uniprot_position"] for row in residues]
    occurrence = {
        "trait_id": mapping["trait_id"],
        "source_trait_id": mapping["trait_id"],
        "protein_id": mapping["protein_id"],
        "scope": "LOCALIZED",
        "coordinate_frame": "UNIPROT_CANONICAL",
        "residue_positions": positions,
        "expected_residues": "".join(row["uniprot_amino_acid"] for row in residues),
        "sequence_sha256": reference["sequence_sha256"],
        "structure_id": mapping["structure_id"],
        "chain_id": mapping["chain_id"],
        "mapping_method": "SIFTS_RESIDUE_MAPPING",
        "mapping_completeness": "COMPLETE",
        "source_residue_count": len(residues),
        "mapped_residue_count": len(residues),
        "evidence_source": "MetalPDB",
        "source_release": capture_id,
    }
    provider_path = grounding._display_path(mapping_path)
    provider_release = grounding._sifts_provider_release(mapping)
    digest = grounding._sifts_mapping_entry_sha256(mapping)
    evidence = build_grounding_evidence(
        occurrence,
        provider_kind="SIFTS",
        provider_source=provider_path,
        provider_release=provider_release,
        provider_entry_sha256=digest,
    )
    findings = validate_grounding_evidence(evidence, path=mapping_path, line=1)
    codes = [finding.code for finding in findings]
    if any(code != "metalpdb_provider_receipt_required" for code in codes):
        raise ValueError(f"invalid PDXK staging evidence: {', '.join(codes)}")
    candidate = {
        **occurrence,
        "batch": "pdxk-site-canary",
        "record_path": "data/traits/structure/metal_site/metal-binding-site.yaml",
        "source_namespace": mapping["trait_id"].split(":", 1)[0],
        "trait_category": "STRUCT_METAL_SITE",
        "trait_axis": "STRUCTURE",
        "protein_label": reference["protein_label"],
        "taxon_id": reference["taxon_id"],
        "taxon_label": reference["taxon_label"],
        "reviewed": reference["reviewed"],
        "sequence_length": reference["sequence_length"],
        # The fetcher must verify its own reference at the SIFTS release.
        "sequence_release": mapping["sifts_uniprot_release"],
        "evidence_tier": "B",
        "intervals": grounding._compress_positions(positions),
        "sifts_mapping_id": mapping["mapping_id"],
        "sifts_release": provider_release,
        "qualification_status": "CANDIDATE_PROTEIN",
        "candidate_status": "LOCATION_VERIFIED",
        "proposed_evidence_id": evidence["evidence_id"],
        "staging_validation_findings": codes,
        "metalpdb_site_id": mapping["metalpdb_site"]["site_id"],
        "provider_evidence": [
            {
                "kind": "sifts_mapping",
                "path": provider_path,
                "key": mapping["mapping_id"],
                "source": "PDBe SIFTS",
                "release": provider_release,
                "entry_sha256": digest,
                "trait_id": mapping["trait_id"],
            }
        ],
        "trait_occurrence": {
            **occurrence,
            "source_evidence_id": evidence["evidence_id"],
            "qualification_status": "LOCATION_VERIFIED",
        },
        "grounding_evidence": evidence,
    }
    candidate["candidate_id"] = grounding.derive_candidate_id(candidate)
    return candidate
