#!/usr/bin/env python3
"""Align the FUNC_COFACTOR_REQUIREMENT set with the cofactor vocabularies of the
sibling projects MicroGrowAgents (growth-media cofactors) and PFASCommunityAgents
(degradation cofactors), with verified ChEBI links where available.

seed_chebi_cofactor.py populates ~239 cofactors automatically from ChEBI's
`has_role cofactor` subtree. MicroGrowAgents additionally *curates* ~68 cofactors
— metals (incl. lanthanides for methylotrophy), active vitamin forms (B12, CoQ,
folate), nucleotide/energy cofactors, and methanogenesis cofactors (F420, CoM,
CoB, methanophenazine) — many of which ChEBI does not tag with the cofactor role,
so they are absent from our set. PFAS references a few by name (FAD, NAD,
cobalamin, corrinoid). This script:

  1. Reads the MG cofactor reference tables (sibling repo, read-only) and adds a
     FUNC_COFACTOR_REQUIREMENT record for each curated cofactor we are missing —
     ChEBI-grounded, provenance-tagged as aligned with MicroGrowAgents.
  2. Writes data/mappings/cofactor_crosswalk.tsv: the 3-way shared vocabulary
     (chebi_id · our trait id · cofactor name · MG cofactor_id · MG category ·
     PFAS name). Blank chebi_id means no exact join. A blank trait column
     means this mapping alone does not establish a local trait record.

Set MICROGROWAGENTS_ROOT to the checkout containing data/references/cofactors_*.tsv
or pass --mg-root to override it. If those tables are absent from a configured
checkout, the crosswalk still lists our + PFAS entries.
License stays CC-BY 4.0 (ChEBI) — we independently
ground to the same ChEBI ids; MG is cited as curation provenance, not relicensed.

Idempotent; dry-run unless --apply. Stdlib-only.
"""

from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from record_io import RESEED_FORCE_HELP, write_record  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from seed_chebi_cofactor import (  # noqa: E402
    cofactor_definition, load_names, slug, clean, yaml_escape, folded, rid, LICENSE, OUT_DIR)

REPO_ROOT = Path(__file__).resolve().parent.parent
COFACTOR_ROOT = "23357"
CROSSWALK = REPO_ROOT / "data" / "mappings" / "cofactor_crosswalk.tsv"

# PFAS (PFASCommunityAgents) references cofactors by name only — pin the obvious
# ChEBI groundings so the crosswalk carries the PFAS column.
PFAS_NAME_CHEBI = {
    "CHEBI:16238": "FAD", "CHEBI:15846": "NAD", "CHEBI:30411": "cobalamin",
    "CHEBI:33913": "corrinoid",
}


# Reviewed against ChEBI compounds.tsv.gz and names.tsv.gz (#628). The
# MicroGrowAgents abbreviation is distinct from the preferred ChEBI label.
CORRECTIONS = {
    "Eu": ("32999", "europium atom"),
    "Gd": ("33375", "gadolinium atom"),
    "Tb": ("33376", "terbium atom"),
    "Dy": ("33377", "dysprosium atom"),
    "Pr": ("49828", "praseodymium atom"),
    "W": ("27998", "tungsten"),
    "pantothenate": ("16454", "pantothenate"),
    "H4MPT": ("17321", "5,6,7,8-tetrahydromethanopterin"),
    "vitamin B12": ("176843", "vitamin B12"),
    "CoM": ("17905", "coenzyme M"),
    "CoB": ("28890", "coenzyme B"),
    "siroheme": ("28599", "siroheme"),
    "heme C": ("60562", "ferroheme c"),
    "heme A": ("24479", "heme a"),
    "methanophenazine": ("29118", "methanophenazine"),
    "mycofactocin": ("167637", "mycofactocin"),
}


# Different spellings in the existing catalog. Pin the ChEBI side of each
# entry so a changed source ID cannot silently reassign an abbreviation.
PREFERRED = {
    "NAD": "NAD+", "CoA": "coenzyme A", "SAM": "S-adenosyl-L-methionine",
    "THF": "(6S)-5,6,7,8-tetrahydrofolic acid", "vitamin B7": "biotin",
    "cGMP": "3',5'-cyclic GMP", "cAMP": "3',5'-cyclic AMP",
    "vitamin K2": "menaquinone", "coenzyme Q": "ubiquinones",
    "vitamin B2": "riboflavin", "retinal": "all-trans-retinal",
    "PAPS": "3'-phospho-5'-adenylyl sulfate", "PQQ": "pyrroloquinoline quinone",
    "PLP": "pyridoxal 5'-phosphate", "TPP": "thiamine(1+) diphosphate",
    "Fe-S cluster": "iron-sulfur cluster", "Fe": "iron atom", "Zn": "zinc atom",
    "Mg": "magnesium(2+)", "Cu": "copper atom", "Mn": "manganese(2+)",
    "Ca": "calcium(2+)", "Co": "cobalt(2+)", "Ni": "nickel(2+)",
    "La": "lanthanum atom", "Ce": "cerium", "Nd": "neodymium atom",
    "Sm": "samarium atom", "Er": "erbium", "Tm": "thulium atom",
    "Yb": "ytterbium", "Lu": "lutetium atom", "Ho": "holmium atom",
    # Keep the existing scope of these two entries pending curator review.
    "lipoate": "(R)-lipoic acid", "heme b": "heme",
}


