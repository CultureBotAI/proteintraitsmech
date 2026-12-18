"""Build the #1569 discovery panel from UniProt 2026_04 protein FASTAs (2026-12-17).

Inputs: download.yaml pins, Swiss-Prot, eight reference proteomes and their
additional FASTAs. Outputs: accession and exact-sequence FASTAs, mapping TSV
and replay manifest. No registry edits or transfer of trait annotations.
"""

import argparse
from collections import Counter
from dataclasses import dataclass
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_source import fetch  # noqa: E402
from validate_uniprot_grounding import SEQUENCE_RE, UNIPROT_RE  # noqa: E402

RELEASE = "2026_04"
SWISS = "uniprot_sprot.fasta.gz"
YEAST = "UP000002311"
# UniProt reference_proteomes/README, 2026_04. KT2440 has no additional file.
PANEL = {
    YEAST: "559292",
    "UP000000625": "83333",
    "UP000000556": "160488",
    "UP000001805": "367110",
    "UP000007305": "4577",
    "UP000000768": "4558",
    "UP000005640": "9606",
    "UP000000589": "10090",
}
OUTPUTS = ("targets.fasta", "unique.fasta", "accessions.tsv")
TAXON = re.compile(r" OX=([1-9]\d*)\b")
VERSION = re.compile(r" SV=([1-9]\d*)$")


@dataclass(frozen=True)
class Source:
    url: str
    count: int
    md5: str
    sha256: str

    @property
    def name(self):
        return self.url.rsplit("/", 1)[-1]

    @property
    def group(self):
        return self.name.split("_")[0] if self.name != SWISS else "Swiss-Prot"


def sources(canary=False):
    blocks = yaml.safe_load((ROOT / "download.yaml").read_text())
    selected = [
        Source(b["url"], b["panel_records"], b["panel_md5"], b["panel_sha256"])
        for b in blocks
        if b.get("source") == "uniprot_proteome_panel"
    ]
    names = [SWISS]
    for upid, taxon in PANEL.items():
        names.append(f"{upid}_{taxon}.fasta.gz")
        if upid != "UP000000556":
            names.append(f"{upid}_{taxon}_additional.fasta.gz")
    by_name = {s.name: s for s in selected}
    if len(selected) != len(names) or set(by_name) != set(names):
        raise ValueError("incomplete or duplicate panel source list")
    return [by_name[n] for n in names if not canary or n == SWISS or n.startswith(YEAST)]


def checked_bytes(source, directory):
    # Every file fits in memory. Parse exactly the bytes whose hashes we verified.
    data = (directory / source.name).read_bytes()
    if (
        hashlib.sha256(data).hexdigest() != source.sha256
        or hashlib.md5(data, usedforsecurity=False).hexdigest() != source.md5
    ):
        raise ValueError(f"release checksum mismatch: {source.name}")
    return data


def acquire(inputs, directory):
    for src in inputs:
        path = directory / src.name
        if not path.exists():
            fetch(
                src.url,
                path,
                max_time=600,
                prefix=b"\x1f\x8b",
                expected_sha256=src.sha256,
                min_bytes=1024,
            )
        checked_bytes(src, directory)


@dataclass(slots=True)
class Protein:
    sequence: str
    taxon: str
    version: str
    database: str
    fragment_files: tuple[str, ...]
    files: tuple[str, ...]


