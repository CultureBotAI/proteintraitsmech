"""Index the frozen Swiss-Prot and PTM rows used by the #1569 plant cohort (2026-12-12).

Inputs are a canonical accession set, the original profile JSONL, Swiss-Prot 2026_03
DAT.gz and tracked protein registry. Return one source bundle or hold reason per
requested accession. Only the selected rows are retained in memory.
"""

from dataclasses import dataclass
from datetime import date, datetime
import gzip
import hashlib
import json
from pathlib import Path
import re

from verify_plant_sequence_links import DAT_HASH, PROFILE_HASH, RELEASE_DATE, require
from seed_uniprot import UniProtEntry, parse_flatfile
from validate_uniprot_grounding import validate_protein_reference

REGISTRY_HASH = "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db"
AC_BLOCK = re.compile(rb"^AC   ([^\n]*(?:\nAC   [^\n]*)*)", re.M)
END_RECORD = b"\n//\n"


@dataclass(frozen=True)
class Source:
    reference: dict
    profile: dict
    entry: UniProtEntry
    version_date: date
    profile_row_sha256: str
    registry_row_sha256: str
    dat_row_sha256: str
    profile_line: int
    registry_line: int


def _index_jsonl(path, key, proteins, expected):
    rows = {}
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            digest.update(line)
            row = json.loads(line)
            protein = row[key]
            if protein in proteins:
                rows[protein] = (f"duplicate {key} in {path.name}" if protein in rows else
                                 (row, number, hashlib.sha256(line).hexdigest()))
    require(digest.hexdigest() == expected, f"unexpected input checksum for {path.name}")
    return rows


class _DigestReader:
    """Hash the same compressed bytes that the sequential gzip reader consumes."""

    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size=-1):
        data = self.stream.read(size)
        self.digest.update(data)
        return data


def _index_dat(path, proteins):
    requested = {protein.removeprefix("UniProtKB:").encode("ascii"): protein for protein in proteins}
    entries = {}
    with path.open("rb") as stream:
        source = _DigestReader(stream)
        with gzip.GzipFile(fileobj=source, mode="rb") as dat:
            pending = b""
            for block in iter(lambda: dat.read(1024 * 1024), b""):
                *complete, pending = (pending + block).split(END_RECORD)
                for raw in complete:
                    match = AC_BLOCK.search(raw)
                    require(match is not None, "Swiss-Prot record has no accession lines")
                    accessions = match[1].replace(b"\nAC   ", b" ").replace(b";", b" ").split()
                    for accession in requested.keys() & accessions:
                        protein = requested[accession]
                        if protein in entries:
                            entries[protein] = "ambiguous accession across Swiss-Prot entries"
                        elif accession != accessions[0]:
                            entries[protein] = "secondary-only Swiss-Prot accession"
                        else:
                            entries[protein] = raw
            require(not pending, "unterminated Swiss-Prot record")
        require(source.digest.hexdigest() == DAT_HASH, f"unexpected input checksum for {path.name}")
    return entries


def _resolve(protein, reference_row, profile_row, dat_row, *, taxon="NCBITaxon:3702"):
    """Keep the historical plant default. Other cohorts must name the expected taxon."""
    for row in (dat_row, profile_row, reference_row):
        if isinstance(row, str):
            return row
    reference, registry_line, registry_hash = reference_row
    profile, profile_line, profile_hash = profile_row
    raw = dat_row.decode("utf-8")
    entry, = parse_flatfile(raw)
    if (entry.accession != protein.removeprefix("UniProtKB:") or "Reviewed;" not in raw.splitlines()[0]
            or reference["uniprot_release"] != "2026_03" or reference["reviewed"] is not True
            or reference["taxon_id"] != taxon or f"NCBITaxon:{entry.taxid}" != taxon
            or entry.protein_name != reference["protein_label"]
            or entry.sequence_length != reference["sequence_length"] or entry.sequence != reference["sequence"]):
        return "registry and reviewed Swiss-Prot DAT disagree"
    changed = re.findall(r"^DT   ([\dA-Z-]+), sequence version (\d+)\.$", raw, re.M)
    if len(changed) != 1 or int(changed[0][1]) != reference.get("sequence_version"):
        return "sequence version mismatch"
    try:
        version_date = datetime.strptime(changed[0][0], "%d-%b-%Y").date()
    except ValueError:
        return "invalid sequence version date"
    if version_date > RELEASE_DATE:
        return "sequence version date after release"
    return Source(reference, profile, entry, version_date, profile_hash, registry_hash,
                  hashlib.sha256(dat_row + END_RECORD).hexdigest(), profile_line, registry_line)


def load_sources(proteins, profiles: Path, dat_gz: Path, registry: Path, *, other_registry_ids=()):
    """Return (per-target Source or hold reason, validated requested sibling registry rows).

    A source-file integrity failure aborts the entire run. Source binds a primary
    Arabidopsis accession to the validated registry and archived full sequence.
    The caller must verify the example's source date, membership and coordinate
    assertions against its original profile and trait record before linking it.
    """
    proteins = set(proteins)
    profile_rows = _index_jsonl(profiles, "accession", proteins, PROFILE_HASH)
    siblings = set(other_registry_ids)
    reference_rows = _index_jsonl(registry, "protein_id", proteins | siblings, REGISTRY_HASH)
    sibling_references = {}
    for protein, row in reference_rows.items():
        if not isinstance(row, str):
            reference, line, _ = row
            if validate_protein_reference(reference, path=registry, line=line):
                row = "invalid registry reference"
        if isinstance(row, str):
            require(protein in proteins, f"unusable sibling registry reference {protein}: {row}")
            reference_rows[protein] = row
        elif protein in siblings:
            sibling_references[protein] = row[0]
    dat_rows = _index_dat(dat_gz, proteins)
    return {
        protein: _resolve(protein, reference_rows.get(protein, "missing registry entry"),
                          profile_rows.get(protein, "missing original profile row"),
                          dat_rows.get(protein, "primary accession absent from pinned Swiss-Prot DAT"))
        for protein in sorted(proteins)
    }, sibling_references
