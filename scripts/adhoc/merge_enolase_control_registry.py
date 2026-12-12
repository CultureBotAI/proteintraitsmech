#!/usr/bin/env python3
"""Merge the registry and ENO2 reference JSONL to stdout for enolase replay (#1490, 2026-12-09)."""

import argparse
from collections.abc import Iterator
import heapq
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "data/grounding/protein_registry.jsonl"
REFERENCE = ROOT / "data/methods/enolase-eno2-reference/protein_registry.jsonl"


def _ordered_rows(path: Path) -> Iterator[tuple[str, bytes]]:
    """Check the order within each input while retaining its exact canonical lines."""
    previous = ""
    with path.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            row = json.loads(raw)
            protein_id = row.get("protein_id") if isinstance(row, dict) else None
            if not isinstance(protein_id, str) or not protein_id:
                raise ValueError(f"{path}:{number}: missing protein_id")
            if protein_id <= previous:
                raise ValueError(
                    f"{path}:{number}: duplicate or out-of-order protein_id {protein_id}"
                )
            canonical = json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))
            if raw != (canonical + "\n").encode("ascii"):
                raise ValueError(f"{path}:{number}: noncanonical registry row")
            yield protein_id, raw
            previous = protein_id


def merged_registry(registry: Path, reference: Path) -> bytes:
    """Return sorted registry rows, emitting identical records from both inputs once."""
    merged = bytearray()
    previous_id = None
    previous_raw = None
    for protein_id, raw in heapq.merge(_ordered_rows(registry), _ordered_rows(reference)):
        if protein_id == previous_id:
            if raw != previous_raw:
                raise ValueError(f"conflicting registry rows for {protein_id}")
        else:
            merged.extend(raw)
        previous_id, previous_raw = protein_id, raw
    return bytes(merged)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(merged_registry(args.registry, args.reference))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