def checked_id(claimed, term, names):
    """Check the target before linking. Neither a family nor a protein is an exact hit."""
    if term in {"F420", "biotin carboxyl carrier protein"}:
        return ""
    source = claimed.removeprefix("CHEBI:")
    number, expected = CORRECTIONS.get(term, (source, PREFERRED.get(term, term)))
    if not names.get(number):
        return ""
    if names[number] != expected:
        raise ValueError(f"{term}: expected CHEBI:{number} to be {expected!r}")
    return "CHEBI:" + number


def align_sources(records, mg, names):
    # Resolve into fresh indexes so a shift like Eu -> Gd -> Tb never overwrites
    # the next input. A native record keeps its identity and takes precedence.
    ours = {cid: trait for cid, (trait, term) in records.items() if not term}
    linked, held = {}, {}
    for cid, (trait, term) in records.items():
        if not term:
            continue
        target = checked_id(cid, term, names)
        if not target or target in ours:
            reason = (f"{target} already has {ours[target]}" if target
                      else f"no verified exact link for {cid}")
            print(f"Unlinked {trait} ({term}): {reason}", file=sys.stderr)
            if term in held:
                raise ValueError(f"duplicate pending traits for {term}")
            held[term] = (trait, {})
        else:
            ours[target] = trait
    for cid, source in mg.items():
        term = source.get("name", "")
        target = checked_id(cid, term, names)
        if target:
            if target in linked:
                raise ValueError(f"multiple MicroGrowAgents rows resolve to {target}")
            linked[target] = source
        else:
            held[term] = (held.get(term, ("", {}))[0], source)
    return ours, linked, held


def load_mg_cofactors(mg_root: Path) -> dict[str, dict]:
    """chebi_id → {name, category, cofactor_id} from MG's reference TSVs."""
    meta: dict[str, dict] = {}
    refs = sorted(glob.glob(str(mg_root / "data/references/cofactors_complete*.tsv")))
    refs += sorted(glob.glob(str(mg_root / "data/references/cofactors_metals*.tsv")))
    for tsv in refs:
        try:
            with open(tsv, encoding="utf-8") as fh:
                for r in csv.DictReader(fh, delimiter="\t"):
                    cid = (r.get("chebi_id") or "").strip()
                    if not cid.startswith("CHEBI:"):
                        continue
                    # Two different entries claim this ID in the same table.
                    # Only heme C has a reviewed replacement (#645).
                    term = (r.get("chemical_name") or "").strip()
                    if (cid, term) == ("CHEBI:60052", "heme d1"):
                        print(f"Skipping {term}: conflicting {cid} in {tsv}", file=sys.stderr)
                        continue
                    m = meta.setdefault(cid, {})
                    if term and m.get("name", term) != term:
                        raise ValueError(f"conflicting MicroGrowAgents names for {cid}")
                    for src, dst in [("chemical_name", "name"), ("category", "category"),
                                     ("cofactor_id", "cofactor_id")]:
                        v = (r.get(src) or "").strip()
                        if v and not m.get(dst):
                            m[dst] = v
        except FileNotFoundError:
            continue
    return meta


def our_chebi_ids() -> dict[str, tuple[str, str]]:
    """Keep the original trait ID and, for aligned traits, the recorded MG name."""
    out = {}
    for p in OUT_DIR.glob("*.yaml"):
        t = p.read_text(encoding="utf-8")
        i = re.search(r"(?m)^identifier:\s*(\S+)", t)
        x = re.search(r"(?m)^\s*-\s*(CHEBI:\d+)", t)
        if i and x:
            term = ""
            if "cofactor curated by MicroGrowAgents" in t:
                label = re.search(r'(?m)^label: "requires (.+)"$', t)
                if not label:
                    raise ValueError(f"{p}: missing aligned cofactor name")
                term = label.group(1)
            if x.group(1) in out:
                raise ValueError(f"{p}: duplicate trait for {x.group(1)}")
            out[x.group(1)] = (i.group(1), term)
    return out


