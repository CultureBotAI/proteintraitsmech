#!/usr/bin/env python3
r"""Programmatic schema-quality probes (#496).

Run with `just audit-schema`. This local audit checks class reachability,
axis rules and attribute ranges. It also reports enum usage in YAML records.

WHAT IT PROBES, AND WHY THESE
------------------------------
Deliberately the checks the other gates do not make. `validate-strict` asks whether records
match the schema; `audit-graphs` asks whether graphs are structurally sound. Neither asks
whether the SCHEMA ITSELF is coherent:

  1. UNREACHABLE CLASSES -- a class no slot ranges over and nothing inherits from. Dead
     weight that still shows up in generated dataclasses and docs.
  2. UNUSED ENUM VALUES -- a permissible value no record uses. Not automatically wrong (a
     value can be aspirational), so this REPORTS rather than fails; the number is the
     point.
  3. RULES THAT CANNOT FIRE -- a precondition matching no permissible value. This repo's
     five axis/category rules are its central invariant, and a rule whose pattern matches
     nothing enforces nothing while looking exactly like enforcement.
  4. CATEGORIES NO RULE COVERS, AND RULES THAT BIND THE WRONG AXIS -- the converse of
     (3), and the more dangerous direction. A category with no rule tying it to an axis
     can be filed on any axis at all; and a rule that matches the right categories while
     asserting the WRONG axis is worse still, because it looks like enforcement and
     mis-axises every record it touches. The prefix->axis map the README states is what
     makes this a check on the invariant rather than on the mere existence of a rule.

  5. RANGES -- undefined attribute ranges fail. String fields with names
     suggesting a controlled value or identifier are review hints (#513).

Read-only. The enum scan includes traits and profiles and needs no upstream releases.
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

import yaml
from linkml_runtime import SCHEMA_DIRECTORY

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "src" / "proteintraitsmech" / "schema" / "proteintraitsmech.yaml"
TRAITS = ROOT / "data" / "traits"
# Explicit document roots, not only trait records. `ProteinProfile` ("A Swiss-Prot protein and the corpus
# trait classes it carries") is written to data/profiles, while `ProteinReference` is the
# release-stamped UniProt registry document used by the grounding workflow. Biophysical
# catalogs/observations are external document roots as well. Treating these
# as reachable only from ProteinTraitRecord would report an intentional document type as
# dead weight. Keep the complete root set explicit so deleting or renaming one also fails
# this audit.
ROOT_CLASSES = (
    "ProteinTraitRecord",
    "ProteinProfile",
    "ProteinReference",
    "GroundingEvidence",
    "BiophysicalDescriptorCatalog",
    "BiophysicalObservation",
    "MolecularEvidenceBundle",
    "AminoAcidPropertyCatalog",
)

# Categories deliberately NOT bound to an axis. README: "`UPPER` / `OTHER` are
# administrative and may appear on any axis." EXACT VALUES, not prefixes: the enum holds
# the bare PVs `UPPER` and `OTHER` and no `UPPER_*`/`OTHER_*` members, so exempting the
# whole namespace would have let a genuinely unbound `OTHER_UNBOUND_THING` through -- and
# `SEQ_OTHER` / `MIXED_OTHER` already exist, so that naming is not hypothetical.
AXIS_FREE_CATEGORIES = {"UPPER", "OTHER"}

# The prefix -> axis map the README states, which is what makes probe 3 a check on the
# invariant rather than on the mere existence of a rule. Without it a rule can match the
# right categories and assert the WRONG axis, and the audit reports "bound to an axis: yes".
PREFIX_AXIS = {
    "SEQ": "SEQUENCE",
    "STRUCT": "STRUCTURE",
    "MIXED": "SEQUENCE_STRUCTURE",
    "FUNC": "FUNCTION",
    "EVOL": "EVOLUTION",
}


def load_schema(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


# These names often describe controlled values or identifiers. A string may
# still be intentional, so they prompt review without failing the audit.
TYPED_NAME = re.compile(
    r"(?:^|_)(?:axis|category|kind|mode|phase|status|type|unit|units|term|ontology|curie|id)$",
    re.IGNORECASE,
)


def range_issues(schema: dict, directory: Path) -> tuple[list[str], list[str]]:
    """Resolve local declarations and imports before flagging undefined ranges."""
    known = set()
    pending = [(schema, directory)]
    seen = set()
    while pending:
        document, folder = pending.pop()
        for section in ("classes", "enums", "types"):
            known.update(document.get(section) or {})
        for name in document.get("imports") or []:
            if name == "linkml:types":
                path = SCHEMA_DIRECTORY / "types.yaml"
            else:
                path = folder / f"{name}.yaml"
                # An alternate schema can still use this checkout's shared module.
                if not path.is_file():
                    path = SCHEMA.parent / f"{name}.yaml"
            if path.is_file() and path not in seen:
                seen.add(path)
                pending.append((load_schema(path), path.parent))

    dangling, suspect = [], []
    for owner, cls in (schema.get("classes") or {}).items():
        if not isinstance(cls, dict):
            continue
        for name, attr in (cls.get("attributes") or {}).items():
            if not isinstance(attr, dict):
                continue
            target = attr.get("range")
            if isinstance(target, str) and target not in known:
                dangling.append(f"{owner}.{name} -> {target}")
            elif target == "string" and TYPED_NAME.search(name):
                suspect.append(f"{owner}.{name}")
    return dangling, suspect


def reachable_classes(schema: dict) -> set[str]:
    """Classes reachable from the root by slot ranges or inheritance.

    Walked rather than assumed: a class can be reached through a slot's `range`, through
    `is_a`, or by being a mixin, and counting only one of those would report the other two
    as dead.
    """
    classes = schema.get("classes") or {}
    seen: set[str] = set()
    stack = list(ROOT_CLASSES)
    while stack:
        name = stack.pop()
        if name in seen or name not in classes:
            continue
        seen.add(name)
        cls = classes[name]
        if not isinstance(cls, dict):
            continue  # malformed entry; probe 1 is not the schema linter
        for attr in (cls.get("attributes") or {}).values():
            if not isinstance(attr, dict):
                continue
            rng = attr.get("range")
            if rng in classes:
                stack.append(rng)
        for key in ("is_a", "mixins"):
            val = cls.get(key)
            for parent in [val] if isinstance(val, str) else (val or []):
                stack.append(parent)
    # anything that inherits FROM a reachable class is itself reachable
    for _ in range(len(classes)):
        grew = False
        for name, cls in classes.items():
            if name in seen or not isinstance(cls, dict):
                continue
            parents = [cls.get("is_a")] + list(cls.get("mixins") or [])
            if any(p in seen for p in parents if p):
                seen.add(name)
                grew = True
        if not grew:
            break
    return seen


def enum_usage(schema: dict, traits: Path) -> tuple[dict[str, collections.Counter], int]:
    """Count permissible values on their declaring class in trait and profile YAML."""
    classes = schema.get("classes") or {}
    enums = schema.get("enums") or {}
    counts: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)

    def visit(owner, record):
        if not isinstance(record, dict):
            return
        attributes = classes[owner].get("attributes") or {}
        for name, value in record.items():
            target = (attributes.get(name) or {}).get("range")
            if target not in enums and target not in classes:
                continue
            for item in value if isinstance(value, list) else [value]:
                if target in classes:
                    visit(target, item)
                elif isinstance(item, str) and item in enums[target]["permissible_values"]:
                    counts[target][item] += 1

    if not traits.is_dir():
        return counts, 0
    records_read = 0
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for root, owner in ((traits, "ProteinTraitRecord"), (traits.parent / "profiles", "ProteinProfile")):
        for path in root.rglob("*.y*ml"):
            if path.suffix not in {".yaml", ".yml"}:
                continue
            with path.open(encoding="utf-8", errors="replace") as handle:
                visit(owner, yaml.load(handle, Loader=loader))
            records_read += 1
    return counts, records_read


def rule_coverage(schema: dict) -> tuple[list[str], list[str]]:
    """(rules whose precondition matches no enum value, category prefixes no rule covers).

    The second is the dangerous direction. A `SEQ_*` category with no rule binding it to
    the SEQUENCE axis can be filed on any axis, and every record carrying it validates.
    """
    cls = (schema.get("classes") or {}).get("ProteinTraitRecord") or {}
    categories = list(
        ((schema.get("enums") or {}).get("ProteinTraitCategoryEnum") or {}).get(
            "permissible_values"
        )
        or {}
    )
    dead: list[str] = []
    covered: set[str] = set()
    for rule in cls.get("rules") or []:
        title = rule.get("title", "<untitled>")
        pre = (rule.get("preconditions") or {}).get("slot_conditions") or {}
        cond = pre.get("trait_category") or {}
        pattern = cond.get("pattern")
        if not pattern:
            # NOT a silent `continue`. A precondition using `equals_string` or `any_of`
            # was skipped entirely, so a whole class of dead rule was unauditable -- and
            # a LIVE one of that shape would make the coverage check below emit a false
            # failure, because its categories never entered `covered`.
            if cond:
                dead.append(
                    f"{title}: precondition on trait_category uses "
                    f"{sorted(cond)} which this probe cannot evaluate"
                )
            continue
        matching = [c for c in categories if re.search(pattern, c)]
        if not matching:
            dead.append(f"{title} (pattern {pattern!r} matches no category)")
            continue
        # THE AXIS IT ASSERTS, not merely that it asserts one. A rule matching every
        # FUNC_* category and requiring `EVOLUTION` would previously have passed as
        # "bound to an axis", while requiring every FUNC record to be mis-axised.
        want = (
            ((rule.get("postconditions") or {}).get("slot_conditions") or {}).get("trait_axis")
            or {}
        ).get("equals_string")
        prefixes = {c.split("_")[0] for c in matching if "_" in c}
        for prefix in sorted(prefixes):
            expected = PREFIX_AXIS.get(prefix)
            if expected and want and want != expected:
                dead.append(
                    f"{title}: matches {prefix}_* but asserts trait_axis "
                    f"{want!r}, and the README binds {prefix}_* to {expected!r}"
                )
        covered.update(matching)
    uncovered = sorted(set(categories) - covered - AXIS_FREE_CATEGORIES)
    return dead, uncovered


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--schema", default=str(SCHEMA))
    ap.add_argument("--traits", default=str(TRAITS),
                    help="traits directory (its sibling profiles directory is included)")
    ap.add_argument("--schema-only", action="store_true",
                    help="check the schema without reading records or counting enum usage")
    ap.add_argument("--show", type=int, default=12)
    ap.add_argument(
        "--allow-empty-corpus",
        action="store_true",
        help="permit a run that reads no records; for schema-only unit tests. "
        "Without it an unreadable corpus is a failure, not a clean pass "
        "(#534)",
    )
    args = ap.parse_args()

    schema_path = Path(args.schema)
    if not schema_path.is_file():
        print(f"FAIL: {schema_path} not found")
        return 2
    schema = load_schema(schema_path)
    classes = schema.get("classes") or {}
    enums = schema.get("enums") or {}
    if not classes:
        # #418/#432/#469: a probe that read nothing must not report a clean schema.
        print("FAIL: the schema declares no classes; this examined nothing.")
        return 1
    print(f"schema: {len(classes)} classes, {len(enums)} enums")

    failures = 0

    # STALENESS OF THE EXEMPTIONS. Additions were asked about; removals were silent, and
    # that is the direction that turns an exemption into a lie -- delete `ProteinProfile`
    # and ROOT_CLASSES goes on naming it with nothing to notice.
    ghost_roots = [r for r in ROOT_CLASSES if r not in classes]
    if ghost_roots:
        failures += 1
        print(
            f"\nFAIL: ROOT_CLASSES names {len(ghost_roots)} class(es) the schema no "
            f"longer declares: {', '.join(ghost_roots)}"
        )
    all_categories = set(
        ((enums.get("ProteinTraitCategoryEnum") or {}).get("permissible_values") or {})
    )
    ghost_free = sorted(AXIS_FREE_CATEGORIES - all_categories)
    if ghost_free and all_categories:
        failures += 1
        print(
            f"\nFAIL: AXIS_FREE_CATEGORIES names {len(ghost_free)} value(s) the enum no "
            f"longer declares: {', '.join(ghost_free)}"
        )

    dangling, suspect = range_issues(schema, schema_path.parent)
    if dangling:
        failures += 1
        print(f"\nFAIL: {len(dangling)} undefined attribute range(s)")
        for line in dangling[: args.show]:
            print(f"  {line}")
    if suspect:
        print(f"\nFor review: {len(suspect)} string attribute(s) may need a typed range")
        for line in suspect[: args.show]:
            print(f"  {line}")

    reachable = reachable_classes(schema)
    orphans = sorted(set(classes) - reachable)
    if orphans:
        failures += 1
        print(
            f"\nFAIL: {len(orphans)} class(es) unreachable from any root "
            f"({', '.join(ROOT_CLASSES)}) -- no slot "
            f"ranges over them and nothing inherits from them:"
        )
        for name in orphans[: args.show]:
            print(f"  {name}")
    else:
        print(f"  every class reachable from a root: yes ({len(reachable)})")

    dead_rules, uncovered = rule_coverage(schema)
    if dead_rules:
        failures += 1
        print(
            f"\nFAIL: {len(dead_rules)} rule(s) whose precondition matches no category. "
            f"A rule matching nothing enforces nothing while looking like enforcement:"
        )
        for line in dead_rules:
            print(f"  {line}")
    if uncovered:
        failures += 1
        print(
            f"\nFAIL: {len(uncovered)} categor(ies) no axis rule covers. A "
            f"category with no rule binding it to an axis can be filed on ANY axis:"
        )
        for category in uncovered[: args.show]:
            print(f"  {category}")
    if not dead_rules and not uncovered:
        print("  every category prefix is bound to an axis by a rule: yes")

    if args.schema_only:
        print("\nEnum usage skipped (--schema-only).")
        return 1 if failures else 0

    usage, records_read = enum_usage(schema, Path(args.traits))
    if records_read == 0 and not args.allow_empty_corpus:
        # The guard above covers an empty SCHEMA. This covers an empty CORPUS, which
        # the original missed: a reorganisation, a wrong --traits default, or an early
        # out in enum_usage produced a green `just audit-schema` in CI having measured
        # nothing at all (#534).
        print(
            f"\nFAIL: read no records under {args.traits}; enum usage was not measured. "
            f"Pass --allow-empty-corpus if that is intended."
        )
        return 1
    if records_read:
        print("\nunused permissible values (reported, not failed -- a value may be aspirational):")
        total_unused = 0
        for name, spec in sorted(enums.items()):
            values = set((spec.get("permissible_values") or {}))
            unused = sorted(values - set(usage.get(name, {})))
            if unused:
                total_unused += len(unused)
                shown = ", ".join(unused[:6]) + (" …" if len(unused) > 6 else "")
                print(f"  {name:<28} {len(unused):>3} of {len(values):<3}  {shown}")
        print(f"  total unused: {total_unused}")
    else:
        print("\n(no records read, so enum usage was not measured)")

    if failures:
        return 1
    print("\nOK: schema is internally coherent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
