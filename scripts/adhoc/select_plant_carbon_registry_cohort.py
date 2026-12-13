"""Select Arabidopsis carrier-linked InterPro sequence traits after #1603 (2026-12-13).

Inputs are the #1603 Git tree and the pinned Swiss-Prot profile JSONL. Output is
a three-column candidate TSV on stdout and selection counts on stderr. --trait
restricts the record lookup to one original association for a selection canary.
--pfam-inventory reports all Pfam family associations for the same plant carriers.
--pfam-cohort emits the bounded subset with unbacked, matching legacy examples.
"""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import yaml

from plant_registry_coverage import sequence_backed


BASE = "9c9fd3b605c3fc7585cd99f561af71f75102a303"
ROOT = Path(__file__).resolve().parents[2]
PROFILE_HASH = "9a713d7c6619d976a564bd3325e97e8b298261fbaa13a9be84a96b5093930bbf"
# Six distinct Arabidopsis carriers across the seven control traits at BASE.
PILOT_CARRIERS = frozenset({
    "UniProtKB:P10795", "UniProtKB:P56769", "UniProtKB:P56775",
    "UniProtKB:P56780", "UniProtKB:P56781", "UniProtKB:P62100",
})
OLD_COHORT = "data/methods/plant-photosynthesis-registry-cohort.tsv"
MAX_TRAITS = 120
TAXON = "NCBITaxon:3702"
# Protein names in the reviewed plant registry. Search a restricted set of
# pathways before taking the full set of InterPro classifications per carrier.
CARRIER_LABEL = re.compile(
    r"^(?:probable )?(?:photosystem [i]+\b|protein photosystem [i]+ assembly\b|"
    r"chlorophyll a-b binding\b|light-harvesting complex\b|cytochrome b6\b|"
    r"oxygen-evolving enhancer\b|plastocyanin\b|ribulose bisphosphate carboxylase\b|"
    r"calvin cycle protein\b|phosphoribulokinase\b|sedoheptulose-1,7-bisphosphatase\b|"
    r"starch (?:synthase|branching enzyme)\b|granule-bound starch synthase\b|"
    r"sucrose synthase\b|sucrose-phosphate synthase\b|sucrose-phosphatase\b|"
    r"cellulose synthase a catalytic subunit\b)", re.I,
)
ACCESSION = {"InterPro": re.compile(r"InterPro:IPR[0-9]{6}"), "Pfam": re.compile(r"Pfam:PF[0-9]{5}")}
FILENAME = {"InterPro": re.compile(r"(?:^|[-/])(ipr[0-9]{6})\.yaml$"),
            "Pfam": re.compile(r"(?:^|[-/])(pf[0-9]{5}|cl[0-9]{4})\.yaml$")}


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args])


def carrier_set(registry, anchors):
    return {p for p, ref in registry.items() if ref["taxon_id"] == TAXON and ref["reviewed"] is True
            and (p in anchors or CARRIER_LABEL.search(ref["protein_label"]))}


def associations(profiles, proteins, trait_filter, provider="InterPro"):
    digest = hashlib.sha256()
    found = set()
    trait_proteins = defaultdict(set)
    with profiles.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            protein = row["accession"]
            if protein not in proteins:
                continue
            if protein in found or row["taxon"] != TAXON or row["reviewed"] is not True:
                raise ValueError(f"unexpected original profile for {protein}")
            found.add(protein)
            for trait in row["traits"]:
                if ACCESSION[provider].fullmatch(trait) and (trait_filter is None or trait_filter == trait):
                    trait_proteins[trait].add(protein)
    if digest.hexdigest() != PROFILE_HASH:
        raise ValueError("unexpected original profile matrix digest")
    return trait_proteins, found


