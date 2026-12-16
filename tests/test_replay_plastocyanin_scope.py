"""Check the 1PLC chain and capture boundary for the 2026-12-15 SCOPe pilot."""

from dataclasses import replace
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import replay_plastocyanin_scope as pilot  # noqa: E402
from build_ecod_sifts_candidates import NativePosition, SiftsEntry, SiftsResidue  # noqa: E402


def example():
    rows = tuple(SiftsResidue("A", i, NativePosition(i), "V", "P00299", i + 69, "V") for i in range(1, 100))
    return SiftsEntry("1plc", "2026-12-06", "2026_04", "2026.04", "0" * 64, "test", "", rows, "49.26")


@pytest.mark.parametrize("change", [
    {"chain": "B"}, {"uniprot_accession": "Q42496"}, {"native": NativePosition(1, "A")},
    {"uniprot_position": 69}, {"pdbe_position": 2}, {"ambiguous": True}, {"not_observed": True},
    {"pdb_amino_acid": "S"}, {"uniprot_amino_acid": "S"},
])
def test_each_residue_binds_observed_author_and_precursor_coordinates(change):
    entry = example()
    sequence = "T" * 69 + "V" * 99
    pilot.check_chain(entry, sequence)
    changed = (replace(entry.residues[0], **change), *entry.residues[1:])
    with pytest.raises(ValueError, match="unexpected residue"):
        pilot.check_chain(replace(entry, residues=changed), sequence)


def test_reject_partial_chain_or_different_release():
    entry = example()
    for altered in (replace(entry, residues=entry.residues[:-1]), replace(entry, uniprot_release="2026_03")):
        with pytest.raises(ValueError, match="archived"):
            pilot.check_chain(altered, "V" * 168)


def test_changed_capture_rejected_before_reference_extraction(tmp_path):
    (tmp_path / "P00299.headers").write_bytes(b"HTTP/2 200\r\nx-uniprot-release: 2026_04\r\n")
    with pytest.raises(ValueError, match="capture digest"):
        pilot.protein_reference(tmp_path)
