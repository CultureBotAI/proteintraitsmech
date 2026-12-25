#!/usr/bin/env python3
r"""Integrity audit of the corpus's own `parent_traits` graph.

`just validate-all` proves each record matches the schema: `parent_traits` entries are
CURIEs, and the axis/category rules hold *within* one record. It says nothing about the
graph those entries form ACROSS records. Nothing else did either -- before this script, no
file under `scripts/audit_*.py` read `parent_traits` at all, so a parent could name a
record that does not exist, or name a record that names it back, and every gate stayed
green. `go_hierarchy.py` guards against a cycle in the *upstream* GO release; the corpus's
own hierarchy was ungated.

That is not hypothetical. `seed_interpro_members.prints_parents()` returns `{}` and says
why: InterProScan's final source column is "post-processing sibling / hierarchical
relations", not descendants, and "earlier seeding misread those relations as a tree and
created cyclic `parent_traits`". The seeder fix shipped; the records it had already
written were never migrated, and 233 mutually-parented PRINTS pairs stayed on disk. This
audit is the gate that would have said so.

WHAT IS AN ERROR, AND WHY ONLY THESE TWO
-----------------------------------------
  CYCLE     `parent_traits` is `rdfs:subClassOf`. A term that is its own ancestor is
            incoherent under any reading, and it makes every consumer that walks the
            hierarchy -- the trait tree, true-path checks, ancestor closure -- either
            loop or silently truncate. There is no legitimate instance of this.

  DANGLING  a parent CURIE in a prefix THIS CORPUS MINTS RECORDS WITH, naming a term that
            is not a record. The prefix restriction is the whole point: most parents are
            external ontology terms this repo deliberately does not seed, and flagging
            those would be noise with no decision attached. But if 38k GO records exist
            and a parent names a GO term that is not among them, that parent resolves to
            nothing in this corpus -- the browser renders a dead link and ancestor walks
            stop early. Measured today: exactly one.

Cross-category parent edges are REPORTED, NOT FAILED. 66,370 of them are a known,
deliberate consequence of `migrate_trait_relations.py` keeping `parent_traits` as "the
backward-compatible biolink:subclass_of path" alongside the typed membership edge. Failing
on them would make this gate unrunnable on day one, and the decision they need is a
modelling one, not a repair. They are printed so the shape stays visible and a NEW kind of
cross-category edge is noticeable; `--max-cross-category` turns the count into a ceiling
for anyone who wants one.

Read-only. Stdlib only -- the record shape is seeder-generated and the three fields this
needs are line-oriented, so a full YAML parse per file would cost ~3x for nothing.

    python3 scripts/audit_hierarchy.py
    python3 scripts/audit_hierarchy.py --quiet
    python3 scripts/audit_hierarchy.py --max-cross-category 66370
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TRAITS = REPO_ROOT / "data" / "traits"

# Bytes, not str: the files are UTF-8 and these three fields are ASCII, so decoding
# 429,421 records to read three lines each is pure cost.
_ID = re.compile(rb"^identifier:[ \t]*(\S+)[ \t]*$", re.M)
_CAT = re.compile(rb"^trait_category:[ \t]*(\S+)[ \t]*$", re.M)
# The `parent_traits:` line plus the contiguous `- CURIE` items under it. Both indent
# styles occur in the corpus (`  - X` from most seeders, `- X` from the yaml.dump-based
# ones), so the item indent is not anchored to a width.
_PARENTS = re.compile(rb"^parent_traits:[ \t]*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n)+)", re.M)
_ITEM = re.compile(rb"^[ \t]*-[ \t]*(\S+)[ \t]*$", re.M)


def scan(paths: list[str]) -> list[tuple[str, str, str, tuple[str, ...]]]:
    """(identifier, trait_category, relative path, parents) for each record read."""
    out = []
    for path in paths:
        try:
            blob = Path(path).read_bytes()
        except OSError:
            continue
        found = _ID.search(blob)
        if not found:
            continue                     # not a trait record (no identifier line)
        category = _CAT.search(blob)
        block = _PARENTS.search(blob)
        parents = tuple(m.group(1).decode() for m in _ITEM.finditer(block.group(1))) if block else ()
        out.append((
            found.group(1).decode(),
            category.group(1).decode() if category else "",
            os.path.relpath(path, REPO_ROOT),
            parents,
        ))
    return out


def load_corpus(workers: int) -> list[tuple[str, str, str, tuple[str, ...]]]:
    files = []
    for root, _dirs, names in os.walk(TRAITS):
        files.extend(os.path.join(root, n) for n in names if n.endswith(".yaml"))
    files.sort()
    if workers <= 1 or len(files) < 2000:
        return scan(files)
    size = len(files) // workers + 1
    chunks = [files[i:i + size] for i in range(0, len(files), size)]
    records: list = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(scan, chunks):
            records.extend(part)
    return records


def find_cycles(parents: dict[str, tuple[str, ...]]) -> list[list[str]]:
    """Every strongly-connected component of size > 1, plus every self-parent.

    Tarjan, iterative: the recursive form overflows on a 429k-node graph, and raising the
    recursion limit to cover it trades a clear failure for a segfault.
    """
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []
    counter = 0

    for root in parents:
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            node, child_i = work[-1]
            if child_i == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            kids = parents[node]
            if child_i < len(kids):
                work[-1] = (node, child_i + 1)
                kid = kids[child_i]
                if kid not in parents:
                    continue                      # external term: not in this graph
                if kid not in index:
                    work.append((kid, 0))
                elif kid in on_stack:
                    low[node] = min(low[node], index[kid])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    popped = stack.pop()
                    on_stack.discard(popped)
                    component.append(popped)
                    if popped == node:
                        break
                if len(component) > 1 or node in kids:
                    components.append(sorted(component))
    return components


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quiet", action="store_true", help="summary only")
    ap.add_argument("--workers", type=int, default=min(8, (os.cpu_count() or 2)),
                    help="parallel readers (the graph is built from all of them)")
    ap.add_argument("--max-cross-category", type=int, default=None,
                    help="fail if cross-category parent edges exceed this ceiling")
    ap.add_argument("--json", default="", help="write the machine-readable report here")
    args = ap.parse_args()

    records = load_corpus(args.workers)
    if not records:
        print(f"FAIL: no records found under {TRAITS.relative_to(REPO_ROOT)}")
        return 1

    parents = {r[0]: r[3] for r in records}
    category = {r[0]: r[1] for r in records}
    where = {r[0]: r[2] for r in records}
    # Prefixes this corpus mints its own identifiers with; a parent in one of these must
    # resolve to a record. Everything else is an external term by construction.
    own_prefixes = {i.split(":", 1)[0] for i in parents}

    errors: list[str] = []

    components = find_cycles(parents)
    cycle_sources = Counter()
    for component in components:
        cycle_sources[component[0].split(":", 1)[0]] += 1
        members = ", ".join(f"{m} ({where[m]})" for m in component[:4])
        errors.append(f"parent_traits CYCLE over {len(component)} record(s): {members}")

    dangling: list[tuple[str, str]] = []
    for identifier, kids in parents.items():
        for kid in kids:
            prefix = kid.split(":", 1)[0]
            if prefix in own_prefixes and kid not in parents:
                dangling.append((identifier, kid))
                errors.append(f"DANGLING parent: {identifier} ({where[identifier]}) "
                              f"names {kid}, which is not a record in this corpus")

    cross = Counter()
    for identifier, kids in parents.items():
        mine = category.get(identifier, "")
        for kid in kids:
            theirs = category.get(kid)
            if theirs and mine and theirs != mine:
                cross[(mine, theirs)] += 1

    if not args.quiet:
        for line in errors[:40]:
            print(f"ERROR {line}")
        if len(errors) > 40:
            print(f"ERROR ... and {len(errors) - 40} more")
        if cross:
            print("\ncross-category parent edges (reported, not failed -- see the module "
                  "docstring):")
            for (child, parent), n in cross.most_common(12):
                print(f"  {n:7,}  {child} -> {parent}")
            if len(cross) > 12:
                print(f"  ... and {len(cross) - 12} further pairs")

    total_parent_edges = sum(len(v) for v in parents.values())
    print(f"\nhierarchy audit: {len(parents):,} records, {total_parent_edges:,} parent "
          f"edges, {sum(cross.values()):,} cross-category | "
          f"{len(components)} cycle(s), {len(dangling)} dangling")
    if cycle_sources:
        print("  cycles by source prefix: "
              + ", ".join(f"{k} {v}" for k, v in cycle_sources.most_common()))

    if args.json:
        report = {
            "records": len(parents),
            "parent_edges": total_parent_edges,
            "cycles": [list(c) for c in components],
            "dangling": [list(d) for d in dangling],
            "cross_category": {f"{a}->{b}": n for (a, b), n in sorted(cross.items())},
        }
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        # os.path.relpath, not Path.relative_to: a --json target outside the repo is a
        # legitimate choice (a scratch dir), and relative_to raises on it.
        print(f"  report written -> {os.path.relpath(out, REPO_ROOT)}")

    rc = 1 if errors else 0
    if args.max_cross_category is not None and sum(cross.values()) > args.max_cross_category:
        print(f"\nFAIL: {sum(cross.values()):,} cross-category parent edges exceeds the "
              f"ceiling of {args.max_cross_category:,}.")
        rc = 1
    if rc == 0:
        print("OK: no parent cycles, and every parent in a corpus-minted prefix resolves.")
    return rc


if __name__ == "__main__":
    sys.exit(main())
