"""Rank the unscreened #1865 Pfam leads for two disjoint panels, 2026-12-22.

Read the private, frozen all-taxa census and 2026_04 accession ledger plus
the first catalogue from Git. Print counts and eligible profile names only.
This selects controls. It never assigns coordinates or creates examples.
"""

import argparse
import csv
import io
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.build_plant_pfam_catalogue import ALL_TAXA_SHA256  # noqa: E402
from adhoc.plant_panel_inputs import MANIFEST, accession_rows, eligible, sha  # noqa: E402
from adhoc.select_plant_pfam import git  # noqa: E402

BASE = "1f171a93ac1fe1370407ae91f8db40f768670ee9"
CATALOGUE = "data/methods/all-taxa-pfam-expansion.tsv"
PAIR = {"NCBITaxon:9606", "NCBITaxon:10090"}
GROUPS = {
    "animals": PAIR | {"NCBITaxon:10116", "NCBITaxon:7227", "NCBITaxon:6239", "NCBITaxon:7955"},
    "yeasts": {"NCBITaxon:559292", "NCBITaxon:284812"},
    "plants": {"NCBITaxon:3702", "NCBITaxon:4577", "NCBITaxon:4558", "NCBITaxon:39947", "NCBITaxon:39946"},
}


def lead_taxa(candidates, rows):
    wanted = {p for c in candidates.values() for p in c["proteins"]}
    taxa = {}
    for row in rows:
        pid = row["protein_id"]
        if pid not in wanted:
            continue
        if (pid in taxa or not eligible(row) or row["representative_id"] != pid
                or row["fragment"] != "0"):
            raise ValueError("expected a unique nonfragment Swiss-Prot representative")
        taxa[pid] = row["taxon_id"]
    if taxa.keys() != wanted:
        raise ValueError("missing prior lead in panel ledger")
    return taxa


def paired(candidates, taxa):
    result = []
    for key, candidate in candidates.items():
        proteins = set(candidate["proteins"])
        species = {taxa[p] for p in proteins}
        if PAIR <= species:
            result.append(dict(key=key, name=candidate["name"], leads=len(proteins), taxa=len(species)))
    return sorted(result, key=lambda row: (-row["taxa"], -row["leads"], row["key"]))


def followup(candidates, taxa, selected):
    """Count overlapping groups independently and compute the union once per profile."""
    remaining = [set(c["proteins"]) for k, c in candidates.items() if k not in selected]
    counts = {}
    for group, members in {**GROUPS, "union": set.union(*GROUPS.values())}.items():
        observed = [[taxa[p] for p in proteins if taxa[p] in members] for proteins in remaining]
        counts[group] = dict(any_lead=sum(bool(row) for row in observed),
                             multiple_proteins=sum(len(row) > 1 for row in observed),
                             multiple_taxa=sum(len(set(row)) > 1 for row in observed))
    return dict(remaining=len(remaining), groups=counts)


def reference_models(candidates, taxa, selected):
    """Other profiles with at least two distinct leads in the 13 reference taxa."""
    members = set.union(*GROUPS.values())
    result = []
    for key, candidate in candidates.items():
        if key in selected:
            continue
        ids = {p for p in candidate["proteins"] if taxa[p] in members}
        if len(ids) >= 2:
            result.append(dict(key=key, name=candidate["name"], leads=len(ids), taxa=len({taxa[p] for p in ids})))
    return sorted(result, key=lambda row: (-row["taxa"], -row["leads"], row["key"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--leads", type=Path, required=True)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--only", help="test one unscreened multi-lead profile")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.only is not None and not re.fullmatch("PF[0-9]{5}", args.only):
        parser.error("expected one unversioned Pfam accession")
    raw = args.leads.read_bytes()
    manifest = (args.panel / "manifest.json").read_bytes()
    if sha(raw) != ALL_TAXA_SHA256 or sha(manifest) != MANIFEST:
        raise ValueError("unexpected census or panel manifest")
    ledger = args.panel / "accessions.tsv"
    digest = json.loads(manifest)["sha256"]["accessions.tsv"]
    prior = git("cat-file", "blob", f"{BASE}:{CATALOGUE}").decode("ascii")
    previous = {r["model_accession"].split(".")[0] for r in csv.DictReader(io.StringIO(prior), delimiter="\t")}
    source = json.loads(raw)["candidates"]
    queue = {k: c for k, c in source.items() if k not in previous and len(set(c["proteins"])) >= 2}
    if args.only and args.only not in queue:
        parser.error("profile is not in the unscreened multi-lead set")
    plan = dict(base=BASE, previous=len(previous), remaining=len(source.keys() - previous),
                multiple_leads=len(queue), only=args.only)
    if args.plan:
        if sha(ledger.read_bytes()) != digest:
            raise ValueError("unexpected accession ledger")
    else:
        subset = {args.only: queue[args.only]} if args.only else queue
        taxa = lead_taxa(subset, accession_rows(ledger, digest))
        models = paired(subset, taxa)
        chosen = {m["key"] for m in models}
        reference = reference_models(subset, taxa, chosen)
        if args.only and not (models or reference):
            raise ValueError("control is outside both panels")
        rest = followup(subset, taxa, chosen)
        if len(reference) != rest["groups"]["union"]["multiple_proteins"]:
            raise ValueError("reference cohort size differs from the census")
        plan.update(paired=len(models), models=models, followup=rest, reference=reference)
    print(json.dumps(plan, sort_keys=True))


if __name__ == "__main__":
    main()
