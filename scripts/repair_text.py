#!/usr/bin/env python3
"""Reapply lossy text errata to seeded records. Dry run unless --apply is given."""

import argparse
import sys

from audit_text_quality import TRAITS
from lossy_text_errata import repair
from record_io import is_curated, write_validated_record


def should_enrich(text: str) -> bool:
    return not is_curated(text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="validate and write changed records")
    args = parser.parse_args()
    changed = held = 0
    for path in TRAITS.rglob("*.yaml"):
        original = path.read_bytes()
        text = original.decode("utf-8")
        fixed = repair(text)
        if fixed == text:
            continue
        name = path.relative_to(TRAITS)
        if not should_enrich(text):
            print(f"curated, needs review: {name}", file=sys.stderr)
            held += 1
            continue
        if args.apply:
            write_validated_record(path, fixed, expected_bytes=original)
        print("repaired" if args.apply else "would repair", name)
        changed += 1
    print(f"{changed} {'repaired' if args.apply else 'would repair'}, {held} need review")
    return int(bool(held))


if __name__ == "__main__":
    raise SystemExit(main())
