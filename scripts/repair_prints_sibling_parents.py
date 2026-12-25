#!/usr/bin/env python3
r"""Remove the manufactured PRINTS `parent_traits`, which the seeder no longer emits.

WHAT WAS WRONG
--------------
`seed_interpro_members.prints_parents()` returns `{}` and states the reason:

    InterProScan defines the final source column as post-processing sibling /
    hierarchical relations (with ``*`` as a domain flag), not descendants.
    Earlier seeding misread those relations as a tree and created cyclic
    ``parent_traits``.  A real class hierarchy needs an independent source; do
    not manufacture it from this scanning table.

The code fix shipped. The records it had already written did not change, so 1,026 PRINTS
records still carry a `parent_traits` entry built from that table -- and because the table
is symmetric sibling data read as a tree, 233 of those pairs point at each other. A term
that is its own `rdfs:subClassOf` ancestor breaks every consumer that walks the hierarchy.
`scripts/audit_hierarchy.py` is the gate that now reports them.

WHY ALL 1,026 AND NOT ONLY THE 466 IN CYCLES
---------------------------------------------
The cycles are the visible symptom, not the defect. Every one of the 1,026 edges comes
from the same column the seeder has disowned, so repairing only the mutually-parented
pairs would leave 560 edges of identically-unsupported provenance behind -- and
`audit_hierarchy` would then pass, which is worse than failing, because it would certify
the remainder. The repair matches what the seeder would write today: no parent at all.

WHY A REPAIR AND NOT A `--force` RE-SEED
----------------------------------------
A re-seed CANNOT do this, and that is structural rather than inconvenient.
`record_io.merge_on_reseed` rule 1 is unconditional: "Any top-level key the fresh record
does not contain is restored, always." The fixed seeder emits no `parent_traits` for
PRINTS, so every `--force` run would restore the stale block it is supposed to remove.
That is precisely the #148 shape this repo keeps relearning -- handing an edited record to
the merge reconciles it against itself -- so this script is a declared bypass in
`audit_writers.BYPASS` and writes through `record_io.write_validated_record`.

WHAT IS NOT DONE HERE, DELIBERATELY
------------------------------------
The upstream relation itself is not lost: it survives in the release-pinned PRINTS 42.0
snapshot (`prints_kdat.PRINTS_42_0_SOURCE_ARTIFACT`). Re-expressing it as a typed
*sibling* edge (`trait_relations`, not `parent_traits`) is a source-model decision that
belongs with the rest of the PRINTS modelling work in #167, and the seeder's own docstring
declines to manufacture a hierarchy from this table. This script removes an unsupported
subclass claim; it does not invent a replacement for it.

SAFETY. Only `PRINTS:` records are touched, and only when every parent is a `PRINTS:`
CURIE (none is anything else today; a non-PRINTS parent would be from another source and
is left alone and reported). Every record is re-read immediately before the write and the
write is refused if the bytes moved under us. Dry-run by default; `--apply` writes.

    just repair-prints-sibling-parents            # dry run
    just repair-prints-sibling-parents --apply
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_io import extract_block, write_validated_record  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRAITS = ROOT / "data" / "traits"
PREFIX = "PRINTS:"

_ID = re.compile(r"^identifier:[ \t]*(\S+)[ \t]*$", re.M)
_ITEM = re.compile(r"^[ \t]*-[ \t]*(\S+)[ \t]*$", re.M)


def strip_parent_block(text: str) -> str:
    """The record without its `parent_traits:` block, and without a blank line scar."""
    block = extract_block(text, "parent_traits")
    if block is None:
        return text
    out = text.replace(block, "", 1)
    # extract_block stops at the next top-level key, so a trailing blank line inside the
    # block comes out with it; collapse any doubled newline the removal leaves behind.
    return re.sub(r"\n{3,}", "\n\n", out)


def candidates() -> list[tuple[Path, str, tuple[str, ...]]]:
    """(path, identifier, parents) for every PRINTS record carrying a parent."""
    found: list[tuple[Path, str, tuple[str, ...]]] = []
    for path in sorted(TRAITS.rglob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        match = _ID.search(text)
        if not match or not match.group(1).startswith(PREFIX):
            continue
        block = extract_block(text, "parent_traits")
        if not block:
            continue
        parents = tuple(m.group(1) for m in _ITEM.finditer(block))
        found.append((path, match.group(1), parents))
    return found


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the records")
    ap.add_argument("--limit", type=int, default=0, help="stop after N records (triage)")
    args = ap.parse_args()

    targets = candidates()
    foreign = [(p, i, ps) for p, i, ps in targets
               if any(not x.startswith(PREFIX) for x in ps)]
    for path, identifier, parents in foreign:
        print(f"SKIP {identifier}: parent(s) outside {PREFIX} -- not this script's to "
              f"remove: {', '.join(parents)}  ({path.relative_to(ROOT)})")
    targets = [t for t in targets if t not in foreign]
    if args.limit:
        targets = targets[:args.limit]

    changed = 0
    for path, identifier, parents in targets:
        before = path.read_bytes()
        text = before.decode("utf-8")
        after = strip_parent_block(text)
        if after == text:
            continue
        if not args.apply:
            print(f"would strip {identifier}: parent_traits {', '.join(parents)}")
            changed += 1
            continue
        try:
            write_validated_record(path, after, expected_bytes=before)
        except Exception as exc:                                  # noqa: BLE001
            print(f"FAIL {identifier} ({path.relative_to(ROOT)}): {exc}")
            return 1
        changed += 1

    verb = "stripped" if args.apply else "would strip"
    print(f"\nPRINTS records carrying a manufactured parent: {len(targets):,}; "
          f"{verb}: {changed:,}"
          + (f"; skipped (foreign parent): {len(foreign)}" if foreign else ""))
    if not args.apply:
        print("Dry run -- nothing written. Re-run with --apply.")
        print("Then: python3 scripts/audit_hierarchy.py   (expects 0 cycles)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