def records(data):
    header, parts = None, []
    with gzip.open(io.BytesIO(data), "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(parts)
                header, parts = line[1:].rstrip(), []
            elif header is None:
                raise ValueError("missing FASTA header")
            else:
                parts.append(line.rstrip("\r\n"))
    if header is not None:
        yield header, "".join(parts)


def collect(inputs, directory):
    proteins, counts = {}, {}
    for src in inputs:
        rows = added = residues = 0
        for header, seq in records(checked_bytes(src, directory)):
            db, accession, label = header.split("|", 2)
            pid = "UniProtKB:" + accession
            taxon = TAXON.search(label)
            version = VERSION.search(label)
            if (
                db not in {"sp", "tr"}
                or not UNIPROT_RE.fullmatch(pid)
                or taxon is None
                or not SEQUENCE_RE.fullmatch(seq)
                or "*" in seq
                or ("-" not in accession and version is None)
                or (src.name == SWISS and (db != "sp" or "-" in accession))
                or (src.name != SWISS and taxon[1] != PANEL[src.group])
            ):
                raise ValueError(f"invalid record in {src.name}: {pid}")
            sv = version[1] if version else ""
            description = label.partition(" OS=")[0]
            marker = description.endswith((" (Fragment)", " (Fragments)"))
            marked = (src.name,) if marker else ()
            old = proteins.get(pid)
            if old is not None:
                if src.name in old.files:
                    raise ValueError(f"duplicate accession in {src.name}: {pid}")
                if (old.sequence, old.taxon, old.version, old.database) != (seq, taxon[1], sv, db):
                    raise ValueError(f"conflicting records for {pid} in {src.name}")
                old.files += (src.name,)
                old.fragment_files += marked
            else:
                proteins[pid] = Protein(seq, taxon[1], sv, db, marked, (src.name,))
                added += 1
            rows += 1
            residues += len(seq)
        if rows != src.count or not rows:
            raise ValueError(f"record count mismatch: {src.name} ({rows} vs {src.count})")
        counts[src.name] = dict(
            records=rows,
            added=added,
            overlaps=rows - added,
            residues=residues,
            sha256=src.sha256,
            url=src.url,
        )
    return proteins, counts


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write_panel(proteins, counts, folder):
    # Python dictionaries compare full strings even for hash collisions.
    def preference(pid):
        p = proteins[pid]
        return SWISS not in p.files, p.database != "sp", "-" in pid, pid

    best = {}
    for pid, p in proteins.items():
        current = best.get(p.sequence)
        if current is None or preference(pid) < preference(current):
            best[p.sequence] = pid
    totals = Counter()
    with (
        (folder / "targets.fasta").open("wb") as targets,
        (folder / "unique.fasta").open("wb") as unique,
        (folder / "accessions.tsv").open("w", encoding="ascii", newline="") as table,
    ):
        table.write(
            "protein_id\trepresentative_id\ttaxon_id\tdatabase\tsequence_version\t"
            "fragment\tlength\tsequence_sha256\tsource_files\tfragment_files\n"
        )
        for pid in sorted(proteins):
            p = proteins[pid]
            representative = best[p.sequence]
            record = f">{pid}\n{p.sequence}\n".encode("ascii")
            targets.write(record)
            if pid == representative:
                unique.write(record)
                totals["unique_residues"] += len(p.sequence)
            sha = hashlib.sha256(p.sequence.encode("ascii")).hexdigest()
            fragment = bool(p.fragment_files)
            table.write(
                f"{pid}\t{representative}\tNCBITaxon:{p.taxon}\t{p.database}\t{p.version}\t"
                f"{int(fragment)}\t{len(p.sequence)}\t{sha}\t{','.join(p.files)}\t"
                f"{','.join(p.fragment_files)}\n"
            )
            totals["residues"] += len(p.sequence)
            totals[p.database] += 1
            totals["isoform_ids"] += int("-" in pid)
            totals["fragments"] += int(fragment)
            totals["fragment_marker_differences"] += int(0 < len(p.fragment_files) < len(p.files))
    totals.update(
        accessions=len(proteins),
        unique_sequences=len(best),
        repeated_accessions=sum(c["overlaps"] for c in counts.values()),
    )
    manifest = dict(
        release=RELEASE,
        license="UniProt Consortium CC BY 4.0",
        purpose="sequence discovery",
        inputs=counts,
        totals=dict(totals),
        sha256={name: digest(folder / name) for name in OUTPUTS},
    )
    (folder / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    return manifest


def generate(inputs, directory, output, verify=False):
    if verify:
        if not output.is_dir():
            raise ValueError("missing panel")
    elif output.exists() or output.is_symlink():
        raise ValueError("use a fresh output directory")
    proteins, counts = collect(inputs, directory)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "panel"
        stage.mkdir()
        manifest = write_panel(proteins, counts, stage)
        if verify:
            for name in (*OUTPUTS, "manifest.json"):
                if digest(output / name) != digest(stage / name):
                    raise ValueError(f"panel replay differs: {name}")
        else:
            stage.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "fetch", "build", "verify"))
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--canary", action="store_true", help="Swiss-Prot plus yeast only")
    args = parser.parse_args()
    panel = sources(args.canary)
    if args.action == "plan":
        result = {s.name: s.count for s in panel}
    elif args.action == "fetch":
        acquire(panel, args.inputs)
        result = {"verified_files": len(panel)}
    else:
        if args.output is None:
            parser.error("build and verify require --output")
        result = generate(panel, args.inputs, args.output, args.action == "verify")["totals"]
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
