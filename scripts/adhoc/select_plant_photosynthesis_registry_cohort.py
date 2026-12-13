"""Select legacy Arabidopsis carriers for the next registry cohort after PR 1598, 2026-12-12.

Read the tracked InterPro trait records and registry at the seven-pilot revision.
Print a three-column candidate TSV to stdout and selection counts to stderr.
"""

from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parents[2]
BASE = "c46193af8f07f131c389f169f302a4fe7d724812"
NAMES = re.compile(r"photosystem|light-harvest|chlorophyll-a-b-binding|ribulose.*carboxylase|cytochrome-b6-f")
PINS = ("uniprot_release", "sequence_version", "sequence_sha256")


def git_output(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args])


def sequence_backed(example, registry):
    if example.get("sequence") or example.get("qualification_status") == "QUALIFIED":
        return True
    return tuple(example.get(key) for key in PINS) == registry.get(example["protein_id"])


def select():
    registry = {}
    for raw in git_output("show", f"{BASE}:data/grounding/protein_registry.jsonl").splitlines():
        row = json.loads(raw)
        protein = row["protein_id"]
        if protein in registry:
            raise ValueError(f"Duplicate frozen registry accession {protein}")
        registry[protein] = tuple(row[key] for key in PINS)

    paths = git_output("ls-tree", "-r", "--name-only", BASE, "data/traits/sequence").decode().splitlines()
    selected = []
    counts = Counter()
    for path in paths:
        filename = Path(path)
        if filename.parts[-2] != "interpro" or filename.suffix != ".yaml" or not NAMES.search(filename.stem):
            continue
        record = yaml.safe_load(git_output("show", f"{BASE}:{path}"))
        examples = record.get("canonical_examples") or []
        counts["matched_paths"] += 1
        if not examples:
            counts["no_existing_example"] += 1
            continue
        if any(sequence_backed(example, registry) for example in examples):
            counts["already_sequence_backed"] += 1
            continue
        carriers = [
            example["protein_id"] for example in examples
            if example.get("taxon_id") == "NCBITaxon:3702"
            and example.get("source") == "SWISSPROT_PROFILE"
            and example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
        ]
        if not carriers:
            counts["no_arabidopsis_profile_example"] += 1
            continue
        in_registry = sorted(set(carriers).intersection(registry))
        if not in_registry:
            counts["no_arabidopsis_profile_accession_in_registry"] += 1
            continue
        selected.append((record["identifier"], in_registry[0], path))
        counts["additional_carriers_of_selected_traits"] += len(in_registry) - 1
    counts["selected_traits"] = len(selected)
    counts["selected_proteins"] = len({protein for _, protein, _ in selected})
    return sorted(selected), counts


if __name__ == "__main__":
    rows, summary = select()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("trait_id", "protein_id", "record_path"))
    writer.writerows(rows)
    print(json.dumps(summary, sort_keys=True), file=sys.stderr)
