#!/usr/bin/env python3
"""Select a reproducible taxon-balanced cohort from a verified canonical Swiss-Prot FASTA.

Input is the reviewed Swiss-Prot release FASTA or a pinned control subset. Output is
a PTM registry, FASTA, fragment table and digest manifest for the ISA pilot (#1569).
"""

import argparse
from contextlib import closing
import gzip
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path

from validate_sfld_hmmsearch_receipt import canonical_registry_fasta
from validate_uniprot_grounding import RELEASE_RE, SEQUENCE_RE, SHA256_RE, UNIPROT_RE

ALGORITHM = "taxon-round-robin-sha256-v1"
DEFAULT_SEED = "ptm-swiss-prot-pilot-v1"
DEFAULT_SIZE = 10_000
# Exact compressed FASTA members of publisher-verified numbered releases.
RELEASE_2026_03 = "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536"
# Keys bind the release, scope and bytes. Counts are independent preflight pins.
SOURCE_PINS = {
    ("2026_03", "release", RELEASE_2026_03): (575_748, 209_017_843),
    ("2026_03", "control", "a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106"): (
        1,
        1241,
    ),
    ("2026_03", "control", "344e66285e5111dbc7013e3cbc4944f25902bc266147c3fa6ed820fd64f4f258"): (
        2,
        1675,
    ),
}
HEADER = re.compile(
    r">sp\|(?P<accession>[A-Z0-9]+)\|[^ \t]+ (?P<label>.+?) OS=(?P<organism>.+?) "
    r"OX=(?P<taxon>[1-9][0-9]*)(?: GN=.+?)? PE=[1-5] SV=(?P<version>[1-9][0-9]*)"
)
SELECT = """
    SELECT p.record, p.fragment FROM proteins AS p
    JOIN (
        SELECT accession FROM (
            SELECT taxon_rank, accession, row_number() OVER (
                PARTITION BY taxon ORDER BY accession_rank, accession
            ) AS within_taxon FROM proteins
        ) ORDER BY within_taxon, taxon_rank, accession LIMIT ?
    ) AS chosen USING(accession) ORDER BY p.accession
"""