def build_aligned(chid, name, defn, mg):
    """A FUNC_COFACTOR_REQUIREMENT record for an MG-curated cofactor we lack."""
    lines = [f"identifier: {rid(chid)}", f"label: {yaml_escape('requires ' + name)}"]
    cat = mg.get("category", "").replace("_", " ")
    d = (f"The functional requirement for {name} (CHEBI:{chid}) as a cofactor"
         + (f" ({cat})" if cat else "") + ".")
    extra = cofactor_definition(chid, defn)
    if extra:
        d = f"{d} {extra}"
    f = folded(d)
    lines += [f"definition: {f[0]}", *f[1:]]
    source = "ChEBI (cofactor curated by MicroGrowAgents)"
    if mg.get("category"):
        source += f" [category={mg['category']}]"
    lines += [f"definition_source: {yaml_escape(source)}",
              "trait_axis: FUNCTION",
              "trait_category: FUNC_COFACTOR_REQUIREMENT", "term_kind: CLASS",
              "mapping_status: SEEDED",
              "parent_traits:", f"  - {rid(COFACTOR_ROOT)}"]
    alias = mg.get("cofactor_id")
    if alias:
        lines += ["synonyms:", f"  - synonym_text: {yaml_escape(alias)}",
                  "    synonym_type: RELATED_SYNONYM", "    source: MicroGrowAgents"]
    lines += ["xrefs:", f"  - CHEBI:{chid}"]
    lines.append(f"license: {LICENSE}")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help=RESEED_FORCE_HELP)
    ap.add_argument("--mg-root", default=os.environ.get("MICROGROWAGENTS_ROOT"),
                    help="MicroGrowAgents checkout (defaults to MICROGROWAGENTS_ROOT)")
    args = ap.parse_args()
    if not args.mg_root:
        ap.error("set MICROGROWAGENTS_ROOT or pass --mg-root to the MicroGrowAgents "
                 "checkout containing data/references/cofactors_*.tsv")

    name, defn = load_names()
    records = our_chebi_ids()
    sources = load_mg_cofactors(Path(args.mg_root))
    ours, mg, held = align_sources(records, sources, name)
    pfas = {cid: term for cid, term in PFAS_NAME_CHEBI.items() if checked_id(cid, term, name)}
    for cid in ours:
        if not name.get(cid.removeprefix("CHEBI:")):
            raise ValueError(f"{cid}: missing ChEBI label for {ours[cid]}")
    if not sources:
        print(f"warning: no MG cofactor tables under {args.mg_root} — "
              f"crosswalk will cover only our + PFAS entries", file=sys.stderr)

    # A crosswalk correction alone must not mint or rename a trait.
    missing = [c for c in mg if c not in ours and mg[c].get("name") not in CORRECTIONS]
    written = skipped = 0
    for chid in sorted(missing, key=lambda c: int(c.split(":")[1])):
        nm = mg[chid].get("name") or name.get(chid.split(":")[1]) or chid
        path = OUT_DIR / f"{slug(nm)}-chebi{chid.split(':')[1]}.yaml"
        our_id = rid(chid.split(":")[1])
        ours[chid] = our_id            # so the crosswalk sees it
        if path.exists() and not args.force:
            skipped += 1
        else:
            write_record(path, lambda: build_aligned(chid.split(":")[1], nm, defn, mg[chid]),
                         dry_run=not args.apply)
            if args.apply:
                written += 1

    # 3-way crosswalk over the union of all chebi ids seen anywhere
    all_ids = sorted(set(ours) | set(mg) | set(pfas),
                     key=lambda c: int(c.split(":")[1]))
    rows = [["chebi_id", "proteintraitsmech_trait", "cofactor_name",
             "microgrowagents_cofactor_id", "microgrowagents_category",
             "pfas_name"]]
    for c in all_ids:
        loc = c.split(":")[1]
        nm = (mg.get(c, {}).get("name") or name.get(loc) or "")
        rows.append([c, ours.get(c, ""), clean(nm),
                     mg.get(c, {}).get("cofactor_id", ""),
                     mg.get(c, {}).get("category", ""),
                     pfas.get(c, "")])
    for term, (trait, source) in sorted(held.items()):
        rows.append(["", trait, term, source.get("cofactor_id", ""), source.get("category", ""), ""])
    if args.apply:
        CROSSWALK.parent.mkdir(parents=True, exist_ok=True)
        with CROSSWALK.open("w", encoding="utf-8", newline="") as fh:
            csv.writer(fh, delimiter="\t").writerows(rows)

    print(f"Cofactor alignment: MG={len(sources)} curated, ours(before)={len(records)}, "
          f"MG-missing-from-ours={len(missing)} → {'added' if args.apply else 'would add'} "
          f"{written if args.apply else len(missing)-skipped}; skipped {skipped}.")
    print(f"Crosswalk: {len(all_ids)} ChEBI links, {len(held)} unlinked rows "
          f"({'wrote ' + str(CROSSWALK.relative_to(REPO_ROOT)) if args.apply else 'dry-run'}); "
          f"PFAS-named={len(pfas)}.")
    if not args.apply:
        print("Dry-run — re-run with --apply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
