"""Cold, public-only verification of the one canonical 4EN4 sodium contact."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pdxk_public_site as provider  # noqa: E402
from validate_uniprot_grounding import compute_evidence_id  # noqa: E402


def test_public_observation_relocates_and_separates_native_feature_from_structure(tmp_path):
    for name in ("manifest.json", "O00764.json.gz"):
        shutil.copyfile(provider.PINS_DIR / name, tmp_path / name)
    ref = provider.public_reference(pins_dir=tmp_path)
    proof = provider.build_public_site(ref, pins_dir=tmp_path)
    assert (ref["protein_id"], ref["uniprot_release"], ref["sequence"][147]) == (
        provider.PROTEIN,
        "2026_04",
        "T",
    )
    atom, ion = proof["wwpdb"]["atom_site"]
    assert (atom["id"], atom["auth_atom_id"], ion["id"], ion["auth_seq_id"]) == (
        "1169",
        "O",
        "4892",
        "402",
    )
    assert proof["wwpdb"]["struct_conn"]["pdbx_dist_value"] == "2.433"
    assert proof["sifts"]["residue"]["pdb"]["dbResNum"] == "148"
    assert proof["feature"]["ligand"]["id"] == "ChEBI:CHEBI:29101"
    candidate = provider.public_candidate(ref, pins_dir=tmp_path)
    evidence = candidate["grounding_evidence"]
    assert (
        candidate["trait_occurrence"]["source_evidence_id"]
        == evidence["evidence_id"]
        == compute_evidence_id(evidence)
    )
    assert "structure_id" not in evidence
    assert (
        evidence["provider_entry_sha256"]
        == hashlib.sha256((tmp_path / "manifest.json").read_bytes()).hexdigest()
    )
    assert (
        evidence["provider_kind"],
        evidence["mapping_method"],
        evidence["residue_positions"],
    ) == ("UNIPROT", "UNIPROT_FEATURE", [148])
    provider.verify_public_evidence(evidence, ref, pins_dir=tmp_path)


@pytest.mark.parametrize(
    "key,value",
    [
        ("uniprot_release", "2026_03"),
        ("sequence_version", 2),
        ("reviewed", False),
        ("protein_id", "UniProtKB:O00764-2"),
        ("taxon_id", "NCBITaxon:10090"),
    ],
)
def test_another_reference_is_rejected(key, value):
    with pytest.raises(ValueError, match="reference differs"):
        provider.public_evidence({**provider.public_reference(), key: value})


def test_alternate_residue_is_rejected_even_with_self_consistent_checksum():
    reference = provider.public_reference()
    seq = reference["sequence"]
    mutant = seq[:147] + "M" + seq[148:]
    with pytest.raises(ValueError, match="reference differs"):
        provider.public_candidate(
            {
                **reference,
                "sequence": mutant,
                "sequence_sha256": hashlib.sha256(mutant.encode()).hexdigest(),
            }
        )


@pytest.mark.parametrize(
    "key,value",
    [
        ("expected_residues", "M"),
        ("residue_positions", [148, 186]),
        ("provider_entry_sha256", "0" * 64),
        ("evidence_source", "wwPDB"),
        ("provider_source", "another/manifest.json"),
    ],
)
def test_changed_claim_fails_after_self_rehash(key, value):
    ref = provider.public_reference()
    evidence = {**provider.public_evidence(ref), key: value}
    evidence["evidence_id"] = compute_evidence_id(evidence)
    with pytest.raises(ValueError, match="differs"):
        provider.verify_public_evidence(evidence, ref)


@pytest.mark.parametrize("filename", ["manifest.json", "O00764.json.gz"])
def test_changed_public_pin_is_rejected(tmp_path, filename):
    import gzip

    for name in ("manifest.json", "O00764.json.gz"):
        shutil.copyfile(provider.PINS_DIR / name, tmp_path / name)
    path = tmp_path / filename
    raw = path.read_bytes()
    path.write_bytes(
        raw + b" " if filename == "manifest.json" else gzip.compress(gzip.decompress(raw) + b" ")
    )
    with pytest.raises(ValueError, match="digest mismatch"):
        provider.public_reference(pins_dir=tmp_path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "2"),
        ("auth_seq_id", "149"),
        ("pdbx_PDB_ins_code", "A"),
        ("type_symbol", "MG"),
        ("auth_asym_id", "B"),
        ("label_alt_id", "A"),
        ("Cartn_z", "0.0"),
    ],
)
def test_structural_replay_checks_native_identity_and_geometry(field, value):
    manifest = json.loads((provider.PINS_DIR / "manifest.json").read_bytes())
    manifest["wwpdb"]["atom_site"][1][field] = value
    with pytest.raises(ValueError):
        provider._verify_contact(manifest)


def test_sifts_identity_must_equal_the_observed_canonical_residue():
    original = json.loads((provider.PINS_DIR / "manifest.json").read_bytes())
    for key, field, value in (
        ("pdb", "dbResNum", "148A"),
        ("uniprot", "dbResName", "M"),
        ("uniprot", "dbAccessionId", "O00764-2"),
    ):
        changed = deepcopy(original)
        changed["sifts"]["residue"][key][field] = value
        with pytest.raises(ValueError, match="incorrect SIFTS residue"):
            provider._verify_contact(changed)