def canonical_json(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def freeze(source, snapshot, expected_sha):
    digest = hashlib.sha256()
    with source.open("rb") as reader, snapshot.open("xb") as writer:
        for block in iter(lambda: reader.read(1024 * 1024), b""):
            digest.update(block)
            writer.write(block)
    if digest.hexdigest() != expected_sha:
        raise ValueError("input SHA-256 differs from the expected release member or fixture")


def parse_record(header, parts, release):
    match = HEADER.fullmatch(header)
    if not match or not UNIPROT_RE.fullmatch("UniProtKB:" + match["accession"]):
        raise ValueError(f"invalid reviewed canonical Swiss-Prot FASTA header: {header[:90]!r}")
    sequence = "".join(parts)
    if not sequence or not SEQUENCE_RE.fullmatch(sequence) or "*" in sequence:
        raise ValueError(f"invalid sequence for {match['accession']}")
    return {
        "protein_id": "UniProtKB:" + match["accession"],
        "protein_label": match["label"],
        "taxon_id": "NCBITaxon:" + match["taxon"],
        "taxon_label": match["organism"],
        "sequence": sequence,
        "sequence_length": len(sequence),
        "sequence_sha256": sha(sequence.encode("ascii")),
        "sequence_version": int(match["version"]),
        "reviewed": True,
        "uniprot_release": release,
    }, match["label"].endswith(("(Fragment)", "(Fragments)"))


def records(snapshot, release):
    with snapshot.open("rb") as raw:
        compressed = raw.read(2) == b"\x1f\x8b"
    opener = gzip.open if compressed else open
    header = None
    parts = []
    with opener(snapshot, "rt", encoding="utf-8", newline=None) as stream:
        for number, line in enumerate(stream, 1):
            line = line.rstrip("\n")
            if line.startswith(">"):
                if header is not None:
                    yield parse_record(header, parts, release)
                header = line
                parts = []
            elif header is None or not line:
                raise ValueError(f"unexpected FASTA content on line {number}")
            else:
                parts.append(line)
    if header is None:
        raise ValueError("empty Swiss-Prot input")
    yield parse_record(header, parts, release)


def rank(seed, namespace, identity):
    return hashlib.sha256(canonical_json([seed, namespace, identity]).encode("ascii")).digest()


def index_source(snapshot, db, args):
    db.execute(
        "CREATE TABLE proteins (accession TEXT PRIMARY KEY, taxon TEXT, "
        "taxon_rank BLOB, accession_rank BLOB, record TEXT, fragment INTEGER)"
    )
    entries = residues = fragments = 0
    for row, fragment in records(snapshot, args.release):
        pid, taxon = row["protein_id"], row["taxon_id"]
        try:
            db.execute(
                "INSERT INTO proteins VALUES (?, ?, ?, ?, ?, ?)",
                (
                    pid,
                    taxon,
                    rank(args.seed, "taxon", taxon),
                    rank(args.seed, "protein", pid),
                    canonical_json(row),
                    int(fragment),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"duplicate primary accession {pid}") from exc
        entries += 1
        residues += row["sequence_length"]
        fragments += fragment
    if (entries, residues) != (args.expected_entries, args.expected_residues):
        raise ValueError(
            f"source counts disagree with the pin: {entries} entries, {residues} residues"
        )
    (taxa,) = db.execute("SELECT count(DISTINCT taxon) FROM proteins").fetchone()
    return {"entries": entries, "residues": residues, "taxa": taxa, "fragments": fragments}


def write_products(stage, db, args):
    if args.size == args.expected_entries:
        cursor = db.execute("SELECT record, fragment FROM proteins ORDER BY accession")
    else:
        cursor = db.execute(SELECT, (args.size,))
    entries = residues = fragments = longest = 0
    shortest = None
    taxa = set()
    with (
        (stage / "protein_registry.jsonl").open("wb") as registry,
        (stage / "targets.fasta").open("wb") as fasta,
        (stage / "fragments.tsv").open("wb") as flags,
    ):
        flags.write(b"protein_id\tfragment\n")
        for raw, flag in cursor:
            row = json.loads(raw)
            sequence_length = row["sequence_length"]
            registry.write((raw + "\n").encode("ascii"))
            fasta.write(canonical_registry_fasta([row]))
            flags.write(f"{row['protein_id']}\t{str(bool(flag)).lower()}\n".encode("ascii"))
            entries += 1
            residues += sequence_length
            fragments += flag
            longest = max(longest, sequence_length)
            shortest = sequence_length if shortest is None else min(shortest, sequence_length)
            taxa.add(row["taxon_id"])
    if entries != args.size:
        raise ValueError(f"expected {args.size} output entries, wrote {entries}")
    return {
        "entries": entries,
        "residues": residues,
        "taxa": len(taxa),
        "fragments": fragments,
        "shortest": shortest,
        "longest": longest,
    }


def file_digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        for block in iter(lambda: reader.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_cohort(args):
    if not RELEASE_RE.fullmatch(args.release) or not SHA256_RE.fullmatch(args.input_sha256):
        raise ValueError("invalid release or input SHA-256")
    source_key = (args.release, args.source_scope, args.input_sha256)
    if SOURCE_PINS.get(source_key) != (args.expected_entries, args.expected_residues):
        raise ValueError(
            "source release, scope, SHA-256 or counts differ from the registered input pin"
        )
    if not args.seed or args.size < 1:
        raise ValueError("supply a nonempty seed and a positive cohort size")
    if args.size > args.expected_entries:
        raise ValueError(f"requested {args.size} entries from an expected {args.expected_entries}")
    out = args.output_dir
    if out.exists() or out.is_symlink():
        raise ValueError(f"output directory already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".swiss-prot-pilot-", dir=out.parent) as work:
        work = Path(work)
        snapshot = work / "source"
        freeze(args.input, snapshot, args.input_sha256)
        stage = work / "release"
        stage.mkdir()
        with closing(sqlite3.connect(work / "ranking.sqlite")) as db:
            source_counts = index_source(snapshot, db, args)
            counts = write_products(stage, db, args)
        complete = args.size == args.expected_entries
        manifest = {
            "algorithm": "all-accessions-sorted-v1" if complete else ALGORITHM,
            "seed": None if complete else args.seed,
            "source_scope": args.source_scope,
            "complete_input": complete,
            "release": args.release,
            "requested_entries": args.size,
            "input_sha256": args.input_sha256,
            "source": source_counts,
            "cohort": counts,
            "outputs": {path.name: file_digest(path) for path in stage.iterdir()},
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        stage.rename(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--input-sha256", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--source-scope", choices=("release", "control"), default="release")
    parser.add_argument("--expected-entries", required=True, type=int)
    parser.add_argument("--expected-residues", required=True, type=int)
    parser.add_argument("--size", type=int, default=DEFAULT_SIZE)
    parser.add_argument("--seed", default=DEFAULT_SEED)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        write_cohort(args)
    except (ValueError, OSError, EOFError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")
    print(args.output_dir / "manifest.json")


if __name__ == "__main__":
    main()
