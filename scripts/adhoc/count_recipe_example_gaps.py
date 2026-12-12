"""Count empty trait records by detection recipe for the UniProt integration plan (2026-12-12).

Inputs are a git archive of trait YAML on stdin and the method catalogue from the
same revision. Output is a JSON summary of record counts, including source strata.
"""

import argparse
import json
import sys
import tarfile
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build_docs_index import SAFE_YAML_LOADER, infer_source  # noqa: E402


def recipe_counts(record, source, catalogue):
    groups = (
        ("record", record.get("detection_methods") or []),
        ("source", catalogue["by_source"].get(source, [])),
        ("category", catalogue["by_category"].get(record["trait_category"], [])),
    )
    seen = set()
    levels = []
    fasta = False
    for level, methods in groups:
        for method in methods:
            name = method.get("name")
            if not name or name in seen:
                continue
            seen.add(name)
            recipe = method.get("recipe") or ""
            if recipe.strip():
                levels.append(level)
                # Count an explicit FASTA input in the command, excluding comments.
                fasta |= "{input.fasta}" in recipe.split(" #", 1)[0]
    return levels[0] if levels else "none", fasta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, required=True)
    args = parser.parse_args()
    catalogue = yaml.load(args.catalogue.read_bytes(), Loader=SAFE_YAML_LOADER)
    totals = Counter()
    by_source = defaultdict(Counter)
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|", bufsize=1024 * 1024) as archive:
        for member in archive:
            path = Path(member.name)
            if not member.isfile() or not member.name.startswith("data/traits/") or path.suffix != ".yaml":
                continue
            with archive.extractfile(member) as handle:
                record = yaml.load(handle.read(), Loader=SAFE_YAML_LOADER)
            source = infer_source(record["identifier"], path)
            fields = ["all"]
            if record.get("canonical_examples"):
                fields.append("has_example")
            else:
                level, fasta = recipe_counts(record, source, catalogue)
                fields.extend(["empty", "empty_" + level])
                if fasta:
                    fields.append("empty_fasta_template")
                if record.get("sequence_pattern"):
                    fields.append("empty_with_sequence_pattern")
            totals.update(fields)
            by_source[source].update(fields)
    if not totals:
        parser.error("archive contained no trait YAML")
    print(json.dumps({"totals": totals, "by_source": by_source}, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
