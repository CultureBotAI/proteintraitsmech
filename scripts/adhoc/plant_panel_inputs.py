"""Read the frozen 2026_04 accession ledger for #1847, 2026-12-19.

Yield verified metadata rows to the selector and panel scanner. Keep this
module independent of the catalogue built from the selector's output.
"""

import csv
import hashlib
import io

MANIFEST = "17a564a73707b406ddd8f2abf37fc8a1285e8d3b6b477879a2adc29b29549457"
SWISS = "uniprot_sprot.fasta.gz"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def accession_rows(path, checksum):
    """Hash and parse the same snapshot, even if the source is replaced during a scan."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected regular result file: {path}")
    raw = path.read_bytes()
    if sha(raw) != checksum:
        raise ValueError("accession metadata digest mismatch")
    with io.TextIOWrapper(io.BytesIO(raw), encoding="ascii", newline="") as stream:
        yield from csv.DictReader(stream, delimiter="\t")


def swiss(row):
    return SWISS in row["source_files"].split(",")


def eligible(row):
    return (swiss(row) and row["database"] == "sp" and "-" not in row["protein_id"]
            and row["sequence_version"].isdigit() and int(row["sequence_version"]) > 0)
