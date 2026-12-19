"""Compare PsbX intervals across frozen inputs for the #1838 pilot, 2026-12-19.

Input: PSBX group from list_panel_leads.py (jq -c '.leads.PF06596'), Swiss-Prot
2026_03 FASTA, 2026_04 panel and a replayed scan. Output: private JSON counts.
Checks sequence identity for each accession before comparing the provider interval
to the representative alignment. No evidence is assigned to aliases.
"""

import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.scan_plant_panel import MANIFEST, digest, eligible, sha  # noqa: E402
from pfam_isa_occurrence import validate_occurrence  # noqa: E402

PROVIDER = "c75a9b12c8541892900c29010a4bc7ea15181e92ced43d2769c276a430f3ae79"
FASTA = "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536"
OCCURRENCES = "e7b3458e6623024254e96c4a0b276c09917bcdbd99e30cc23e06d200e53a36b7"


def previous(fasta, wanted):
    records = {}
    selected = None
    with gzip.open(fasta, "rt", encoding="ascii") as stream:
        for line in stream:
            if line.startswith(">"):
                prefix, acc, text = line.split("|", 2)
                selected = acc if acc in wanted else None
                if selected:
                    if prefix != ">sp" or acc in records:
                        raise ValueError(f"unexpected Swiss-Prot entry {acc}")
                    meta = dict(field.split("=", 1) for field in text.split() if "=" in field)
                    records[acc] = (meta["OX"], meta["SV"], [])
            elif selected:
                records[selected][2].append(line.strip())
    if records.keys() != wanted:
        raise ValueError("provider record missing from 2026_03")
    return records


def compare(locations, old, current, hits):
    result = Counter()
    for accession, taxon, length, start, end in locations:
        pid = f"UniProtKB:{accession}"
        ox, sv, parts = old[accession]
        sequence = "".join(parts)
        checksum = sha(sequence.encode())
        row = current[pid]
        if (ox != taxon or len(sequence) != length or not 1 <= start <= end <= length
                or not eligible(row) or row["sequence_version"] != sv or row["sequence_sha256"] != checksum
                or row["taxon_id"] != "NCBITaxon:" + taxon or int(row["length"]) != length):
            raise ValueError(f"sequence identity differs across releases for {pid}")
        rep = row["representative_id"]
        key = (rep, checksum, length, start, end)
        if key in hits:
            result["exact_direct" if rep == pid else "exact_via_identical_sequence"] += 1
        else:
            result["unmatched"] += 1
    return dict(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("provider", "fasta", "panel", "scan"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    raw = args.provider.read_bytes()
    manifest = (args.panel / "manifest.json").read_bytes()
    table = args.panel / "accessions.tsv"
    if sha(raw) != PROVIDER or digest(args.fasta) != FASTA or sha(manifest) != MANIFEST:
        raise ValueError("unexpected comparison inputs")
    locations = json.loads(raw)["locations"]
    old = previous(args.fasta, {row[0] for row in locations})
    with table.open(encoding="ascii") as stream:
        current = {row["protein_id"]: row for row in csv.DictReader(stream, delimiter="\t")
                   if row["protein_id"].removeprefix("UniProtKB:") in old}
    if digest(table) != json.loads(manifest)["sha256"]["accessions.tsv"]:
        raise ValueError("wrong panel metadata")
    with gzip.open(args.scan / "PF06596.17/occurrences.jsonl.gz", "rb") as stream:
        measured = stream.read()
    if sha(measured) != OCCURRENCES:
        raise ValueError("expected the reviewed 2026_04 PsbX representative occurrences")
    hits = set()
    for line in measured.splitlines():
        row = json.loads(line)
        validate_occurrence(row)
        span, = row["intervals"]
        hits.add((row["protein_id"], row["sequence_sha256"], row["sequence_length"], span["start"], span["end"]))
    print(json.dumps(compare(locations, old, current, hits), sort_keys=True))


if __name__ == "__main__":
    main()
