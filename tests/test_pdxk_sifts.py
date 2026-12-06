"""Author-coordinate mapping for the bounded 4EN4 site, using synthetic XML."""

import gzip
import hashlib
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_ecod_sifts_candidates import DC_NAMESPACE, NAMESPACE, RDF_NAMESPACE  # noqa: E402
import pdxk_sifts  # noqa: E402


@pytest.fixture
def source():
    root = ET.Element(
        NAMESPACE + "entry",
        dbSource="PDBe",
        dbCoordSys="PDBe",
        dbAccessionId="4en4",
        date="2026-11-30",
    )
    versions = ET.SubElement(root, NAMESPACE + "listDB")
    ET.SubElement(versions, NAMESPACE + "db", dbSource="PDB", dbVersion="48.26")
    ET.SubElement(versions, NAMESPACE + "db", dbSource="UniProt", dbVersion="2026.04")
    ET.SubElement(
        root, DC_NAMESPACE + "rights", {RDF_NAMESPACE + "resource": "http://pdbe.org/sifts"}
    ).text = "fixture rights"
    for index, (author, residue_name, aa) in enumerate(
        [("null", "MET", "M"), ("118", "ASP", "D"), ("148B", "THR", "T"), ("186", "THR", "T")], 1
    ):
        residue = ET.SubElement(
            root, NAMESPACE + "residue", dbSource="PDBe", dbCoordSys="PDBe", dbResNum=str(index)
        )
        ET.SubElement(
            residue,
            NAMESPACE + "crossRefDb",
            dbSource="PDB",
            dbCoordSys="PDBresnum",
            dbAccessionId="4en4",
            dbChainId="A",
            dbResNum=author,
            dbResName=residue_name,
        )
        ET.SubElement(
            residue,
            NAMESPACE + "crossRefDb",
            dbSource="UniProt",
            dbCoordSys="UniProt",
            dbAccessionId="O00764",
            dbResNum=str(index),
            dbResName=aa,
        )
    return root


REFERENCE = {
    "protein_id": "UniProtKB:O00764",
    "sequence": "MDTT",
    "sequence_length": 4,
    "sequence_sha256": hashlib.sha256(b"MDTT").hexdigest(),
    "uniprot_release": "2026_03",
}
DONORS = [("A", 118, None, "D"), ("A", 148, None, "T"), ("A", 186, None, "T")]


def replay(tmp_path, monkeypatch, root, donors=DONORS, reference=REFERENCE, expected_sha256=None):
    raw = gzip.compress(ET.tostring(root), mtime=0)
    path = tmp_path / "4en4.xml.gz"
    path.write_bytes(raw)
    monkeypatch.setattr(
        pdxk_sifts, "SIFTS_SHA256", expected_sha256 or hashlib.sha256(raw).hexdigest()
    )
    return pdxk_sifts.map_protein_donors(path, reference, donors)


def test_full_chain_and_author_insertions_are_checked_across_releases(
    tmp_path, monkeypatch, source
):
    result = replay(tmp_path, monkeypatch, source)
    assert result["mapping_completeness"] == "COMPLETE"
    assert result["source_residue_count"] == result["mapped_residue_count"] == 3
    assert result["residue_positions"] == [2, 3, 4]
    assert result["expected_residues"] == "DTT"
    assert result["sifts_sequence_length"] == 4
    assert result["sequence_sha256"] == REFERENCE["sequence_sha256"]
    snapshot = result["sifts_snapshot"]
    assert snapshot["url"] == "https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz"
    assert snapshot["request_method"] == "GET"
    assert snapshot["sifts_entry_date"] == "2026-11-30"
    assert snapshot["pdb_version"] == "48.26"
    assert snapshot["sifts_uniprot_version"] == "2026.04"
    assert result["protein_reference_release"] == "2026_03"
    assert result["mapped_residues"][1] == {
        "chain_id": "A",
        "author_residue_number": 148,
        "author_insertion_code": "B",
        "pdbe_sequence_position": 3,
        "pdb_amino_acid": "T",
        "source_amino_acid": "T",
        "uniprot_amino_acid": "T",
        "uniprot_position": 3,
        "protein_id": "UniProtKB:O00764",
    }


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("hash", "digest mismatch"),
        ("reference", "sequence differs"),
        ("registry_digest", "checksum"),
        ("accession", "wrong-accession"),
        ("chain", "unexpected donor chain"),
        ("ambiguous_insertion", "missing or ambiguous"),
        ("wrong_insertion", "missing or ambiguous"),
        ("missing", "missing or ambiguous"),
        ("duplicate", "distinct protein donor"),
        ("identity", "mismatched SIFTS donor"),
        ("unobserved", "unobserved"),
    ],
)
def test_no_complete_receipt_for_uncertain_inputs(tmp_path, monkeypatch, source, change, reason):
    donors = list(DONORS)
    reference = dict(REFERENCE)
    digest = None
    residues = source.findall(NAMESPACE + "residue")
    if change == "hash":
        digest = "0" * 64
    elif change == "reference":
        reference.update(sequence="ADTT", sequence_sha256=hashlib.sha256(b"ADTT").hexdigest())
    elif change == "registry_digest":
        reference["sequence_sha256"] = "0" * 64
    elif change == "accession":
        residues[2][1].set("dbAccessionId", "O00764-2")
    elif change == "chain":
        donors[1] = ("B", 148, None, "T")
    elif change == "ambiguous_insertion":
        residues[0][0].set("dbResNum", "148")
    elif change == "wrong_insertion":
        donors[1] = ("A", 148, "", "T")
    elif change == "missing":
        donors[1] = ("A", 149, None, "T")
    elif change == "duplicate":
        donors.append(donors[1])
    elif change == "identity":
        donors[1] = ("A", 148, None, "M")
    elif change == "unobserved":
        ET.SubElement(
            residues[2], NAMESPACE + "residueDetail", dbSource="PDBe", property="Annotation"
        ).text = "Not_Observed"
    with pytest.raises(ValueError, match=reason):
        replay(tmp_path, monkeypatch, source, donors, reference, digest)
