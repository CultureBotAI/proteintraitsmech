"""Test the #1569 plant cohort's one-pass source matching on synthetic, pinned files."""

from collections import Counter
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import plant_registry_source_index as index  # noqa: E402


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


PID = "UniProtKB:P56775"
SECONDARY = "UniProtKB:P10001"
REFERENCE = {
    "protein_id": PID, "protein_label": "Example plant protein", "reviewed": True,
    "sequence": "MAA", "sequence_length": 3, "sequence_sha256": sha(b"MAA"),
    "sequence_version": 1, "taxon_id": "NCBITaxon:3702", "taxon_label": "Arabidopsis thaliana",
    "uniprot_release": "2026_03",
}
PROFILE = {"accession": PID, "traits": ["InterPro:IPR036099"]}
DAT = b"""ID   PLANT_ARATH             Reviewed;         3 AA.
AC   P56775;
AC   P10001;
DT   23-MAR-2000, sequence version 1.
DE   RecName: Full=Example plant protein;
OX   NCBI_TaxID=3702;
DR   InterPro; IPR036099; Plant;
SQ   SEQUENCE   3 AA;  100 MW;  TEST CRC64;
     MAA
//
"""


def write_sources(directory, monkeypatch, *, references=(REFERENCE,), profiles=(PROFILE,), dat=DAT):
    profile_file = directory / "profiles.jsonl"
    dat_file = directory / "release.dat.gz"
    registry_file = directory / "registry.jsonl"
    for path, records, pin in ((profile_file, profiles, "PROFILE_HASH"),
                               (registry_file, references, "REGISTRY_HASH")):
        raw = b"".join((json.dumps(row) + "\n").encode() for row in records)
        path.write_bytes(raw)
        monkeypatch.setattr(index, pin, sha(raw))
    compressed = gzip.compress(dat)
    dat_file.write_bytes(compressed)
    monkeypatch.setattr(index, "DAT_HASH", sha(compressed))
    return profile_file, dat_file, registry_file


def test_index_full_evidence_in_one_pass(tmp_path, monkeypatch):
    sibling = dict(REFERENCE, protein_id="UniProtKB:P10002", taxon_id="NCBITaxon:4577")
    paths = write_sources(tmp_path, monkeypatch, references=(sibling, REFERENCE))
    expected_profile = sha(paths[0].read_bytes())
    expected_registry = sha(paths[2].read_bytes().splitlines(keepends=True)[1])
    opens = Counter()
    original_open = Path.open

    def counted(path, *args, **kwargs):
        opens[path] += 1
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counted)
    sources, siblings = index.load_sources(
        [PID, SECONDARY, "UniProtKB:P10003"], *paths,
        other_registry_ids=[sibling["protein_id"], PID, "UniProtKB:P10004"],
    )
    assert opens == {path: 1 for path in paths}
    source = sources[PID]
    assert source.reference == REFERENCE
    assert source.profile == PROFILE
    assert source.entry.family_curies == ["InterPro:IPR036099"]
    assert (source.profile_line, source.registry_line) == (1, 2)
    assert (source.profile_row_sha256, source.registry_row_sha256) == (expected_profile, expected_registry)
    assert source.dat_row_sha256 == sha(DAT)
    assert source.version_date == date(2000, 3, 23)
    assert "secondary-only" in sources[SECONDARY]
    assert "primary accession absent" in sources["UniProtKB:P10003"]
    assert siblings == {sibling["protein_id"]: sibling, PID: REFERENCE}


@pytest.mark.parametrize(("options", "reason"), [
    ({"references": ()}, "missing registry"),
    ({"profiles": ()}, "missing original profile"),
    ({"profiles": (PROFILE, PROFILE)}, "duplicate accession"),
    ({"references": (REFERENCE, REFERENCE)}, "duplicate protein_id"),
    ({"dat": DAT + DAT}, "ambiguous accession"),
    ({"dat": DAT.replace(b"MAR-2000", b"MAR-2030")}, "date after release"),
    ({"dat": DAT.replace(b"MAR-2000", b"XYZ-2000")}, "invalid sequence version date"),
    ({"dat": DAT.replace(b"version 1.", b"version 2.")}, "sequence version mismatch"),
    ({"dat": DAT.replace(b"NCBI_TaxID=3702", b"NCBI_TaxID=4577")}, "Swiss-Prot DAT disagree"),
    ({"dat": DAT.replace(b"     MAA", b"     MAG")}, "Swiss-Prot DAT disagree"),
    ({"references": (dict(REFERENCE, sequence_sha256="0" * 64),)}, "invalid registry"),
])
def test_hold_individual_source_exceptions(tmp_path, monkeypatch, options, reason):
    paths = write_sources(tmp_path, monkeypatch, **options)
    sources, _ = index.load_sources([PID], *paths)
    assert reason in sources[PID]


@pytest.mark.parametrize("pin", ["PROFILE_HASH", "DAT_HASH", "REGISTRY_HASH"])
def test_full_input_pin_failure_aborts(tmp_path, monkeypatch, pin):
    paths = write_sources(tmp_path, monkeypatch)
    monkeypatch.setattr(index, pin, "0" * 64)
    with pytest.raises(ValueError, match="input checksum"):
        index.load_sources([PID], *paths)


@pytest.mark.parametrize("references", [
    (REFERENCE, REFERENCE),
    (dict(REFERENCE, sequence_sha256="0" * 64),),
])
def test_ambiguous_or_invalid_siblings_cannot_count_as_sequence_backed(tmp_path, monkeypatch, references):
    paths = write_sources(tmp_path, monkeypatch, references=references)
    with pytest.raises(ValueError, match="sibling registry reference"):
        index.load_sources([SECONDARY], *paths, other_registry_ids=[PID])


@pytest.mark.parametrize(("bad_rows", "reason"), [
    ((REFERENCE, REFERENCE), "duplicate protein_id"),
    ((dict(REFERENCE, sequence_sha256="0" * 64),), "invalid registry"),
])
def test_bad_target_also_requested_as_sibling_is_a_local_hold(tmp_path, monkeypatch, bad_rows, reason):
    good = "UniProtKB:P10002"
    second_dat = DAT.replace(b"P56775", b"P10002").replace(b"P10001", b"P10003")
    paths = write_sources(tmp_path, monkeypatch,
                          references=(*bad_rows, dict(REFERENCE, protein_id=good)),
                          profiles=(PROFILE, dict(PROFILE, accession=good)), dat=DAT + second_dat)
    sources, siblings = index.load_sources([PID, good], *paths, other_registry_ids=[PID, good])
    assert reason in sources[PID]
    assert isinstance(sources[good], index.Source)
    assert siblings == {good: sources[good].reference}
