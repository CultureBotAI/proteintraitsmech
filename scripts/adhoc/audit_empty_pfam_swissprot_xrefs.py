"""Measure Swiss-Prot cross-reference availability for empty Pfam traits (PR 1569, 2026-12-12).

Inputs are a pinned PTM Git tree, a Swiss-Prot DAT file and an optional ISA
occurrence export. Output is aggregate JSON; a database cross-reference by
itself supports neither a local sequence search nor coordinates.
"""

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

import yaml


PFAM = re.compile(r"Pfam:(PF[0-9]{5})")
PFAM_DR = re.compile(rb"DR   Pfam; (PF[0-9]{5}); ")


def empty_signatures(revision, pathspec):
    """Collect exact model accessions and categories from the Git revision."""
    result = {}
    args = ["git", "archive", revision, "--", pathspec]
    with subprocess.Popen(args, stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode="r|", bufsize=1024 * 1024) as traits:
            for member in traits:
                if not member.isfile() or not member.name.endswith(".yaml"):
                    continue
                with traits.extractfile(member) as source:
                    row = yaml.load(source, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
                signature = PFAM.fullmatch(row["identifier"])
                if signature and not row.get("canonical_examples"):
                    key = signature[1]
                    if key in result:
                        raise ValueError(f"duplicate empty Pfam signature {key}")
                    result[key] = row["trait_category"]
        if proc.wait():
            raise ValueError("could not read the requested Git tree")
    if not result:
        raise ValueError("empty Pfam model set")
    return result


def source_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(256 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def count_xrefs(source, candidates, expected_entries, expected_singleton):
    """Count distinct reviewed accession–Pfam pairs, validating record boundaries."""
    opener = gzip.open if source.suffix == ".gz" else open
    seen = set()
    counts = Counter()
    models = set()
    in_record = False
    primary = None
    with opener(source, "rb") as stream:
        for line in stream:
            if line.startswith(b"ID   "):
                if in_record or b" Reviewed;" not in line:
                    raise ValueError("expected a new reviewed Swiss-Prot record")
                in_record = True
            elif line.startswith(b"AC   ") and primary is None:
                primary = line[5:].split(b";", 1)[0].strip()
            elif line.startswith(b"DR   Pfam; "):
                match = PFAM_DR.match(line)
                if match is None:
                    raise ValueError("invalid Pfam DR identifier")
                model = match[1].decode("ascii")
                if model in candidates:
                    models.add(model)
            elif line.rstrip() == b"//":
                if not in_record or not primary or primary in seen:
                    raise ValueError("missing or duplicate Swiss-Prot primary accession")
                seen.add(primary)
                counts.update(models)
                models.clear()
                primary = None
                in_record = False
    if in_record or primary is not None or models or len(seen) != expected_entries:
        raise ValueError(f"invalid or incomplete Swiss-Prot input ({len(seen)} records)")
    if expected_singleton and seen != {expected_singleton.encode("ascii")}:
        raise ValueError("unexpected single-record control accession")
    return counts


def isa_signatures(path, release):
    found = set()
    if path:
        with path.open() as source:
            for line in source:
                row = json.loads(line)
                if row["evidence_class"] != "ISA" or row["uniprot_release"] != release:
                    raise ValueError("ISA evidence class or release mismatch")
                model = PFAM.fullmatch(row["trait_id"])
                if model:
                    found.add(model[1])
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True, help="immutable PTM Git revision (run inside its repo)")
    parser.add_argument("--pathspec", default=":(glob)data/traits/**/pfam/*.yaml")
    parser.add_argument("--dat", required=True, type=Path)
    parser.add_argument("--dat-sha256", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--expected-entries", required=True, type=int)
    parser.add_argument("--expected-singleton")
    parser.add_argument("--isa-occurrences", type=Path)
    args = parser.parse_args()

    if not re.fullmatch(r"[a-f0-9]{40}", args.revision):
        parser.error("use a full immutable Git commit")
    if source_sha256(args.dat) != args.dat_sha256:
        parser.error("Swiss-Prot input SHA-256 mismatch")
    candidates = empty_signatures(args.revision, args.pathspec)
    matches = count_xrefs(args.dat, candidates, args.expected_entries, args.expected_singleton)
    isa = isa_signatures(args.isa_occurrences, args.release)
    by_category = defaultdict(Counter)
    for model, category in candidates.items():
        by_category[category]["with_xref" if matches[model] else "without_xref"] += 1
    data = {
        "revision": args.revision,
        "pathspec": args.pathspec,
        "release": args.release,
        "dat_sha256": args.dat_sha256,
        "reviewed_entries": args.expected_entries,
        "canonical_empty_pf_signatures": len(candidates),
        "with_matching_pfam_dr": len(matches),
        "without_matching_pfam_dr": len(candidates) - len(matches),
        "distinct_accession_signature_pairs": sum(matches.values()),
        "by_category": by_category,
    }
    if args.isa_occurrences:
        data["isa_export_sha256"] = source_sha256(args.isa_occurrences)
        data["canonical_empty_with_isa"] = len(candidates.keys() & isa)
        data["with_matching_pfam_dr_and_isa"] = len(matches.keys() & isa)
        data["with_matching_pfam_dr_without_isa"] = len(matches.keys() - isa)
    print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
