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
import fetch_pdxk_native_receipts as native  # noqa: E402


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
        [("null", "MET", "M"), ("18", "ASP", "D"), ("28B", "THR", "T"), ("38", "THR", "T")], 1
    ):
        residue = ET.SubElement(
            root,
            NAMESPACE + "residue",
            dbSource="PDBe",
            dbCoordSys="PDBe",
            dbResNum=str(index),
            dbResName=residue_name,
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


@pytest.fixture
def archived_sifts(tmp_path, monkeypatch, source):
    # Place the public Thr148 control explicitly in the scientific comparison fixture.
    thr148 = source.findall(NAMESPACE + "residue")[-1]
    for row in (thr148, *thr148):
        row.set("dbResNum", "148")
    archive = tmp_path / "historical capture"
    raw = gzip.compress(ET.tostring(source), mtime=0)
    archive.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(native, "HISTORICAL_SIFTS", archive)
    monkeypatch.setattr(native, "SIFTS_SHA256", digest)
    monkeypatch.setattr(native, "SOURCES", {"4en4.xml.gz": (digest, (native.SIFTS_URLS[0],))})
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    return archive


@pytest.mark.parametrize("rolled", [False, True])
def test_provider_exact_bytes_or_all_residues_corroborated(
    tmp_path, monkeypatch, source, archived_sifts, rolled
):
    original = archived_sifts.read_bytes()
    if rolled:
        source.set("date", "2026-12-06")
        source.find(NAMESPACE + "listDB")[0].set("dbVersion", "49.26")
        # XML element order changes do not alter PDB/UniProt residue assignments.
        source.append(source.findall(NAMESPACE + "residue")[0])
        source.remove(source.findall(NAMESPACE + "residue")[0])
        live = gzip.compress(ET.tostring(source), mtime=0)
        assert live != original
    else:
        live = original
        archived_sifts.unlink()
    requests = []

    def download(url, wire):
        requests.append(url)
        wire.write_bytes(live)

    monkeypatch.setattr(native, "_download", download)
    destination = tmp_path / "verified"
    assert native.fetch_native_receipts(destination) == (
        native.SIFTS_CORROBORATED if rolled else native.SIFTS_EXACT
    )
    assert requests == [native.SIFTS_URLS[0]]
    assert (destination / "4en4.xml.gz").read_bytes() == original


@pytest.mark.parametrize(
    "change,category",
    [
        ("absent-provider", "timeout"),
        ("corrupt-provider", "archive"),
        ("oversized-xml", "size-limit"),
        ("missing-original", "historical-capture"),
        ("bad-original", "historical-capture"),
        ("other-host", "checksum"),
        ("other-file", "checksum"),
        ("accession", "mapping-changed"),
        ("pdbe-thr148-name", "mapping-changed"),
        ("insertion", "mapping-changed"),
        ("observation", "mapping-changed"),
        ("duplicate", "mapping-changed"),
        ("missing-residue", "mapping-changed"),
        ("other-chain", "mapping-changed"),
    ],
)
def test_rolled_sifts_requires_original_and_matching_live_entry(
    tmp_path, monkeypatch, source, archived_sifts, change, category
):
    source.set("date", "2026-12-06")
    residue = source.findall(NAMESPACE + "residue")[0]
    if change == "missing-original":
        archived_sifts.unlink()
    elif change == "bad-original":
        archived_sifts.write_bytes(b"changed")
    elif change == "accession":
        residue[1].set("dbAccessionId", "P12345")
    elif change == "pdbe-thr148-name":
        thr148 = source.find(f"{NAMESPACE}residue[@dbResNum='148']")
        assert thr148.get("dbResName") == "THR"
        thr148.set("dbResName", "SER")
    elif change == "insertion":
        source.findall(NAMESPACE + "residue")[2][0].set("dbResNum", "28C")
    elif change == "observation":
        ET.SubElement(
            residue, NAMESPACE + "residueDetail", dbSource="PDBe", property="Annotation"
        ).text = "Not_Observed"
    elif change == "duplicate":
        source.append(residue)
    elif change == "missing-residue":
        source.remove(residue)
    elif change == "other-chain":
        residue[0].set("dbChainId", "B")
    elif change == "other-host":
        monkeypatch.setattr(
            native,
            "SOURCES",
            {"4en4.xml.gz": (native.SIFTS_SHA256, ("https://example.test/4en4.xml.gz",))},
        )
    elif change == "other-file":
        monkeypatch.setattr(
            native, "SOURCES", {"4EN4.cif": (native.SIFTS_SHA256, (native.SIFTS_URLS[0],))}
        )

    def download(url, wire):
        if change == "absent-provider":
            raise native.ReceiptFetchError("timeout")
        if change == "corrupt-provider":
            wire.write_bytes(b"not a compressed SIFTS response")
        elif change == "oversized-xml":
            wire.write_bytes(gzip.compress(b"x" * (native.MAX_BYTES + 1)))
        else:
            wire.write_bytes(gzip.compress(ET.tostring(source), mtime=0))

    monkeypatch.setattr(native, "_download", download)
    destination = tmp_path / "verified"
    with pytest.raises(native.ReceiptFetchError) as failure:
        native.fetch_native_receipts(destination)
    assert failure.value.category == category
    assert not destination.exists()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
@pytest.mark.parametrize(
    "declaration", ["<!DOCTYPE entry>", '<!DOCTYPE entry [<!ENTITY note "test">]>']
)
def test_network_sifts_parser_rejects_benign_doctype_and_unused_entity(
    archived_sifts, source, encoding, declaration
):
    source.set("date", "2026-12-06")
    xml = ET.tostring(source, encoding="unicode")
    header = f'<?xml version="1.0" encoding="{encoding}"?>'
    plain = gzip.compress((header + xml).encode(encoding))
    assert native._corroborated_sifts(plain, archived_sifts) == archived_sifts.read_bytes()
    declared = gzip.compress((header + declaration + xml).encode(encoding))
    with pytest.raises(native.ReceiptFetchError, match="archive"):
        native._corroborated_sifts(declared, archived_sifts)


REFERENCE = {
    "protein_id": "UniProtKB:O00764",
    "sequence": "MDTT",
    "sequence_length": 4,
    "sequence_sha256": hashlib.sha256(b"MDTT").hexdigest(),
    "uniprot_release": "2026_03",
}
DONORS = [("A", 18, None, "D"), ("A", 28, None, "T"), ("A", 38, None, "T")]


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
        "author_residue_number": 28,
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
        donors[1] = ("B", 28, None, "T")
    elif change == "ambiguous_insertion":
        residues[0][0].set("dbResNum", "28")
    elif change == "wrong_insertion":
        donors[1] = ("A", 28, "", "T")
    elif change == "missing":
        donors[1] = ("A", 29, None, "T")
    elif change == "duplicate":
        donors.append(donors[1])
    elif change == "identity":
        donors[1] = ("A", 28, None, "M")
    elif change == "unobserved":
        ET.SubElement(
            residues[2], NAMESPACE + "residueDetail", dbSource="PDBe", property="Annotation"
        ).text = "Not_Observed"
    with pytest.raises(ValueError, match=reason):
        replay(tmp_path, monkeypatch, source, donors, reference, digest)
