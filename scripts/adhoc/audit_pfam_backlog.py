"""Reconcile the queue at the two-cohort checkpoint in #1869, 2026-12-23.

Inputs are the pinned private census, accession ledger and Git trait blobs.
Print aggregate counts only. This does not inspect sequences or assign ISA.
"""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.build_plant_pfam_catalogue import ALL_TAXA_SHA256  # noqa: E402
from adhoc.plant_panel_inputs import MANIFEST, accession_rows, sha  # noqa: E402
from adhoc.select_pfam_species_pairs import GROUPS, lead_taxa  # noqa: E402
from adhoc.select_plant_pfam import traits  # noqa: E402
from pfam_isa_inputs import (  # noqa: E402
    ALL_TAXA_MODELS, CELLULAR_MODELS, PAIRED_MODELS, REFERENCE_MODELS, YEAST_MAIZE_MODELS,
)

# Before the #1871 follow-up. Keep this historical audit independent of the moving PR head.
BASE = "1c4783c9acfbd2a0e6348fc1b84c0dc6c75c256d"
REFERENCE = frozenset().union(*GROUPS.values())
CONTROLS = {"yeast-maize": "PF17114", "cellular": "PF02429"}


def bind(candidates, catalogue):
    """Reconcile version, source bytes and all distinct leads before subtracting profiles."""
    bound = set()
    for accession, row in catalogue.items():
        key = accession.split(".")[0]
        source = candidates.get(key)
        if (not source or key in bound or source["model"] != accession
                or row["trait_sha256"] != source["sha256"]
                or tuple(source["proteins"]) != row["lead_ids"] or len(set(row["lead_ids"])) < 2):
            raise ValueError("catalogue differs from the frozen multi-lead pool")
        bound.add(key)
    return bound


def check_traits(candidates, records):
    if records.keys() != candidates.keys():
        raise ValueError("missing or populated trait")
    for key, candidate in candidates.items():
        row = records[key]
        if row["path"] != candidate["path"] or row["sha256"] != candidate["sha256"]:
            raise ValueError("trait changed since the frozen census")


def describe(keys, proteins, taxa):
    pairs = sum(len(proteins[k]) for k in keys)
    distinct = {p for k in keys for p in proteins[k]}
    by_profile = [{taxa[p] for p in proteins[k]} for k in keys]
    represented = {taxa[p] for p in distinct}
    return dict(profiles=len(keys), lead_pairs=pairs, distinct_proteins=len(distinct),
                distinct_taxa_overall=len(represented), distinct_reference_taxa=len(represented & REFERENCE),
                reference_pairs=sum(taxa[p] in REFERENCE for k in keys for p in proteins[k]),
                multiple_taxa_overall=sum(len(group) > 1 for group in by_profile),
                multiple_reference_taxa=sum(len(group & REFERENCE) > 1 for group in by_profile))


def audit(candidates, taxa, priority, wider):
    proteins = {k: set(c["proteins"]) for k, c in candidates.items()}
    if any(len(p) < 2 for p in proteins.values()):
        raise ValueError("expected multiple distinct leads")
    tiers = {"multiple_reference": set(), "one_reference": set(), "outside_reference": set()}
    for key, ids in proteins.items():
        n = sum(taxa[p] in REFERENCE for p in ids)
        tier = "multiple_reference" if n >= 2 else "one_reference" if n else "outside_reference"
        tiers[tier].add(key)
    if (not priority <= tiers["multiple_reference"]
            or not wider <= (tiers["one_reference"] | tiers["outside_reference"])):
        raise ValueError("selection outside its reference tier")
    selected = priority | wider
    result = {}
    for name, keys in {**tiers, "all": set(proteins)}.items():
        result[name] = {stage: describe(subset, proteins, taxa) for stage, subset in
                        (("before", keys), ("selected", keys & selected), ("remaining", keys - selected))}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leads", type=Path, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--control", choices=CONTROLS)
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    raw = args.leads.read_bytes()
    manifest = (args.panel / "manifest.json").read_bytes()
    if sha(raw) != ALL_TAXA_SHA256 or sha(manifest) != MANIFEST:
        raise ValueError("unexpected census or panel manifest")
    ledger = args.panel / "accessions.tsv"
    digest = json.loads(manifest)["sha256"]["accessions.tsv"]
    pool = json.loads(raw)["candidates"]
    previous = bind(pool, ALL_TAXA_MODELS | PAIRED_MODELS | REFERENCE_MODELS)
    queue = {k: c for k, c in pool.items() if k not in previous and len(set(c["proteins"])) >= 2}
    priority = bind(queue, YEAST_MAIZE_MODELS)
    wider = bind(queue, CELLULAR_MODELS)
    if args.control:
        key = CONTROLS[args.control]
        if key not in (priority if args.control == "yeast-maize" else wider):
            raise ValueError("control outside selection")
        queue = {key: queue[key]}
    result = dict(base=BASE, control=args.control, profiles=len(queue))
    if args.plan:
        if sha(ledger.read_bytes()) != digest:
            raise ValueError("unexpected ledger digest")
    else:
        check_traits(queue, dict(traits(set(queue), BASE)))
        taxa = lead_taxa(queue, accession_rows(ledger, digest))
        result["tiers"] = audit(queue, taxa, priority & queue.keys(), wider & queue.keys())
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
