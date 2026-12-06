"""The single-site registry must replay its pinned evidence on every load."""

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import pdxk_sifts as provider  # noqa: E402
import stage_pdxk_site_canary as stage  # noqa: E402
from build_ecod_sifts_candidates import canonical_json  # noqa: E402


def write_mapping(path, *rows):
    path.write_text("".join(canonical_json(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def registry(tmp_path, monkeypatch):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    source = evidence_dir / "synthetic.json"
    source.write_text(
        json.dumps(
            {
                "site_id": "4en4_2",
                "metal_shells": [
                    {
                        "symbol": "Na",
                        "metal_atom_number": 50,
                        "protein_donors": [
                            {"atom": "O", "atom_number": 10, "distance_angstrom": 2.5}
                        ],
                    }
                ],
            }
        )
    )
    source_digest = hashlib.sha256(source.read_bytes()).hexdigest()

    def build_fixture(directory, reference):
        raw = (directory / source.name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != source_digest:
            raise ValueError("synthetic source digest mismatch")
        row = {
            "kind": "metalpdb_pdxk_sifts_mapping",
            "protein_id": reference["protein_id"],
            "metalpdb_site": json.loads(raw),
        }
        row["mapping_id"] = "metalpdb-sifts-mapping:" + provider.mapping_entry_sha256(row)
        return row

    reference = {"protein_id": "UniProtKB:O00764"}
    monkeypatch.setattr(provider, "read_reference", lambda: reference)
    monkeypatch.setattr(provider, "build_mapping", build_fixture)
    path = tmp_path / "mapping.jsonl"
    (tmp_path / "inputs.json").write_text(json.dumps({"evidence_dir": str(evidence_dir)}))
    row = build_fixture(evidence_dir, reference)
    write_mapping(path, row)
    return path, row, source


def test_registry_replays_one_row(registry):
    path, row, _ = registry
    assert provider.load_mapping_registry(path) == {row["mapping_id"]: row}


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("metal_atom_number", 51),
        ("atom", "OG1"),
        ("atom_number", 11),
        ("distance_angstrom", 2.6),
    ],
)
def test_rehashed_metal_or_contact_forgery_is_rejected(registry, field, change):
    path, row, _ = registry
    shell = row["metalpdb_site"]["metal_shells"][0]
    target = shell if field == "metal_atom_number" else shell["protein_donors"][0]
    target[field] = change
    # Even an internally consistent replacement ID must fail comparison with the raw evidence.
    row["mapping_id"] = "metalpdb-sifts-mapping:" + provider.mapping_entry_sha256(row)
    write_mapping(path, row)
    with pytest.raises(ValueError):
        provider.load_mapping_registry(path)


def test_registry_disallows_a_second_row(registry):
    path, row, _ = registry
    write_mapping(path, row, row)
    with pytest.raises(ValueError):
        provider.load_mapping_registry(path)


@pytest.mark.parametrize(
    "failure",
    [
        "absent locator",
        "changed locator",
        "malformed locator",
        "absent source",
        "changed source",
    ],
)
def test_registry_requires_replayable_inputs(registry, failure):
    path, _, source = registry
    locator = path.with_name("inputs.json")
    if failure == "absent locator":
        locator.unlink()
    elif failure == "changed locator":
        locator.write_text(json.dumps({"evidence_dir": str(path.parent / "other-evidence")}))
    elif failure == "malformed locator":
        locator.write_text(json.dumps({"evidence_dir": None}))
    elif failure == "absent source":
        source.unlink()
    else:
        source.write_bytes(source.read_bytes() + b" ")
    with pytest.raises((ValueError, OSError)):
        provider.load_mapping_registry(path)


@pytest.mark.skipif(not os.environ.get("PDXK_EVIDENCE_DIR"), reason="private PDXK inputs required")
def test_current_source_replay_and_complete_metal_shells(tmp_path):
    directory = Path(os.environ["PDXK_EVIDENCE_DIR"]).resolve()
    reference = provider.read_reference()
    mapping = provider.build_mapping(directory, reference)
    assert mapping["uniprot_release"] == mapping["sifts_uniprot_release"] == "2026_04"
    assert mapping["sifts_entry_date"] == "2026-11-30"
    assert mapping["sifts_snapshot"]["pdb_version"] == "48.26"
    assert mapping["metalpdb_release"] == "2026-09-16"
    assert mapping["structure_id"] == "PDB:4en4"
    assert (
        mapping["sequence_sha256"]
        == "6fad4e956cc75febf127e2928d5feeb27cb236713cbd2355d98510fc96af235b"
    )
    assert mapping["source_residue_count"] == mapping["mapped_residue_count"] == 3
    assert [
        (
            r["chain_id"],
            r["author_residue_number"],
            r["author_insertion_code"],
            r["pdb_amino_acid"],
            r["protein_id"],
            r["uniprot_position"],
            r["uniprot_amino_acid"],
        )
        for r in mapping["mapped_residues"]
    ] == [
        ("A", 118, "", "D", "UniProtKB:O00764", 118, "D"),
        ("A", 148, "", "T", "UniProtKB:O00764", 148, "T"),
        ("A", 186, "", "T", "UniProtKB:O00764", 186, "T"),
    ]
    site = mapping["metalpdb_site"]
    assert site["site_id"] == "4en4_2"
    assert {
        s["symbol"]: (s["metal_residue_number"], s["metal_atom_number"], s["coordination_number"])
        for s in site["metal_shells"]
    } == {"Mg": (401, 4893, 6), "Na": (402, 4894, 5)}
    assert {
        s["symbol"]: {
            (d["author_number"], d["atom"], d["atom_number"], d["distance_angstrom"])
            for d in s["protein_donors"]
        }
        for s in site["metal_shells"]
    } == {
        "Mg": {(118, "OD2", 933, 2.2925398)},
        "Na": {(148, "O", 1169, 2.43306), (186, "OG1", 1468, 2.7114058)},
    }
    assert {
        s["symbol"]: sorted(d["residue"] for d in s["nonprotein_donors"])
        for s in site["metal_shells"]
    } == {"Mg": ["ATP", "ATP", "HOH", "HOH", "MPD"], "Na": ["ATP", "ATP", "HOH"]}

    path = tmp_path / "mapping.jsonl"
    path.with_name("inputs.json").write_text(json.dumps({"evidence_dir": str(directory)}))
    write_mapping(path, mapping)
    before = path.read_bytes()
    assert provider.load_mapping_registry(path) == {mapping["mapping_id"]: mapping}
    assert path.read_bytes() == before

    candidate = stage.propose(mapping, path, reference)
    crosswalk = stage.crosswalk(directory, reference, mapping, candidate)
    assert crosswalk["dismech_variant"]["pointer"] == "/genetic/0/variants/4"
    assert crosswalk["identity"]["protein_hgvs"] == "p.Thr148Met"
    assert crosswalk["identity"]["gene_id"] == "HGNC:8819"
    assert crosswalk["mapped_variant_residue"] == mapping["mapped_residues"][1]
    assert crosswalk["reference_contact"] == {
        "metal": "Na",
        "metal_atom_number": 4894,
        "metal_residue_number": 402,
        "donor": {
            "chain": "A",
            "author_number": 148,
            "residue": "THR",
            "atom": "O",
            "atom_number": 1169,
            "element": "O",
            "distance_angstrom": 2.43306,
        },
    }
    feature = crosswalk["uniprot_binding_feature"]
    assert feature["pointer"] == "/features/9"
    assert feature["ligand"] == {"id": "ChEBI:CHEBI:29101", "name": "Na(+)"}
    assert {"evidenceCode": "ECO:0007744", "id": "4EN4", "source": "PDB"} in feature["evidences"]
    assert crosswalk["mapping_id"] == candidate["sifts_mapping_id"] == mapping["mapping_id"]
    assert crosswalk["candidate_id"] == candidate["candidate_id"]
    assert crosswalk["proposed_evidence_id"] == candidate["grounding_evidence"]["evidence_id"]


def test_incomplete_run_cannot_retain_a_previous_disposition(tmp_path, monkeypatch):
    work = tmp_path / "stage"
    work.mkdir()
    marker = work / "disposition.json"
    marker.write_text('{"qualification_status":"REJECTED"}')
    monkeypatch.setattr(stage, "STAGE", work)
    monkeypatch.setattr(stage, "read_reference", lambda: {})
    monkeypatch.setattr(stage, "build_mapping", lambda *args: {})
    monkeypatch.setattr(stage, "propose", lambda *args: {})
    monkeypatch.setattr(stage, "crosswalk", lambda *args: {})

    def changed_receipt(*args, **kwargs):
        raise ValueError("changed fetch generation")

    monkeypatch.setattr(stage, "resolve", changed_receipt)
    assert stage.main(["--evidence-dir", str(tmp_path), "--apply"]) == 2
    assert not marker.exists()
