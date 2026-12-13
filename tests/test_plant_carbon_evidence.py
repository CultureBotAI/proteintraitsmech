"""Strict file-reading checks for the independent #1603 plant-carbon verifier."""

import gzip
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
from verify_plant_carbon_evidence import canonical_fasta, dat_entries  # noqa: E402


def test_consume_only_primary_accession_and_keep_native_stanza(tmp_path):
    stanza = b"ID   PLANT Reviewed;\nAC   P00001; P00002;\nAC   P00003;\n//\n"
    other = b"ID   OTHER Reviewed;\nAC   P00004;\n//\n"
    dat = tmp_path / "release.dat.gz"
    dat.write_bytes(gzip.compress(stanza + other))
    requested = {"UniProtKB:P00001", "UniProtKB:P00002", "UniProtKB:P00003"}
    assert dat_entries(dat, requested) == {"UniProtKB:P00001": stanza}
    dat.write_bytes(gzip.compress(stanza + other + stanza))
    with pytest.raises(ValueError, match="ambiguous primary"):
        dat_entries(dat, requested)


def test_fasta_checks_full_canonical_sequence_taxon_and_version(tmp_path):
    first = b">sp|P00001|LIGHT_ARATH plant protein OS=Arabidopsis thaliana OX=3702 SV=2\nMA\nPQ\n"
    other = b">sp|P00002|OTHER example OX=1234 SV=3\nVLM\n"
    fasta = tmp_path / "release.fasta.gz"
    fasta.write_bytes(gzip.compress(first + other))
    assert canonical_fasta(fasta, {"UniProtKB:P00001"}) == {"UniProtKB:P00001": ("MAPQ", 2)}
    with pytest.raises(ValueError, match="taxonomy"):
        canonical_fasta(fasta, {"UniProtKB:P00002"})
    fasta.write_bytes(gzip.compress(first + first))
    with pytest.raises(ValueError, match="nonunique"):
        canonical_fasta(fasta, {"UniProtKB:P00001"})
