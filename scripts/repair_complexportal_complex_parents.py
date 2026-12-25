#!/usr/bin/env python3
r"""Re-derive the ComplexPortal `parent_traits` that a substring heuristic chose wrongly.

WHAT WAS WRONG
--------------
`seed_complexportal.complex_parent` used to be:

    cand = [gid for gid, nm in gos if "complex" in nm.lower()]
    return cand[0] if cand else GENERIC_COMPLEX

-- the FIRST GO term whose NAME contains the substring "complex", in ComplexTAB field
order, under a docstring that claimed "most-specific". A substring on a label is not a
type check and field order is not specificity, so it failed in both directions:

  * 67 records took a GO **process or function** as their `rdfs:subClassOf` parent,
    because those names contain the word too -- "Anaphase-promoting complex" `is_a`
    *anaphase-promoting complex-dependent catabolic process*; TFIID `is_a` *RNA polymerase
    II preinitiation complex assembly*; the 7SK snRNP `is_a` *P-TEFb complex binding*;
  * 338 fell back to the generic root while a specific complex class sat in their own
    annotations, because that class's name lacks the literal word -- *mitochondrial small
    ribosomal subunit*, *nucleosome*.

The seeder is fixed in the same change; this repairs the records already on disk.

WHY NOT A `--force` RE-SEED
---------------------------
Two reasons, and the first is sufficient. `record_io.merge_on_reseed` rule 1b UNIONS
list-valued keys rather than replacing them, and rule 1 restores any key the fresh record
omits -- so a re-seed cannot narrow an existing `parent_traits` to a different single
value. Separately, re-seeding needs `data/raw/complexportal/*.tsv`, which is gitignored,
so it is not a route a reviewer can reproduce from a clean checkout.

WHERE THE CANDIDATES COME FROM, AND THE ONE SUBTLETY
-----------------------------------------------------
The seeder picks from the complex's full GO annotation list but writes only the first
EIGHT into `xrefs`, so a record's correct parent is sometimes not among its own xrefs --
measured: 68 records whose existing parent is a valid, deep complex class absent from
their xrefs. Taking xrefs as the candidate set would therefore have "repaired" those to
the generic root, losing real specificity to fix a different bug. The candidate set is
`{existing parent} | xrefs`, existing parent first, so a record that is already right
stays exactly as it is.

Aspect and ancestry come from this corpus's own GO records via
`seed_complexportal.go_complex_index()` -- the same function the seeder now uses, not a
second copy of it, because two implementations of one rule is this repo's standing lesson
(`slugify`, 31 copies, 28 behaviours).

A record whose candidates yield nothing keeps `GO:0032991`: weak, but type-correct. That
also resolves the one dangling parent `audit_hierarchy` reports -- CPX-1711 named
GO:0097344, obsolete in GO and absent from this corpus, so it cannot be selected.

Writes through `record_io.write_validated_record` against a preimage read immediately
before the write. Dry-run by default; `--apply` writes.

    just repair-complexportal-complex-parents            # dry run
    just repair-complexportal-complex-parents --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from record_io import extract_block, replace_block, write_validated_record  # noqa: E402
from seed_complexportal import (  # noqa: E402
    GENERIC_COMPLEX,
    complex_depth,
    go_complex_index,
)

ROOT = Path(__file__).resolve().parent.parent
TRAITS = ROOT / "data" / "traits" / "function" / "interaction_partner"
BINDINGS = ROOT / "data" / "grounding" / "qualified_record_bindings.jsonl.d"
PREFIX = "ComplexPortal:"


def bound_trait_ids() -> set[str]:
    """Trait ids whose durable grounding binding pins the record's exact bytes.

    A qualified binding carries `record_sha256`, which means "this protein example was
    reviewed against exactly these record bytes". Editing `parent_traits` is unrelated to
    whether the example qualifies, but the gate is byte-exact BY DESIGN and cannot know
    that -- so repointing a bound record turns `just validate-uniprot-grounding` red with
    `binding_record_sha256_mismatch`, which is the registry correctly reporting that its
    preimage moved. Measured when this repair was first run: 4 ComplexPortal records,
    59 binding rows.

    Re-binding is a reviewed operation with its own workflow (candidate -> resolve ->
    semantic validate -> reviewed promote, per CLAUDE.md), and rewriting 36 MB of durable
    registry to accommodate a parent fix is not this script's business. So a bound record
    is SKIPPED and named, leaving one explicit follow-up rather than a broken gate.
    """
    if not BINDINGS.is_dir():
        return set()
    bound: set[str] = set()
    for shard in sorted(BINDINGS.glob("*.jsonl")):
        for line in shard.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                bound.add(json.loads(line)["trait_id"])
            except (ValueError, KeyError):
                continue
    return bound

_ID = re.compile(r"^identifier:[ \t]*(\S+)[ \t]*$", re.M)
_ITEM = re.compile(r"^[ \t]*-[ \t]*(\S+)[ \t]*$", re.M)


def _items(text: str, key: str) -> list[str]:
    block = extract_block(text, key)
    return [m.group(1) for m in _ITEM.finditer(block)] if block else []


def best_parent(current: str | None, xrefs: list[str], index: dict) -> str:
    """The deepest cellular_component descendant of GO:0032991 among the candidates.

    Order matters only as a tie-break, and `current` leads because it was chosen from the
    source's full annotation list, which `xrefs` truncates at eight.
    """
    candidates = ([current] if current else []) + [x for x in xrefs if x != current]
    scored = []
    for position, curie in enumerate(candidates):
        if not curie.startswith("GO:") or curie == GENERIC_COMPLEX:
            continue
        if index.get(curie, ("", ()))[0] != "cellular_component":
            continue
        depth = complex_depth(curie, index)
        if depth is not None:
            scored.append((depth, -position, curie))
    return max(scored)[2] if scored else GENERIC_COMPLEX


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write the records")
    ap.add_argument("--limit", type=int, default=0, help="stop after N changes (triage)")
    args = ap.parse_args()

    index = go_complex_index()
    if not index:
        print("FAIL: no GO records under data/traits/function/*/go -- aspect and ancestry "
              "cannot be resolved, and every record would be 'repaired' to the generic "
              "root. Refusing.", file=sys.stderr)
        return 2
    aspects = Counter(a for a, _ in index.values())
    print(f"GO index: {len(index):,} records "
          f"({', '.join(f'{k} {v:,}' for k, v in sorted(aspects.items()))})")
    bound = bound_trait_ids()
    print(f"durable grounding bindings pin {len(bound):,} trait ids")

    moves: Counter = Counter()
    changed = skipped_bound = 0
    for path in sorted(TRAITS.rglob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        found = _ID.search(text)
        if not found or not found.group(1).startswith(PREFIX):
            continue
        parents = _items(text, "parent_traits")
        if len(parents) > 1:
            print(f"SKIP {found.group(1)}: {len(parents)} parents; this script only "
                  f"re-derives the single seeded parent")
            continue
        current = parents[0] if parents else None
        chosen = best_parent(current, _items(text, "xrefs"), index)
        if chosen == current:
            continue
        if found.group(1) in bound:
            print(f"SKIP {found.group(1)}: a durable grounding binding pins this "
                  f"record's bytes; {current} -> {chosen} needs the reviewed re-bind "
                  f"route, not a byte edit here")
            skipped_bound += 1
            continue

        was = index.get(current, ("absent from this corpus", ()))[0] if current else "none"
        moves[f"{was} -> {'generic root' if chosen == GENERIC_COMPLEX else 'specific complex'}"] += 1
        if not args.apply:
            print(f"would repoint {found.group(1)}: {current} ({was}) -> {chosen}")
        else:
            before = path.read_bytes()
            block = extract_block(before.decode("utf-8"), "parent_traits")
            indent = "  "
            if block and (m := re.search(r"^([ \t]*)-", block.splitlines()[1] if
                                         len(block.splitlines()) > 1 else "", re.M)):
                indent = m.group(1)
            updated = replace_block(before.decode("utf-8"), "parent_traits",
                                    f"parent_traits:\n{indent}- {chosen}\n")
            try:
                write_validated_record(path, updated, expected_bytes=before)
            except Exception as exc:                              # noqa: BLE001
                print(f"FAIL {found.group(1)} ({path.relative_to(ROOT)}): {exc}")
                return 1
        changed += 1
        if args.limit and changed >= args.limit:
            break

    print(f"\n{'repointed' if args.apply else 'would repoint'}: {changed:,}"
          + (f"; skipped (durable binding): {skipped_bound}" if skipped_bound else ""))
    for move, n in moves.most_common():
        print(f"  {n:6,}  {move}")
    if not args.apply:
        print("Dry run -- nothing written. Re-run with --apply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
