#!/usr/bin/env python3
"""Seed macromolecular-complex traits from the EBI Complex Portal (ComplexTAB) →
FUNCTION / FUNC_INTERACTION_PARTNER.

A curated stable complex is a reusable, class-level interaction trait ("is a
subunit of complex X, whose partners are …") — unlike raw pairwise PPIs
(IntAct/BioGRID/STRING), which are per-protein-pair instances and are NOT seeded
(protein-trait-sources-round3). One FUNC_INTERACTION_PARTNER record per complex;
its member molecules become `trait_relations` (biolink:has_part) edges — UniProt
subunits, subcomplexes (ComplexPortal), and RNAs (RNAcentral) — and its GO
"complex" annotation becomes the parent trait.

Inputs (fetch via `just fetch-complexportal`, gitignored): one ComplexTAB TSV per
species under data/raw/complexportal/<taxon>.tsv. Columns: 1 Complex ac,
2 Recommended name, 4 Taxonomy id, 5 members (with stoichiometry), 8 GO
annotations, 9 cross references, 10 Description.

Licence: CC0 (EBI Complex Portal / IntAct). Idempotent; dry-run unless --apply.
Stdlib-only.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lossy_text_errata import repair as _repair_lossy  # noqa: E402
import complexportal_errata as errata  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_io import write_record  # noqa: E402
from yaml_emit import folded, yaml_escape  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW = REPO_ROOT / "data" / "raw" / "complexportal"
OUT_DIR = REPO_ROOT / "data" / "traits" / "function" / "interaction_partner" / "complexportal"
LICENSE = "CC0 (EBI Complex Portal)"
GENERIC_COMPLEX = "GO:0032991"          # protein-containing complex
MAX_MEMBERS = 60
_SLUG_RE = re.compile(r"[^A-Za-z0-9]+")


def slug(t): return (_SLUG_RE.sub("-", (t or "").lower()).strip("-")[:70]) or "complex"


_OBJ_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*:[A-Za-z0-9._-]+$")


def member_curie(token: str) -> str | None:
    """Map a ComplexTAB member accession to a CURIE for a has_part edge."""
    t = token.strip()
    if not t:
        return None
    if t.startswith("CHEBI:"):
        return None                         # ligands handled elsewhere / skipped
    if t.startswith("CPX-"):
        c = f"ComplexPortal:{t}"
    elif t.startswith("URS"):
        c = f"RNAcentral:{t}"
    elif t.startswith("EBI-"):
        return None                         # internal interactor id
    else:
        c = f"UniProtKB:{t}"                # UniProt accession (maybe isoform/chain)
    return c if _OBJ_RE.match(c) else None


def parse_go(field: str):
    """[(id, name), …] from 'GO:xxxx(name)|GO:yyyy(name)'."""
    out = []
    for m in re.finditer(r"(GO:\d+)\(([^)]*)\)", field or ""):
        out.append((m.group(1), m.group(2)))
    return out


GO_ROOTS = {
    "localization": "cellular_component",
    "pathway": "biological_process",
    "molecular_function": "molecular_function",
}


def go_complex_index() -> dict[str, tuple[str, tuple[str, ...]]]:
    """GO CURIE -> (aspect, is_a parents), read from this corpus's own GO records.

    `parent_traits` is `rdfs:subClassOf`, so choosing one needs GO's ASPECT and its
    ANCESTRY, and ComplexTAB supplies neither -- only `GO:xxxx(name)` pairs. Rather than
    add a second gitignored raw dependency (go-basic.obo) to this seeder, the structure is
    read from the GO records already committed under data/traits/function/*/go/, which
    `seed_obo.py` writes from the same release. Coverage is effectively complete: 4,076
    cellular_component records against 4,077 non-obsolete CC terms in GO 2026-07.

    Reading the corpus also makes the choice self-consistent by construction -- a parent
    this returns is a record that EXISTS here, so the selector cannot mint the dangling
    reference that `audit_hierarchy` reports (CPX-1711 named GO:0097344, an obsolete term
    absent from the corpus).
    """
    index: dict[str, tuple[str, tuple[str, ...]]] = {}
    for subdir, aspect in GO_ROOTS.items():
        root = REPO_ROOT / "data" / "traits" / "function" / subdir / "go"
        if not root.is_dir():
            continue
        for path in root.glob("*.yaml"):
            text = path.read_text(encoding="utf-8", errors="replace")
            found = re.search(r"^identifier:[ \t]*(GO:\d+)[ \t]*$", text, re.M)
            if not found:
                continue
            block = re.search(r"^parent_traits:[ \t]*\n((?:[ \t]*-[ \t]*\S+[ \t]*\n)+)",
                              text, re.M)
            parents = tuple(re.findall(r"^[ \t]*-[ \t]*(\S+)[ \t]*$", block.group(1), re.M)
                            ) if block else ()
            index[found.group(1)] = (aspect, parents)
    return index


def complex_depth(curie: str, index: dict, _seen: frozenset = frozenset()) -> int | None:
    """Longest is_a distance from `curie` up to GO:0032991, or None if it is not a
    descendant of it at all. `_seen` guards a cycle in the input rather than trusting it."""
    if curie == GENERIC_COMPLEX:
        return 0
    entry = index.get(curie)
    if not entry or curie in _seen:
        return None
    depths = [d for d in (complex_depth(p, index, _seen | {curie}) for p in entry[1])
              if d is not None]
    return max(depths) + 1 if depths else None


def complex_parent(gos, index: dict | None = None):
    """The most specific GO *protein-containing complex* class among `gos`, else generic.

    WHAT THIS REPLACED, AND WHY IT WAS WRONG. The previous rule was
    `[gid for gid, nm in gos if "complex" in nm.lower()][0]` -- the FIRST GO term whose
    NAME contains the substring "complex", in ComplexTAB field order, under a docstring
    claiming "most-specific". Substring-on-a-label is not a type check and field order is
    not specificity, so it failed in both directions at once:

      * 67 records took a GO *process* or *function* as their subclass parent, because
        those names also contain the word -- "Anaphase-promoting complex" `is_a`
        *anaphase-promoting complex-dependent catabolic process*, TFIID `is_a` *RNA
        polymerase II preinitiation complex assembly*, the 7SK snRNP `is_a` *P-TEFb
        complex binding*;
      * 338 fell back to the generic root although a specific complex class sat in their
        own annotations, because that class's name lacks the literal word -- a
        mitochondrial small ribosomal subunit, a nucleosome.

    The replacement asks the two questions the relation actually requires: is the
    candidate in the `cellular_component` aspect, and is it an `is_a` descendant of
    GO:0032991? Among those that are, the deepest wins; ComplexTAB order breaks a tie, so
    the result is deterministic. A record with no qualifying candidate keeps the generic
    root, which is weak but type-correct -- it is a complex class.
    """
    if index is None:
        index = go_complex_index()
    scored = []
    for position, (gid, _name) in enumerate(gos):
        if gid == GENERIC_COMPLEX or index.get(gid, ("", ()))[0] != "cellular_component":
            continue
        depth = complex_depth(gid, index)
        if depth is not None:
            scored.append((depth, -position, gid))
    return max(scored)[2] if scored else GENERIC_COMPLEX


def build_yaml(ac, name, taxon_name, members, subparts, gos, description,
               go_index: dict | None = None):
    label = name or ac
    n = len(members) + len(subparts)
    d = description.strip() if description and description.strip() != "-" else \
        f"The {label}."
    d = errata.correct_description(ac, d, members, subparts)
    tail = f" A curated stable macromolecular complex (Complex Portal) with {n} " \
           f"subunit{'s' if n != 1 else ''}"
    tail += f", from {taxon_name}." if taxon_name else "."
    d = d.rstrip(".") + "." + tail
    lines = [f"identifier: ComplexPortal:{ac}", f"label: {yaml_escape(label)}"]
    f = folded(_repair_lossy(d))   # 3'->5' arrow (#139)
    lines += [f"definition: {f[0]}", *f[1:]]
    corrected = ac == errata.ACCESSION
    source = yaml_escape(errata.DEFINITION_SOURCE) if corrected else "Complex Portal"
    status = "PROPOSED" if corrected else "SEEDED"
    lines += [f"definition_source: {source}", "trait_axis: FUNCTION",
              "trait_category: FUNC_INTERACTION_PARTNER", "term_kind: CLASS",
              f"mapping_status: {status}",
              "parent_traits:", f"  - {complex_parent(gos, go_index)}"]
    rels = ([("biolink:has_part", c) for c in members]
            + [("biolink:has_part", c) for c in subparts])[:MAX_MEMBERS]
    if rels:
        lines.append("trait_relations:")
        for pred, obj in rels:
            lines += [f"  - predicate: {pred}", f"    object: {obj}",
                      "    relation_source: Complex Portal"]
    xr = [gid for gid, _ in gos][:8]
    if xr:
        lines += ["xrefs:"] + [f"  - {x}" for x in xr]
    if corrected:
        lines.extend(block.rstrip("\n") for block in errata.metadata_blocks().values())
    lines.append(f"license: {LICENSE}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    tsvs = sorted(RAW.glob("*.tsv"))
    if not tsvs:
        print("missing data/raw/complexportal/*.tsv; run `just fetch-complexportal`",
              file=sys.stderr)
        return 2

    # Built once: 38k GO records are read per call, and `complex_parent` is called per
    # complex. Not fatal when empty -- a checkout that has not seeded GO yet still gets
    # type-correct generic parents -- but loud, because every record silently becoming
    # generic is the failure this selector was rewritten to stop producing.
    go_index = go_complex_index()
    if not go_index:
        print("WARNING: no GO records under data/traits/function/*/go -- every complex "
              "will take the generic GO:0032991 parent. Seed GO first for specific "
              "parents.", file=sys.stderr)

    written = skipped = total = 0
    planned = []
    for tsv in tsvs:
        for line in tsv.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("#") or not line.strip():
                continue
            c = line.split("\t")
            if len(c) < 10 or not c[0].startswith("CPX-"):
                continue
            ac, name = c[0].strip(), c[1].strip()
            taxon = c[3].strip()
            taxon_name = (re.search(r"\(([^)]+)\)", taxon) or [None, ""])[1]
            members, subparts = [], []
            for tok in c[4].split("|"):
                acc = tok.split("(")[0].strip()
                cur = member_curie(acc)
                if not cur:
                    continue
                (subparts if cur.startswith("ComplexPortal:") else members).append(cur)
            gos = parse_go(c[7])
            total += 1
            path = OUT_DIR / f"{slug(name or ac)}-{ac.lower()}.yaml"
            if path.exists() and not args.force:
                skipped += 1
                continue
            # Preview and apply use the same guards. Complete source preflight
            # before any writes, so erratum drift cannot strand a partial batch.
            try:
                text = build_yaml(ac, name, taxon_name, members, subparts, gos, c[9],
                                  go_index)
            except ValueError as exc:
                print(f"FAIL: {tsv.name} {ac}: {exc}", file=sys.stderr)
                return 1
            planned.append((path, text))

    if args.apply:
        for path, text in planned:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_record(path, text)
            written += 1

    print(f"Complex Portal: {total} complexes across {len(tsvs)} species → "
          f"FUNC_INTERACTION_PARTNER.")
    if args.apply:
        print(f"Wrote {written}; skipped {skipped} existing.")
    else:
        print(f"Dry-run — would write {total - skipped}; {skipped} exist.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
