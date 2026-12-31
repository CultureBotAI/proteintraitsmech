"""Regression tests for archived function replay (#2006, 2026-12-31)."""

import io
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import replay_archived_functions as archive  # noqa: E402


TOKEN = "ECO:0000269|PubMed:123"
TRAIT = "RHEA:10000"
DIR = {TRAIT: TRAIT, "RHEA:10001": TRAIT, "RHEA:10005": "RHEA:10004"}
REC = {"label": "a = b", "chemical_participants": [{"chebi": "CHEBI:1"}, {"chebi": "CHEBI:2"}],
       "mapped_xrefs": [{"object": "EC:1.2.3.4"}]}
BLOCK = b"""
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=a = b; Xref=Rhea:RHEA:10000, ChEBI:CHEBI:1, ChEBI:CHEBI:2;
CC         EC=1.2.3.4; Evidence={ECO:0000269|PubMed:123};
CC       PhysiologicalDirection=left-to-right; Xref=Rhea:RHEA:10001;
CC         Evidence={ECO:0000269|PubMed:234};"""
RAW = b"ID   EXAMPLE Reviewed; 3 AA.\nAC   P12345; Q12345;\nRX   PubMed=123;" + BLOCK


def verdict(raw=RAW, tid=TRAIT, tokens=(TOKEN,)):
    return archive.evidence(raw, tid, REC, tokens, DIR)


def test_only_one_exact_reaction_with_local_evidence():
    assert verdict() == "review_reaction"
    assert verdict(RAW + BLOCK) == "hold_ambiguous_reaction"
    assert verdict(tid="RHEA:10001") == "hold_nonmaster"
    assert verdict(tid="RHEA:10004") == "hold_nonmaster"
    assert verdict(tokens=["ECO:0000269|PubMed:234"]) == "hold_reference"


@pytest.mark.parametrize(("before", "after", "result"), [
    (b"RX   PubMed=123", b"RX   PubMed=234", "hold_reference"),
    (b"10001", b"10005", "hold_direction_conflict"),
    (b"a = b", b"a = c", "hold_equation"),
    (b"CHEBI:2", b"CHEBI:3", "hold_participants"),
    (b"1.2.3.4", b"1.2.3.5", "hold_ec"),
    (b"Reaction=", b"[Isoform 1]: Reaction=", "hold_reaction_scope"),
    (b"Rhea:RHEA:10000", b"Rhea:RHEA:10000, Rhea:RHEA:10004", "hold_reaction_scope"),
    (b"Evidence={ECO:0000269|PubMed:123};", b"", "hold_reaction_scope"),
    (b"0000269", b"0000250", "hold_reference"),
])
def test_reject_borrowed_or_conflicting_evidence(before, after, result):
    assert verdict(RAW.replace(before, after)) == result


def test_go_is_always_held_even_for_a_single_ida():
    line = b"\nDR   GO; GO:0000001; F:sample; IDA:TAIR."
    assert verdict(line, "GO:0000001") == "hold_go_qualifiers"
    for raw in (line * 2, line.replace(b"IDA", b"NOT|IDA"), line.replace(b"IDA", b"IEA"), b""):
        assert verdict(raw, "GO:0000001") == "hold_go_ambiguous"


def test_primary_canonical_identity():
    raw = RAW + b"\nDT   01-JAN-2020, sequence version 1.\nOX   NCBI_TaxID=3702;\nSQ   SEQUENCE\n     ACS"
    ref = dict(protein_id="UniProtKB:P12345", sequence="ACS", sequence_version=1,
               sequence_length=3, taxon_id="NCBITaxon:3702", sequence_sha256=archive.digest(b"ACS"),
               uniprot_release="2026_03", reviewed=True)
    fasta = ("ACS", 1)
    assert archive.reference(raw, fasta, ref) == ref
    for key, value in (("protein_id", "UniProtKB:Q12345"), ("taxon_id", "NCBITaxon:9606"),
                       ("sequence_version", 2), ("uniprot_release", "2026_04"), ("reviewed", False)):
        with pytest.raises(ValueError):
            archive.reference(raw, fasta, {**ref, key: value})
    for bad in (raw + b"\n//", raw.replace(b"RX   ", b"DE   Flags: Fragment;\nRX   ")):
        with pytest.raises(ValueError):
            archive.reference(bad, fasta, ref)
    with pytest.raises(ValueError):
        archive.reference(raw, ("ASS", 1), ref)


def test_exact_receipt_comparison_including_decisions(tmp_path):
    path = tmp_path / "sample"
    data = archive.encode({"candidate": "a", "hold": True})
    path.write_bytes(data)
    archive.same(path, data)
    for changed in (data.replace(b"true", b"1"), data.replace(b'"a"', b'"b"'), data + data):
        path.write_bytes(changed)
        with pytest.raises(ValueError, match="replay"):
            archive.same(path, data)


@pytest.mark.parametrize("members", [("a", "b"), ("a",), ("a", "a", "b")])
def test_archive_chain(tmp_path, monkeypatch, members):
    path, receipt = tmp_path / "release.tar.gz", tmp_path / "receipt"
    with tarfile.open(path, "w:gz") as tar:
        for name in members:
            info = tarfile.TarInfo(name)
            info.size = 1
            tar.addfile(info, io.BytesIO(name.encode()))
    pin = archive.digest(path.read_bytes())
    receipt.write_bytes(archive.encode(dict(requested_url="url", resolved_url="url", sha256=pin,
                                            bytes=path.stat().st_size)))
    source = dict(url="url", receipt_sha256=archive.digest(receipt.read_bytes()), archive_sha256=pin,
                  bytes=path.stat().st_size, members={k: archive.digest(k.encode()) for k in "ab"})
    monkeypatch.setattr(archive, "SOURCE", source)
    if members == ("a", "b"):
        assert archive.verify_archive(path, receipt) == source
        receipt.write_bytes(b"{}")
        with pytest.raises(ValueError, match="receipt"):
            archive.verify_archive(path, receipt)
    else:
        with pytest.raises(ValueError, match="member"):
            archive.verify_archive(path, receipt)