def record_paths(traits, provider="InterPro"):
    paths = {}
    for path in git("ls-tree", "-r", "--name-only", BASE, "data/traits/sequence").decode().splitlines():
        if Path(path).parent.name != provider.lower():
            continue
        match = FILENAME[provider].search(path)
        if not match:
            raise ValueError(f"unrecognized {provider} sequence record filename: {path}")
        trait = provider + ":" + match[1].upper()
        if trait in traits:
            if trait in paths:
                raise ValueError(f"duplicate {provider} sequence record: {trait}")
            paths[trait] = path
    return paths


def choose_carrier(record, path, proteins, registry):
    if sequence_backed(record, path, registry):
        return None, "already_sequence_backed"
    choices = sorted({e["protein_id"] for e in record.get("canonical_examples") or []
                      if e["protein_id"] in proteins and e.get("taxon_id") == TAXON
                      and e.get("source") == "SWISSPROT_PROFILE"
                      and e.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"})
    return (choices[0], "candidate") if choices else (None, "no_matching_legacy_carrier")


def inventory(profiles, trait_filter, provider):
    registry = {}
    for raw in git("show", f"{BASE}:data/grounding/protein_registry.jsonl").splitlines():
        row = json.loads(raw)
        protein = row["protein_id"]
        if protein in registry:
            raise ValueError(f"duplicate frozen registry accession {protein}")
        registry[protein] = row
    old = list(csv.DictReader(io.StringIO(git("show", f"{BASE}:{OLD_COHORT}").decode()), delimiter="\t"))
    anchors = {r["protein_id"] for r in old} | PILOT_CARRIERS
    proteins = carrier_set(registry, anchors)
    trait_proteins, found = associations(profiles, proteins, trait_filter, provider)
    if trait_filter and trait_filter not in trait_proteins:
        raise ValueError(f"no selected carrier has original association {trait_filter}")
    paths = record_paths(trait_proteins, provider)
    counts = Counter(registry_carriers=len(proteins), anchored_carriers=len(anchors),
                     carriers_with_original_profile=len(found), original_traits=len(trait_proteins),
                     sequence_axis_records=len(paths),
                     no_sequence_axis_record=len(trait_proteins) - len(paths))
    rows = []
    if paths:
        raw = git("archive", "--format=tar", BASE, "--", *sorted(paths.values()))
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for trait, path in sorted(paths.items()):
                record = yaml.safe_load(archive.extractfile(path))
                if record["identifier"] != trait:
                    raise ValueError(f"trait identity mismatch: {path}")
                protein, disposition = choose_carrier(record, path, trait_proteins[trait], registry)
                counts[disposition] += 1
                rows.append((trait, disposition, len(record.get("canonical_examples") or []),
                             protein, ",".join(sorted(trait_proteins[trait])), path))
    return rows, counts


def select(profiles, trait_filter=None, provider="InterPro"):
    rows, counts = inventory(profiles, trait_filter, provider)
    candidates = [(trait, protein, path) for trait, _, _, protein, _, path in rows if protein]
    selected = candidates[:MAX_TRAITS]
    counts.update(selected_traits=len(selected), selected_proteins=len({r[1] for r in selected}),
                  beyond_cap=len(candidates) - len(selected))
    return selected, counts


def pfam_inventory(profiles, trait_filter=None):
    rows, counts = inventory(profiles, trait_filter, "Pfam")
    counts["no_canonical_example"] = sum(n == 0 for _, _, n, _, _, _ in rows)
    return rows, counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--trait", help="select a single association for a control run")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pfam-inventory", action="store_true", help="report coverage of all associated Pfam records")
    mode.add_argument("--pfam-cohort", action="store_true", help="select unbacked Pfam traits with legacy carriers")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.pfam_inventory:
        rows, summary = pfam_inventory(args.profiles, args.trait)
        writer.writerow(("trait_id", "disposition", "canonical_examples", "matching_legacy_carrier",
                         "original_profile_carriers", "record_path"))
    else:
        rows, summary = select(args.profiles, args.trait, "Pfam" if args.pfam_cohort else "InterPro")
        writer.writerow(("trait_id", "protein_id", "record_path"))
    writer.writerows(rows)
    print(json.dumps(summary, sort_keys=True), file=sys.stderr)
