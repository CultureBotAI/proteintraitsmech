"""Refresh legacy example IDs using TaxonMech 1164b6be29ef (#1234).

Pass data/raw/ncbi_merged_ids.tsv from that checkout, optionally followed by
individual trait paths. Dry run by default. Each edited example keeps its source ID.
"""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import yaml

from trait_yaml import YAML_LOADER

from record_io import write_validated_record

TRAITS = Path(__file__).resolve().parents[1] / "data/traits"
TABLE_SHA256 = "316bd4830713573cc6fe931a21a4c78f4c5159575550e71b5fd843c82a9211d9"
ABSENT = "NCBITaxon:3470597"  # No successor in the pinned taxdump.


def repair(text, merges, path):
    # Use YAML locations to leave unrelated fields and formatting byte-identical.
    root = yaml.compose(text, Loader=YAML_LOADER)
    examples = next((v.value for k, v in root.value if k.value == "canonical_examples"), [])
    edits = []
    for example in examples:
        fields = {k.value: v for k, v in example.value}
        taxon = fields.get("taxon_id")
        if not taxon:
            continue
        old = taxon.value
        if old == ABSENT:
            print(f"{path}: {old} has no verified successor")
        if old not in merges or "qualification_status" in fields:
            continue
        new = merges[old]
        print(f"{path}: {old} -> {new}")
        note = fields["note"]  # All affected legacy examples have a source note.
        updated = f"{note.value} Source taxon ID before NCBI merge: {old}."
        for node, value in ((taxon, new), (note, json.dumps(updated, ensure_ascii=False))):
            if node.start_mark.line != node.end_mark.line:
                raise ValueError(f"{path}: review multiline value before editing")
            edits.append((node.start_mark.index, node.end_mark.index, value))
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("paths", type=Path, nargs="*")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    raw = args.table.read_bytes()
    if hashlib.sha256(raw).hexdigest() != TABLE_SHA256:
        parser.error("expected TaxonMech 1164b6be29ef data/raw/ncbi_merged_ids.tsv")
    merges = dict(list(csv.reader(raw.decode().splitlines(), delimiter="\t"))[1:])
    changed = 0
    for path in args.paths or TRAITS.rglob("*.yaml"):
        before = path.read_bytes()
        if not any(t == ABSENT or t in merges for t in re.findall(r"NCBITaxon:\d+", before.decode())):
            continue
        text = before.decode()
        after = repair(text, merges, path)
        if after != text:
            if args.apply:
                write_validated_record(path, after, expected_bytes=before)
            changed += 1
    print(f"{'Updated' if args.apply else 'Would update'} {changed} records")


if __name__ == "__main__":
    main()
